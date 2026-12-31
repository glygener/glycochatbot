"""The server log as daily text files (LOG_DIR)."""

import logging
from datetime import date, timedelta

import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import log_file
from api.visitor import VisitorIP


@pytest.fixture
def start(monkeypatch):
    handlers = []

    def start(folder, days=None):
        monkeypatch.setenv("LOG_DIR", str(folder))
        if days is not None:
            monkeypatch.setenv("LOG_DAYS", days)
        handlers.append(log_file.start_log_file())
        return handlers[-1]

    yield start
    for handler in filter(None, handlers):
        for name in ("", "uvicorn", "uvicorn.access"):
            logging.getLogger(name).removeHandler(handler)
        handler.close()


def test_log_goes_to_the_file_of_the_day(start, tmp_path, monkeypatch):
    folder = tmp_path / "new" / "logs"
    start(folder)
    access = logging.getLogger("uvicorn.access")
    monkeypatch.setattr(access, "propagate", False)  # as uvicorn sets it
    monkeypatch.setattr(access, "level", logging.INFO)
    logging.getLogger("rag.pipeline").warning("answered β")
    access.info('%s - "%s %s HTTP/%s" %d', "1.2.3.4", "POST", "/chatbot_api/chat", "1.1", 200)
    access.info('%s - "%s %s HTTP/%s" %d', "1.2.3.4", "GET", "/health", "1.1", 200)
    try:
        raise ValueError("broken")
    except ValueError:
        logging.getLogger("api").exception("Unhandled error")
    text = (folder / f"backend-{date.today()}.log").read_text(encoding="utf-8")
    assert "WARNING - rag.pipeline: answered β\n" in text and text.count("/chatbot_api/chat") == 1
    assert "/health" not in text and "ValueError: broken" in text


def test_new_day_new_file_and_old_ones_go(start, tmp_path, monkeypatch):
    today = date.today()
    name = lambda days: f"backend-{today + timedelta(days=days)}.log"  # noqa: E731
    for file in (name(-3), name(-2), "backend-notes.log", "other.log"):
        (tmp_path / file).write_text("x")
    start(tmp_path, days="2")
    logging.getLogger("a").warning("first day")

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return today + timedelta(days=1)

    monkeypatch.setattr(log_file, "date", Tomorrow)
    logging.getLogger("a").warning("second day")
    assert {p.name for p in tmp_path.iterdir()} == {name(0), name(1), "backend-notes.log", "other.log"}
    assert "second" not in (tmp_path / name(0)).read_text() and "second" in (tmp_path / name(1)).read_text()


def test_app_runs_without_a_log_file(start, tmp_path):
    (tmp_path / "file").write_text("")
    assert start(tmp_path / "file" / "logs") is None  # not a folder: only a warning
    assert start("") is None


def test_nolog_writes_and_deletes_nothing(start, tmp_path):
    old = tmp_path / "backend-2001-01-01.log"
    old.write_text("x")
    assert start(tmp_path, days=" NoLog ") is None
    logging.getLogger("a").warning("only on the console")
    assert list(tmp_path.iterdir()) == [old]


@pytest.mark.parametrize("value,days", [
    (None, None), ("", None), ("7", 7), ("30", 30), ("many", None), ("infinite", None), (" Infinite ", None), ("0", None),
    ("99999999999", None),
])
def test_how_long_files_are_kept(start, tmp_path, monkeypatch, value, days):
    monkeypatch.delenv("LOG_DAYS", raising=False)
    old = tmp_path / "backend-2001-01-01.log"
    old.write_text("x")
    assert start(tmp_path, days=value).days == days
    assert old.exists() == (days is None)


def test_lines_have_the_visitors_address(start, tmp_path):
    app = FastAPI()
    app.add_middleware(VisitorIP)

    @app.get("/")
    def answer():  # runs in another thread, like the real answers
        logging.getLogger("rag.pipeline").warning("answered")

    start(tmp_path)
    logging.getLogger("api").warning("started")
    client = TestClient(app, client=("172.21.0.5", 1234))
    for sent in ("10.2.3.4", "2001:DB8::1", "x\\n2026 forged", None):
        client.get("/", headers={"X-Forwarded-For": sent} if sent else {})
    lines = (tmp_path / f"backend-{date.today()}.log").read_text().splitlines()
    found = [line.split(" WARNING ")[1] for line in lines if " WARNING " in line]
    assert found == ["- api: started"] + [
        f"{ip} rag.pipeline: answered" for ip in ("10.2.3.4", "2001:db8::1", "172.21.0.5", "172.21.0.5")]
