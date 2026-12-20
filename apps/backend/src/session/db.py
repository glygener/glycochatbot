import os
import threading
import time
from contextlib import contextmanager
from functools import lru_cache
from urllib.parse import urlparse

import pg8000.dbapi


def database_url() -> str:
    return os.getenv(
        "DATABASE_URL",
        "postgresql://glyco:glyco@127.0.0.1:5433/glycochat",
    )


def _connect_kwargs() -> dict:
    parsed = urlparse(database_url())
    return {
        "user": parsed.username or "glyco",
        "password": parsed.password or "glyco",
        "host": parsed.hostname or "127.0.0.1",
        "port": parsed.port or 5432,
        "database": (parsed.path or "/glycochat").lstrip("/") or "glycochat",
    }


def _rows_as_dicts(cursor) -> list[dict]:
    if cursor.description is None:
        return []
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _row_as_dict(cursor) -> dict | None:
    rows = _rows_as_dicts(cursor)
    return rows[0] if rows else None


DEFAULT_CONNECT_TIMEOUT = float(os.getenv("DATABASE_CONNECT_TIMEOUT", "10"))


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


class PoolTimeout(RuntimeError):
    """Every pooled connection stayed busy for the whole wait."""


class ConnectionPool:
    """Thread-safe pool of open Postgres connections.

    Opening a connection costs a TCP handshake plus password authentication (~5-10 ms) and
    a Postgres process; the pool keeps up to ``max_size`` connections open and lends them
    to request threads. When all are lent out, a caller waits up to ``wait_timeout``
    seconds for one to come back, then gets ``PoolTimeout`` (answered as HTTP 503).

    A connection is closed instead of reused when its transaction failed and could not
    be rolled back, when it is older than ``max_lifetime``, or when it was idle longer
    than ``ping_after`` seconds and no longer answers ``SELECT 1`` (Postgres restarted).
    """

    def __init__(
        self,
        connect_fn,
        max_size: int = 20,
        wait_timeout: float = 10.0,
        max_lifetime: float = 1800.0,
        ping_after: float = 30.0,
    ) -> None:
        self._connect_fn = connect_fn
        self.max_size = max(1, max_size)
        self.wait_timeout = wait_timeout
        self.max_lifetime = max_lifetime
        self.ping_after = ping_after
        self._idle: list[tuple[object, float, float]] = []  # (conn, created, returned)
        self._open = 0
        self._waiting = 0
        self._cond = threading.Condition()

    def stats(self) -> dict:
        with self._cond:
            return {
                "size": self._open,
                "idle": len(self._idle),
                "in_use": self._open - len(self._idle),
                "waiting": self._waiting,
                "max_size": self.max_size,
            }

    def _close(self, conn) -> None:
        try:
            conn.close()
        except Exception:
            pass

    def _alive(self, conn) -> bool:
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            cursor.fetchall()
            conn.rollback()
            return True
        except Exception:
            return False

    def acquire(self, timeout: float | None = None):
        wait = self.wait_timeout if timeout is None else timeout
        deadline = time.monotonic() + wait
        while True:
            with self._cond:
                while not self._idle and self._open >= self.max_size:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise PoolTimeout(
                            f"All {self.max_size} database connections are busy "
                            f"(waited {wait:.0f}s)."
                        )
                    self._waiting += 1
                    try:
                        self._cond.wait(remaining)
                    finally:
                        self._waiting -= 1
                if self._idle:
                    conn, created, returned = self._idle.pop()  # most recently used first
                else:
                    self._open += 1  # reserve a slot, connect outside the lock
                    conn = None
            if conn is None:
                try:
                    return self._connect_fn(), time.monotonic()
                except Exception:
                    self._release_slot()
                    raise
            now = time.monotonic()
            too_old = now - created > self.max_lifetime
            if too_old or (now - returned > self.ping_after and not self._alive(conn)):
                self._close(conn)
                self._release_slot()
                continue
            return conn, created

    def _release_slot(self) -> None:
        with self._cond:
            self._open -= 1
            self._cond.notify()

    def release(self, conn, created: float, broken: bool = False) -> None:
        if broken or time.monotonic() - created > self.max_lifetime:
            self._close(conn)
            self._release_slot()
            return
        with self._cond:
            self._idle.append((conn, created, time.monotonic()))
            self._cond.notify()

    def close_all(self) -> None:
        with self._cond:
            idle, self._idle = self._idle, []
            self._open -= len(idle)
            self._cond.notify_all()
        for conn, _, _ in idle:
            self._close(conn)


