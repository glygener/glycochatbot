"""Load test of the running chatbot stack (no code changes; measures the current limits).

Tests
  db      Full /chat requests that need no LLM ("My name is ..."): thread pool + Postgres.
  chat    Real textbook questions (LLM calls; small counts to keep cost low).
  ui      Streamlit sessions: open N browser-like WebSocket sessions, measure memory/accept.

While each level runs, a sampler records Postgres connections (pg_stat_activity), backend
thread count and container CPU/memory.

Usage: python loadtest.py db|chat|ui  [--levels 1,10,40] [--out results.json]
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import statistics
import subprocess
import threading
import time
from pathlib import Path

import httpx

API = "http://127.0.0.1:8000"
UI_WS = "ws://127.0.0.1:9980/_stcore/stream"
USERNAME = "loadtest_user36"
HERE = Path(__file__).resolve().parent


def sh(cmd: str) -> str:
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


class Sampler(threading.Thread):
    """Polls Postgres connections, backend threads and container stats."""

    def __init__(self, interval: float = 0.5):
        super().__init__(daemon=True)
        self.interval = interval
        self.stop_flag = threading.Event()
        self.pg, self.threads, self.stats = [], [], []

    def run(self):
        while not self.stop_flag.is_set():
            pg = sh("docker exec glycochatbot-postgres sh -c 'psql -U $POSTGRES_USER -d glycochat -t -A -c "
                    "\"SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()\"'")
            th = sh("docker exec glycochatbot-backend sh -c 'ls /proc/1/task | wc -l'")
            if pg.isdigit():
                self.pg.append(int(pg))
            if th.isdigit():
                self.threads.append(int(th))
            time.sleep(self.interval)

    def stop(self):
        self.stop_flag.set()
        self.join(timeout=5)
        return {
            "pg_conn_max": max(self.pg, default=None),
            "backend_threads_max": max(self.threads, default=None),
        }


def container_stats() -> dict:
    out = sh("docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}'")
    stats = {}
    for line in out.splitlines():
        name, cpu, mem = line.split("|")
        if name.startswith("glygen-"):
            stats[name.replace("glygen-", "").replace("-1", "")] = {"cpu": cpu, "mem": mem.split(" / ")[0]}
    return stats


def pct(values, p):
    if not values:
        return None
    values = sorted(values)
    k = max(0, min(len(values) - 1, round(p / 100 * (len(values) - 1))))
    return round(values[k], 3)


def _letters(i: int) -> str:
    """Letters-only name (the name rule rejects digits; a digit sends the message to the
    textbook path, which calls the LLM)."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return "Sam" + out.lower()


def summarise(level, latencies, errors, wall, extra):
    return {
        "concurrency": level,
        "requests": len(latencies) + len(errors),
        "ok": len(latencies),
        "errors": len(errors),
        "error_kinds": sorted({e for e in errors})[:5],
        "p50_s": pct(latencies, 50),
        "p95_s": pct(latencies, 95),
        "max_s": round(max(latencies), 3) if latencies else None,
        "throughput_rps": round(len(latencies) / wall, 2) if wall else None,
        "wall_s": round(wall, 2),
        **extra,
    }


async def token(client: httpx.AsyncClient) -> str:
    page = {"Authorization": f"Bearer {os.environ.get('INTERFACE_TOKEN', '')}"}  # the value in .env
    r = await client.post(f"{API}/chatbot_api/auth/login", headers=page, json={"username": USERNAME})
    if r.status_code == 401:
        await client.post(f"{API}/chatbot_api/auth/register", headers=page, json={
            "first_name": "Load", "last_name": "Test", "username": USERNAME})
        r = await client.post(f"{API}/chatbot_api/auth/login", headers=page, json={"username": USERNAME})
    r.raise_for_status()
    return r.json()["access_token"]


async def run_level(level: int, total: int, make_request) -> dict:
    latencies, errors = [], []
    queue = asyncio.Queue()
    for i in range(total):
        queue.put_nowait(i)

    async def worker(w):
        while True:
            try:
                i = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            start = time.perf_counter()
            try:
                await make_request(w, i)
                latencies.append(time.perf_counter() - start)
            except Exception as exc:  # noqa: BLE001 - record and continue
                errors.append(type(exc).__name__ + ":" + str(exc)[:60])

    sampler = Sampler()
    sampler.start()
    start = time.perf_counter()
    await asyncio.gather(*(worker(w) for w in range(level)))
    wall = time.perf_counter() - start
    extra = sampler.stop()
    extra["containers_after"] = container_stats()
    return summarise(level, latencies, errors, wall, extra)


