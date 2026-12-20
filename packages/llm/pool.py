"""Shared HTTP connections and a concurrency cap for LLM calls.

Every model client (the answer model and the planner's low-effort copy) sends its
requests through one pooled HTTP client per process, so TLS connections to the provider
are opened once and reused instead of once per client. ``llm_slot()`` caps how many LLM
calls run at the same time (``LLM_MAX_CONCURRENCY``); further calls wait for a free slot
(up to ``LLM_SLOT_TIMEOUT`` seconds) instead of bursting past the provider's rate limit.
"""

import os
import threading
from contextlib import contextmanager

import httpx


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


class LLMBusy(RuntimeError):
    """No LLM slot became free within LLM_SLOT_TIMEOUT."""


_lock = threading.Lock()
_http_client: httpx.Client | None = None
_http_pid: int | None = None
_slots: threading.BoundedSemaphore | None = None
_slots_size = 0
_waiting = 0
_in_use = 0


def shared_http_client() -> httpx.Client:
    """One keep-alive connection pool per process (rebuilt after a fork)."""
    global _http_client, _http_pid
    if _http_client is None or _http_pid != os.getpid():
        with _lock:
            if _http_client is None or _http_pid != os.getpid():
                max_connections = _env_int("LLM_MAX_CONNECTIONS", 100)
                _http_client = httpx.Client(
                    limits=httpx.Limits(
                        max_connections=max_connections,
                        max_keepalive_connections=max_connections,
                        keepalive_expiry=_env_float("LLM_KEEPALIVE_SECONDS", 60.0),
                    ),
                    # Per-request timeouts come from the model client (request_timeout).
                    timeout=httpx.Timeout(120.0, connect=10.0),
                )
                _http_pid = os.getpid()
    return _http_client


def _get_slots() -> threading.BoundedSemaphore:
    global _slots, _slots_size
    if _slots is None:
        with _lock:
            if _slots is None:
                _slots_size = _env_int("LLM_MAX_CONCURRENCY", 32)
                _slots = threading.BoundedSemaphore(_slots_size)
    return _slots


@contextmanager
def llm_slot():
    global _waiting, _in_use
    slots = _get_slots()
    with _lock:
        _waiting += 1
    acquired = slots.acquire(timeout=_env_float("LLM_SLOT_TIMEOUT", 60.0))
    with _lock:
        _waiting -= 1
        if acquired:
            _in_use += 1
    if not acquired:
        raise LLMBusy("All LLM call slots stayed busy; try again shortly.")
    try:
        yield
    finally:
        with _lock:
            _in_use -= 1
        slots.release()


def llm_stats() -> dict:
    _get_slots()
    with _lock:
        return {"max_concurrency": _slots_size, "in_use": _in_use, "waiting": _waiting}
