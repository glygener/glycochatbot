"""Answers shown while they are written (CHAT_STREAMING)."""

import asyncio
import json
import re
import threading
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import AIMessageChunk

from api.answer_stream import BUSY, stream_answer, streaming_on
from api.auth import get_current_owner
from api.orchestrator import ChatOrchestrator
from api.routes import auth, chat
from llm.pool import LLMBusy
from session.owner import ChatOwner
from llm.usage import track_usage
from rag import generator as generator_module
from rag.chapter_catalog import load_catalog
from rag.config import RAGConfig
from rag.generator import SAFETY_BLOCK_ANSWER, AnswerGenerator
from rag.partial_answer import answer_so_far, close_emphasis, readable
from rag.pipeline import RAGPipeline
from rag.schemas import RAGResponse

from conftest import ROOT

ANSWER = 'N-glycans "cap" \\ Asn 😀.\n\n- **Core:** Man3 [SOURCE 1].\n- *Next* [SOURCE 2, 3].'
REPLY = json.dumps({"answer": ANSWER, "confidence": "high", "in_scope": True, "sources": [1]})


class StreamLLM:
    """Writes ``reply`` in pieces; ``fail_after`` pieces it raises ``error``."""

    def __init__(self, reply=REPLY, size=3, fail_after=None, error=None):
        self.reply, self.size, self.fail_after, self.error = reply, size, fail_after, error
        self.invoked = 0

    def bind(self, **kwargs):
        return self

    def invoke(self, messages):
        self.invoked += 1
        return AIMessageChunk(content=self.reply)

    def stream(self, messages):
        for n, i in enumerate(range(0, len(self.reply), self.size)):
            if n == self.fail_after:
                raise self.error
            # Reasoning, as Groq sends it: never to be shown.
            yield AIMessageChunk(content=self.reply[i:i + self.size],
                                 additional_kwargs={"reasoning_content": '{"answer": "secret"}'} if n == 0 else {})
        yield AIMessageChunk(content="", usage_metadata={"input_tokens": 50, "output_tokens": 7, "total_tokens": 57})


@pytest.fixture(autouse=True)
def every_piece(monkeypatch):
    monkeypatch.setattr(generator_module, "TEXT_INTERVAL", 0)


def make(llm):
    return AnswerGenerator(RAGConfig.from_env(ROOT), llm=llm)


@pytest.mark.parametrize("raw,on", [
    (None, False), ("", False), ("false", False), ("0", False), ("bogus", False),
    ("true", True), (" True ", True), ("1", True), ("on", True),
])
def test_setting_is_off_unless_turned_on(monkeypatch, raw, on):
    monkeypatch.delenv("CHAT_STREAMING", raising=False)
    if raw is not None:
        monkeypatch.setenv("CHAT_STREAMING", raw)
    assert streaming_on() is on and auth.mode().streaming is on


def test_answer_is_read_from_json_that_is_not_complete():
    for reply in (REPLY, json.dumps({"answer": ANSWER}, ensure_ascii=False)):
        seen = [answer_so_far(reply[:n]) for n in range(len(reply) + 1)]
        assert seen[0] == "" and seen[-1] == ANSWER
        assert all(ANSWER.startswith(text) for text in seen)
        assert [len(t) for t in seen] == sorted(len(t) for t in seen)
    assert answer_so_far('thinking about "answers"') == ""


def test_half_markers_and_open_emphasis_are_not_shown():
    for end in (" [", " [SOU", " [SOURCE 1", " [SOURCE 1, ", " (SOURCE 2", " SOURCE 1", " SOURC", " [SOURCE 1][SOURCE"):
        assert readable("A sugar" + end).replace(" [SOURCE 1]", "") == "A sugar"
    for whole in ("A sugar [SOURCE 1]", "A sugar (GalNAc", "PNGase", "It is so", "- [x] item"):
        assert readable(whole) == whole
    assert close_emphasis("a\n- **Co") == "a\n- **Co**"
    assert close_emphasis("a **b*") == "a **b**" and close_emphasis("a **") == "a"
    assert close_emphasis("an *Asn") == "an *Asn*"
    assert close_emphasis("* item") == "* item" and close_emphasis("**a** and *b*") == "**a** and *b*"


def test_streamed_answer_equals_the_normal_one_and_counts_tokens():
    texts = []
    llm = StreamLLM()
    with track_usage() as usage:
        streamed = make(llm).generate("q", "ctx", on_text=texts.append)
    assert streamed == make(StreamLLM()).generate("q", "ctx")
    assert texts[-1] == ANSWER and len(texts) > 10 and "secret" not in "".join(texts)
    assert llm.invoked == 0 and (usage.input_tokens, usage.output_tokens) == (50, 7)


def test_a_broken_stream_falls_back_to_the_normal_way():
    for after in (0, 9):
        llm = StreamLLM(fail_after=after, error=ConnectionError("gone"))
        assert make(llm).generate("q", "ctx", on_text=lambda text: None).answer == ANSWER
        assert llm.invoked == 1
    blocked = StreamLLM(fail_after=2, error=RuntimeError("content_filter"))
    assert make(blocked).generate("q", "ctx", on_text=lambda text: None).answer == SAFETY_BLOCK_ANSWER
    assert blocked.invoked == 0


