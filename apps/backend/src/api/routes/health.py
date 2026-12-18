"""Health endpoints.

``GET /health`` is the Docker liveness probe. It must answer quickly and must never raise:
the old version re-read config, ran ``init_db()`` (schema DDL), opened a new Postgres
connection with no timeout, and built a new Chroma client on every 10-second probe. Any
exception on that path returned HTTP 500 and the container was marked unhealthy
(issue #38, FailingStreak 679), even though chat was still working.

Now ``/health`` only reports that the process is serving requests, plus the most recent
dependency check (refreshed at most every ``DEPENDENCY_CHECK_INTERVAL`` seconds, with short
timeouts, and never allowed to raise). ``GET /health/ready`` runs the dependency checks
immediately and returns 503 when one fails, for monitoring or manual checks.
"""

import logging
import os
import threading
import time
import urllib.request

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api.schemas import HealthResponse
from session.db import connect

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

DEPENDENCY_CHECK_INTERVAL = 30.0  # seconds
CHECK_TIMEOUT = 3.0  # seconds

_lock = threading.Lock()
_last_check = 0.0
_last_result = {"chroma_ready": None, "database_ready": None}


def _chroma_ready() -> bool:
    host = os.getenv("CHROMA_HOST")
    if not host:
        return True  # embedded Chroma (local dev): nothing to reach over the network
    port = os.getenv("CHROMA_PORT", "8000")
    try:
        with urllib.request.urlopen(
            f"http://{host}:{port}/api/v1/heartbeat", timeout=CHECK_TIMEOUT
        ) as response:
            return 200 <= response.status < 300
    except Exception as exc:
        logger.warning("Chroma health check failed: %s", exc)
        return False


def _database_ready() -> bool:
    try:
        with connect(timeout=CHECK_TIMEOUT) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchall()
        return True
    except Exception as exc:
        logger.warning("Database health check failed: %s", exc)
        return False


def _run_checks() -> dict:
    return {"chroma_ready": _chroma_ready(), "database_ready": _database_ready()}


def _refresh_in_background() -> None:
    global _last_check, _last_result
    try:
        result = _run_checks()
    except Exception:  # pragma: no cover - checks already swallow errors
        logger.exception("Dependency check crashed")
        result = {"chroma_ready": False, "database_ready": False}
    with _lock:
        _last_result = result
        _last_check = time.monotonic()


def _maybe_refresh() -> None:
    global _last_check
    with _lock:
        due = time.monotonic() - _last_check >= DEPENDENCY_CHECK_INTERVAL
        if due:
            _last_check = time.monotonic()  # claim this refresh
    if due:
        threading.Thread(target=_refresh_in_background, daemon=True).start()


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    # async + no I/O: answered on the event loop even if every worker thread is busy
    # with slow chat requests.
    try:
        _maybe_refresh()
        with _lock:
            result = dict(_last_result)
    except Exception:  # never fail the liveness probe
        logger.exception("Health endpoint error")
        result = {"chroma_ready": None, "database_ready": None}
    degraded = result["chroma_ready"] is False or result["database_ready"] is False
    return HealthResponse(status="degraded" if degraded else "ok", **result)


@router.get("/health/ready", response_model=HealthResponse)
def ready():
    result = _run_checks()
    ok = all(result.values())
    body = HealthResponse(status="ok" if ok else "unavailable", **result)
    return JSONResponse(status_code=200 if ok else 503, content=body.model_dump())