def _open_connection(timeout: float | None = None):
    # A timeout keeps a stalled Postgres from blocking request threads indefinitely.
    return pg8000.dbapi.connect(
        **_connect_kwargs(),
        timeout=timeout if timeout is not None else DEFAULT_CONNECT_TIMEOUT,
    )


_pool: ConnectionPool | None = None
_pool_pid: int | None = None
_pool_lock = threading.Lock()


def get_pool() -> ConnectionPool:
    """The process's pool (one per uvicorn worker process; rebuilt after a fork)."""
    global _pool, _pool_pid
    if _pool is None or _pool_pid != os.getpid():
        with _pool_lock:
            if _pool is None or _pool_pid != os.getpid():
                _pool = ConnectionPool(
                    _open_connection,
                    max_size=_env_int("DATABASE_POOL_SIZE", 20),
                    wait_timeout=_env_float("DATABASE_POOL_TIMEOUT", 10.0),
                    max_lifetime=_env_float("DATABASE_POOL_MAX_LIFETIME", 1800.0),
                )
                _pool_pid = os.getpid()
    return _pool


@contextmanager
def connect(timeout: float | None = None):
    """Borrow a pooled connection for one unit of work; commit on success.

    ``timeout`` caps the wait for a free connection (default ``DATABASE_POOL_TIMEOUT``).
    """
    pool = get_pool()
    conn, created = pool.acquire(timeout)
    broken = False
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            broken = True  # connection lost mid-transaction: do not reuse it
        raise
    finally:
        pool.release(conn, created, broken=broken)


@contextmanager
def connect_direct(timeout: float | None = None):
    """A new, unpooled connection (health checks: tests Postgres itself, not the pool)."""
    conn = _open_connection(timeout)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@lru_cache
def _ensure_schema() -> bool:
    with connect() as conn:
        cursor = conn.cursor()
        # Several worker processes start at once: let one create the schema at a time.
        cursor.execute("SELECT pg_advisory_xact_lock(724100)")
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id UUID PRIMARY KEY,
                username VARCHAR(64) NOT NULL UNIQUE,
                first_name VARCHAR(120) NOT NULL,
                last_name VARCHAR(120) NOT NULL,
                email VARCHAR(255) UNIQUE,
                is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        cursor.execute(
            """
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS is_enabled BOOLEAN NOT NULL DEFAULT TRUE
            """
        )
        # "user" = registered username; "browser" = account standing in for one browser id
        # when CHAT_ACCESS_MODE skips sign-in.
        cursor.execute(
            """
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS account_type VARCHAR(16) NOT NULL DEFAULT 'user'
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS browser_uuids (
                browser_id UUID PRIMARY KEY,
                user_id UUID REFERENCES users(user_id) ON DELETE SET NULL,
                browser_info VARCHAR(500),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                is_active BOOLEAN NOT NULL DEFAULT TRUE
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_sessions (
                session_id UUID PRIMARY KEY,
                user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                title VARCHAR(500),
                user_display_name VARCHAR(255),
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                ended_at TIMESTAMPTZ
            )
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                message_id UUID PRIMARY KEY,
                session_id UUID NOT NULL REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
                role VARCHAR(32) NOT NULL,
                content TEXT NOT NULL,
                question_type VARCHAR(64),
                citations_json TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_user
                ON chat_sessions(user_id, created_at DESC)
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_messages_session
                ON messages(session_id, created_at)
            """
        )
    return True


def init_db() -> None:
    _ensure_schema()


def fetchone(cursor) -> dict | None:
    return _row_as_dict(cursor)


def fetchall(cursor) -> list[dict]:
    return _rows_as_dicts(cursor)