def test_text_so_far_has_chapter_references_like_the_finished_answer(caplog):
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.config = SimpleNamespace(rewrite_follow_ups=False, sub_queries=0, searches_parts=False, related_score_margin=None,
                                      max_related_chapters=2)
    pipeline.catalog = load_catalog(str(ROOT))
    pipeline.hyphens = SimpleNamespace(restore=lambda text: text)
    pipeline.query_processor = SimpleNamespace(process=lambda text: text)
    pipeline._cpu_slots = threading.Semaphore(1)
    docs = [Document(page_content=f"Text number {n}.", metadata={"chapter_number": n}) for n in (9, 10, 11)]
    pipeline.retriever = SimpleNamespace(retrieve=lambda *a, **k: docs)
    pipeline.reranker = SimpleNamespace(rerank=lambda *a, **k: [(d, 1.0) for d in docs], gate_applies=False)
    pipeline.gate = SimpleNamespace(passes=lambda *a, **k: True)
    pipeline.generator = make(StreamLLM())
    events = []
    with caplog.at_level("INFO", logger="rag.pipeline"):
        response = pipeline.ask("q", on_progress=lambda *event: events.append(event))
    assert re.search(r"answered after [\d.]+s \(search [\d.]+s, first_words [\d.]+s, writing", caplog.text)
    answer = response.answer
    assert events[:2] == [("stage", "searching"), ("stage", "preparing")]
    assert {kind for kind, _ in events[2:]} == {"text"}
    assert list(response.step_seconds) == ["search", "first_words", "writing", "total"]
    texts = [text for _, text in events[2:]]
    assert "(Ch. 9)" in answer and "(Ch. 10, 11)" in answer
    assert texts[-1] == answer
    assert not any("SOURCE" in t or "[" in t or t.count("**") % 2 for t in texts)
    normal = pipeline.ask("q")
    assert normal.answer == answer and list(normal.step_seconds) == ["search", "answer", "total"]
    pipeline.gate = SimpleNamespace(passes=lambda *a, **k: False)
    assert list(pipeline.ask("q").step_seconds) == ["search", "total"]


# --- The endpoint ---------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch):
    saved = []
    store = SimpleNamespace(
        get_session=lambda sid, owner: SimpleNamespace() if sid == "s" else None,
        get_messages=lambda sid: [],
        add_message=lambda sid, **m: saved.append(m) or SimpleNamespace(id=len(saved)),
        get_preferences=lambda sid: [],
        set_input_tokens=lambda *a: None,
    )

    def ask(*args, on_progress=None, **kwargs):
        if on_progress:
            on_progress("stage", "searching")
            on_progress("text", "Sugar")
            on_progress("text", "Sugar chains")
        if state["error"]:
            raise state["error"]
        return RAGResponse(answer="Sugar chains.", in_scope=True, step_seconds={"search": 1.5, "total": 9.0})

    state = {"error": None, "saved": saved}
    orchestrator = ChatOrchestrator(store, rag=SimpleNamespace(config=RAGConfig.from_env(ROOT), ask=ask))
    monkeypatch.setattr(chat, "get_orchestrator", lambda: orchestrator)
    app = FastAPI()
    app.include_router(chat.router)
    app.dependency_overrides[get_current_owner] = lambda: ChatOwner("single_chat", browser_id="b")

    def post(path, sid="s", question="What are N-glycans?"):
        return TestClient(app).post(f"/api/v1/{path}", json={"session_id": sid, "question": question})

    return SimpleNamespace(post=post, state=state)


def lines(response):
    assert response.status_code == 200 and response.headers["x-accel-buffering"] == "no"
    return [json.loads(line) for line in response.text.splitlines()]


def test_endpoint_sends_the_text_and_then_the_same_answer_as_chat(api):
    events = lines(api.post("chat/stream"))
    normal = api.post("chat").json()
    assert events[0] == {"type": "stage", "stage": "searching"}
    assert [e.get("text") for e in events[1:]] == ["Sugar", "Sugar chains", None]
    assert events[-1] == {"type": "done", **normal}
    assert api.state["saved"][:2] == api.state["saved"][2:]  # both save the same messages
    # How long it took is saved with the answer, and not sent to the page.
    assert [m.get("step_seconds") for m in api.state["saved"]] == [None, {"search": 1.5, "total": 9.0}] * 2
    assert "step_seconds" not in json.dumps([events, normal])
    # Answers without the model come at once, as a finished answer.
    assert [e["type"] for e in lines(api.post("chat/stream", question="Who are you?"))] == ["done"]


def test_endpoint_reports_errors(api):
    assert api.post("chat/stream", sid="other").status_code == 404
    assert api.post("chat/stream", question="  ").status_code == 400
    api.state["error"] = LLMBusy("busy")
    assert lines(api.post("chat/stream"))[-1] == {"type": "error", "status": 503, "detail": BUSY}
    api.state["error"] = RuntimeError("password=hunter2")
    assert lines(api.post("chat/stream"))[-1] == {"type": "error", "status": 500, "detail": "Internal server error."}
    api.state["error"] = HTTPException(404, "Session not found.")
    assert lines(api.post("chat/stream"))[-1]["status"] == 404


def test_answer_is_finished_when_the_visitor_leaves():
    go_on, finished = threading.Event(), threading.Event()

    def answer(on_progress):
        on_progress("text", "Sugar")
        assert go_on.wait(5)
        on_progress("text", "Sugar chains")
        finished.set()
        return {"answer": "Sugar chains."}

    async def visit():
        stream = stream_answer(answer)
        assert json.loads(await anext(stream))["text"] == "Sugar"
        await stream.aclose()  # the page is closed
        go_on.set()
        await asyncio.to_thread(finished.wait, 5)

    asyncio.run(visit())
    assert finished.is_set()