async def test_db(levels):
    limits = httpx.Limits(max_connections=1000, max_keepalive_connections=1000)
    results = []
    async with httpx.AsyncClient(timeout=300, limits=limits) as client:
        headers = {"Authorization": f"Bearer {await token(client)}"}
        sessions = []
        for _ in range(max(levels)):
            r = await client.post(f"{API}/chatbot_api/sessions/create", headers=headers)
            sessions.append(r.json()["session_id"])

        async def req(w, i):
            r = await client.post(f"{API}/chatbot_api/chat", headers=headers,
                                  json={"session_id": sessions[w], "question": f"My name is {_letters(i)}"})
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            if r.json().get("question_type") != "session_name":
                raise RuntimeError("not handled as a name message (would call the LLM)")

        for level in levels:
            total = max(60, level * 4)
            res = await run_level(level, total, req)
            print(json.dumps({k: v for k, v in res.items() if k != "containers_after"}))
            results.append(res)
            await asyncio.sleep(2)
        for sid in sessions:
            await client.delete(f"{API}/chatbot_api/sessions/{sid}/delete", headers=headers)
    return results


def questions(n):
    rows = list(csv.DictReader(open(HERE.parents[1] / "eval_questions.csv")))
    qs = [r["question"] for r in rows if r["question_set"] == "study_guide"]
    return qs[:n]


async def test_chat(levels):
    results = []
    pool = questions(sum(levels))
    offset = 0
    async with httpx.AsyncClient(timeout=300) as client:
        headers = {"Authorization": f"Bearer {await token(client)}"}
        for level in levels:
            batch = pool[offset:offset + level]
            offset += level
            sessions = []
            for _ in batch:
                r = await client.post(f"{API}/chatbot_api/sessions/create", headers=headers)
                sessions.append(r.json()["session_id"])

            async def req(w, i, batch=batch, sessions=sessions):
                r = await client.post(f"{API}/chatbot_api/chat", headers=headers,
                                      json={"session_id": sessions[i], "question": batch[i]})
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}")
                if not r.json().get("in_scope"):
                    raise RuntimeError("refused")

            res = await run_level(level, len(batch), req)
            print(json.dumps({k: v for k, v in res.items() if k != "containers_after"}))
            results.append(res)
            for sid in sessions:
                await client.delete(f"{API}/chatbot_api/sessions/{sid}/delete", headers=headers)
            await asyncio.sleep(3)
    return results


async def test_ui(levels):
    """Open browser-like Streamlit sessions: connect, ask for a script run, keep the socket."""
    import websockets
    from streamlit.proto.BackMsg_pb2 import BackMsg
    from streamlit.proto.ForwardMsg_pb2 import ForwardMsg

    results = []
    for level in levels:
        before = container_stats().get("streamlit", {})
        socks, failures, first_paint = [], [], []

        async def open_one():
            start = time.perf_counter()
            try:
                ws = await websockets.connect(UI_WS, origin="http://127.0.0.1:9980",
                                              subprotocols=["streamlit"], max_size=None,
                                              open_timeout=30)
                msg = BackMsg()
                msg.rerun_script.query_string = ""
                msg.rerun_script.page_script_hash = ""
                await ws.send(msg.SerializeToString())
                # wait until the script produced its first element
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=60)
                    fwd = ForwardMsg()
                    fwd.ParseFromString(raw)
                    if fwd.WhichOneof("type") in ("delta", "script_finished"):
                        break
                first_paint.append(time.perf_counter() - start)
                socks.append(ws)
            except Exception as exc:  # noqa: BLE001
                failures.append(type(exc).__name__ + ":" + str(exc)[:60])

        start = time.perf_counter()
        # open in waves of 50 to look like many people arriving, not one burst
        for i in range(0, level, 50):
            await asyncio.gather(*(open_one() for _ in range(min(50, level - i))))
        wall = time.perf_counter() - start
        await asyncio.sleep(3)
        after = container_stats().get("streamlit", {})
        res = {"sessions": level, "opened": len(socks), "failed": len(failures),
               "failure_kinds": sorted(set(failures))[:5],
               "first_paint_p50_s": pct(first_paint, 50), "first_paint_p95_s": pct(first_paint, 95),
               "wall_s": round(wall, 2), "mem_before": before.get("mem"), "mem_after": after.get("mem"),
               "cpu_after": after.get("cpu")}
        print(json.dumps(res))
        results.append(res)
        await asyncio.gather(*(ws.close() for ws in socks), return_exceptions=True)
        await asyncio.sleep(5)
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("test", choices=["db", "chat", "ui"])
    parser.add_argument("--levels", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    defaults = {"db": "1,10,40,80,160", "chat": "1,5,10,20", "ui": "50,200,500"}
    levels = [int(x) for x in (args.levels or defaults[args.test]).split(",")]
    fn = {"db": test_db, "chat": test_chat, "ui": test_ui}[args.test]
    results = asyncio.run(fn(levels))
    out = Path(args.out or HERE / "results" / f"{args.test}_{time.strftime('%Y%m%d_%H%M%S')}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"test": args.test, "levels": levels, "results": results}, indent=1))
    print("saved", out)


if __name__ == "__main__":
    main()
