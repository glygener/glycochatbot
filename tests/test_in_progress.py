"""An answer that is still being made is shown again after a page refresh."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]

from api import in_progress  # noqa: E402
from api.orchestrator import ChatOrchestrator  # noqa: E402
from rag.config import RAGConfig  # noqa: E402
from rag.schemas import RAGResponse  # noqa: E402


@pytest.fixture
def chats():
    """Two chats whose answers wait until ``go[question]`` is set."""
    saved = {"a": [], "b": []}

    def add(sid, role, content, failed=False, **rest):
        message = SimpleNamespace(id=str(sum(map(len, saved.values()))), role=role, content=content, failed=failed, searched_question=None, corrected_question=None,
                                  citations_json=None, created_at=datetime.now(timezone.utc).isoformat())
        saved[sid].append(message)
        return message

    store = SimpleNamespace(get_session=lambda sid, owner: saved.get(sid) is not None or None, add_message=add,
                            get_messages=lambda sid: list(saved[sid]), set_input_tokens=lambda *a: None,
                            get_preferences=lambda sid: [])
    go, reached = {}, {}

    def ask(query, routing_text=None, on_progress=None, **kwargs):
        if on_progress:
            on_progress("stage", "preparing")
            on_progress("text", f"Half of {routing_text}")
        reached[routing_text].set()
        assert go[routing_text].wait(5)
        if "broken" in routing_text:
            raise RuntimeError("no")
        return RAGResponse(answer=f"All of {routing_text}", in_scope=True)

    orchestrator = ChatOrchestrator(store, rag=SimpleNamespace(config=RAGConfig.from_env(ROOT), ask=ask))
    pool = ThreadPoolExecutor()

    def start(sid, question, streaming=True):
        go[question], reached[question] = threading.Event(), threading.Event()
        progress = (lambda *event: None) if streaming else None
        job = pool.submit(orchestrator.chat, sid, question, None, progress)
        assert reached[question].wait(5)
        return job

    yield SimpleNamespace(start=start, go=go, saved=saved, look=lambda sid: orchestrator.get_session_messages(sid, None))
    for event in go.values():
        event.set()
    pool.shutdown()


def test_two_chats_are_answered_at_once_and_can_be_followed(chats):
    first, second = chats.start("a", "Glycan one?"), chats.start("b", "Glycan two?")
    for sid, question in (("a", "Glycan one?"), ("b", "Glycan two?")):
        seen = chats.look(sid)
        assert [m.content for m in seen.messages] == [question]
        assert seen.pending.model_dump() == {"question": question, "stage": "preparing", "text": f"Half of {question}",
                                             "corrected_question": None}
    chats.go["Glycan two?"].set()
    second.result(5)
    assert chats.look("b").pending is None and "All of" in chats.look("b").messages[-1].content
    assert chats.look("a").pending is not None  # not affected by the other one
    chats.go["Glycan one?"].set()
    first.result(5)
    assert chats.look("a").pending is None and not in_progress._running


def test_without_streaming_and_after_a_failure(chats):
    job = chats.start("a", "A broken glycan?", streaming=False)
    assert chats.look("a").pending.model_dump() == {"question": "A broken glycan?", "stage": None, "text": "",
                                                      "corrected_question": None}
    chats.go["A broken glycan?"].set()
    with pytest.raises(RuntimeError):
        job.result(5)
    seen = chats.look("a")
    assert seen.pending is None and seen.messages[-1].failed


def test_an_answer_that_is_saved_during_the_look_is_not_missed(chats, monkeypatch):
    job = chats.start("a", "Glycan?")
    first = in_progress.current("a")
    looks = []

    def current(sid):
        looks.append(sid)
        if len(looks) == 2:  # the messages were read just before it finished
            chats.go["Glycan?"].set()
            job.result(5)
        return first if len(looks) == 1 else None

    monkeypatch.setattr(in_progress, "current", current)
    seen = chats.look("a")
    assert seen.pending is None and seen.messages[-1].role == "assistant"


@pytest.mark.parametrize("workers,age,role,found", [
    ("1", 5, "user", False), ("2", 5, "user", True), ("2", 5, "assistant", False), ("2", 400, "user", False),
])
def test_question_answered_by_another_worker(monkeypatch, workers, age, role, found):
    monkeypatch.setenv("BACKEND_WORKERS", workers)
    asked = (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat()
    pending = in_progress.perhaps_elsewhere([SimpleNamespace(role=role, content="Q?", created_at=asked)])
    assert (pending is not None) == found
