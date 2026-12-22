import threading
import time

import pytest

from llm import pool as llm_pool
from session import db
from session.db import ConnectionPool, PoolTimeout


class FakeConn:
    opened = 0

    def __init__(self, fail_rollback=False, dead=False):
        FakeConn.opened += 1
        self.closed = False
        self.commits = self.rollbacks = 0
        self.fail_rollback = fail_rollback
        self.dead = dead

    def cursor(self):
        conn = self

        class Cursor:
            def execute(self, sql, *args):
                if conn.dead:
                    raise OSError("server closed the connection")

            def fetchall(self):
                return [(1,)]

        return Cursor()

    def commit(self):
        self.commits += 1

    def rollback(self):
        if self.fail_rollback:
            raise OSError("connection lost")
        self.rollbacks += 1

    def close(self):
        self.closed = True


@pytest.fixture
def pool(monkeypatch):
    FakeConn.opened = 0
    p = ConnectionPool(FakeConn, max_size=2, wait_timeout=0.3)
    monkeypatch.setattr(db, "_pool", p)
    monkeypatch.setattr(db, "_pool_pid", db.os.getpid())
    return p


def test_connections_are_reused_not_reopened(pool):
    for _ in range(50):
        with db.connect() as conn:
            conn.cursor().execute("SELECT 1")
    assert FakeConn.opened == 1
    assert pool.stats() == {"size": 1, "idle": 1, "in_use": 0, "waiting": 0, "max_size": 2}


def test_commit_on_success_and_rollback_on_error(pool):
    with db.connect() as conn:
        pass
    assert conn.commits == 1
    with pytest.raises(ValueError):
        with db.connect() as conn:
            raise ValueError("bad query")
    assert conn.rollbacks == 1 and not conn.closed  # rolled back and kept for reuse


def test_connection_lost_mid_transaction_is_discarded(pool):
    with db.connect() as conn:
        pass
    conn.fail_rollback = True
    with pytest.raises(ValueError):
        with db.connect():
            raise ValueError("boom")
    assert conn.closed and pool.stats()["size"] == 0
    with db.connect() as fresh:
        assert fresh is not conn


def test_callers_wait_for_a_free_connection_then_time_out(pool):
    a, ca = pool.acquire()
    b, cb = pool.acquire()
    assert FakeConn.opened == 2
    threading.Timer(0.1, pool.release, (a, ca)).start()
    got, _ = pool.acquire()  # waits until a is returned
    assert got is a
    start = time.monotonic()
    with pytest.raises(PoolTimeout):
        pool.acquire()
    assert time.monotonic() - start >= 0.25
    assert FakeConn.opened == 2  # never above max_size


def test_idle_dead_connection_is_replaced(pool):
    pool.ping_after = 0.0
    with db.connect() as conn:
        pass
    conn.dead = True  # e.g. Postgres restarted while it sat idle
    with db.connect() as fresh:
        assert fresh is not conn
    assert conn.closed


def test_old_connections_are_recycled(pool):
    pool.max_lifetime = 0.0
    with db.connect() as conn:
        pass
    assert conn.closed and pool.stats()["size"] == 0


def test_failed_connect_frees_its_slot(monkeypatch):
    def refuse():
        raise OSError("connection refused")

    p = ConnectionPool(refuse, max_size=1, wait_timeout=0.1)
    for _ in range(3):
        with pytest.raises(OSError):
            p.acquire()
    assert p.stats()["size"] == 0


def test_many_threads_share_a_small_pool(pool):
    pool.wait_timeout = 5
    errors = []

    def work():
        try:
            for _ in range(20):
                with db.connect():
                    time.sleep(0.001)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and FakeConn.opened <= 2


def test_llm_slots_cap_concurrent_calls(monkeypatch):
    monkeypatch.setattr(llm_pool, "_slots", None)
    monkeypatch.setenv("LLM_MAX_CONCURRENCY", "2")
    monkeypatch.setenv("LLM_SLOT_TIMEOUT", "0.2")
    running, peak = [0], [0]
    lock = threading.Lock()

    def call():
        with llm_pool.llm_slot():
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            time.sleep(0.05)
            with lock:
                running[0] -= 1

    threads = [threading.Thread(target=call) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 2

    with llm_pool.llm_slot(), llm_pool.llm_slot():
        with pytest.raises(llm_pool.LLMBusy):
            with llm_pool.llm_slot():
                pass
    assert llm_pool.llm_stats()["in_use"] == 0
    monkeypatch.setattr(llm_pool, "_slots", None)


def test_openai_clients_share_one_http_pool(monkeypatch):
    from llm.openai import create_openai_llm

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    answer = create_openai_llm("gpt-test", None)
    planner = create_openai_llm("gpt-test", None, reasoning_effort="low")
    assert answer.http_client is planner.http_client is llm_pool.shared_http_client()


def test_cpu_slots_limit_concurrent_searches():
    from test_sub_queries import doc, make_pipeline

    pipeline = make_pipeline({"q": [doc("main", 9)]}, [], sub_queries=0)
    pipeline._cpu_slots = threading.BoundedSemaphore(2)
    running, peak = [0], [0]
    lock = threading.Lock()
    original = pipeline.retriever.retrieve

    def slow_retrieve(*args, **kwargs):
        with lock:
            running[0] += 1
            peak[0] = max(peak[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return original(*args, **kwargs)

    pipeline.retriever.retrieve = slow_retrieve
    threads = [threading.Thread(target=pipeline.ask, args=("q",)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 2
