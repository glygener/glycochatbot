"""Tokens the provider (OpenAI or Groq) reports for the model calls behind one answer."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class ModelUsage:
    input_tokens: int = 0  # instructions, book passages, earlier messages and the question
    output_tokens: int = 0  # what the model wrote, including its reasoning
    total_tokens: int = 0


_current: ContextVar[ModelUsage | None] = ContextVar("model_usage", default=None)


@contextmanager
def track_usage() -> Iterator[ModelUsage]:
    """Add up the usage of every model call made in this block (same thread)."""
    usage = ModelUsage()
    token = _current.set(usage)
    try:
        yield usage
    finally:
        _current.reset(token)


def record_usage(message) -> None:
    """Count one model reply; does nothing outside ``track_usage``."""
    usage = _current.get()
    reported = getattr(message, "usage_metadata", None)
    if usage is None or not reported:
        return
    read, written = int(reported.get("input_tokens") or 0), int(reported.get("output_tokens") or 0)
    usage.input_tokens += read
    usage.output_tokens += written
    usage.total_tokens += int(reported.get("total_tokens") or read + written)
