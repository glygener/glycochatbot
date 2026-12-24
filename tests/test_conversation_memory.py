import json
from types import SimpleNamespace

from api.orchestrator import ChatOrchestrator
from rag.config import RAGConfig
from rag.generator import AnswerGenerator
from rag.schemas import RAGResponse
from session.helpers import build_conversation_history, format_history, is_follow_up_question
from session.store import MessageRecord

from conftest import ROOT


def msg(role, content):
    return MessageRecord(id="x", session_id="s", role=role, content=content,
                         citations_json=None, created_at="t")


def test_history_strips_footer_trims_and_keeps_last_turns():
    messages = []
    for n in range(5):
        messages += [msg("user", f"q{n}"), msg("assistant", f"a{n} " + "word " * 300 + "\n---\n**Sources:** x")]
    pairs = build_conversation_history(messages, max_turns=3)
    assert [q for q, _ in pairs] == ["q2", "q3", "q4"]
    assert all("Sources" not in a and len(a) <= 710 for _, a in pairs)
    assert build_conversation_history(messages, max_turns=0) == []
    assert "User: q4\nAssistant: a4" in format_history(pairs)
    assert format_history([]) == "(no earlier messages)"


def test_follow_up_detection():
    for q in ("Tell me more about it", "What is the most common one?", "Summarize your last answer",
              "Which enzyme starts the first step of their synthesis?", "Explain the second change you mentioned"):
        assert is_follow_up_question(q), q
    for q in ("What are N-glycans?", "How do selectins mediate leukocyte rolling?", "What is a glycosylation site?"):
        assert not is_follow_up_question(q), q


class FakeStore:
    def __init__(self):
        self.messages = []

    def get_session(self, sid, owner):
        return SimpleNamespace(session_id=sid)

    def get_messages(self, sid):
        return list(self.messages)

    def add_message(self, sid, role, content, citations=None, output_tokens=None, total_tokens=None,
                    step_seconds=None, failed=False):
        self.messages.append(msg(role, content))
        self.messages[-1].failed = failed
        return self.messages[-1]

    def set_input_tokens(self, message_id, input_tokens):
        pass


class FakeRag:
    def __init__(self):
        self.config = RAGConfig.from_env(ROOT)
        self.calls = []

    def ask(self, user_query, routing_text=None, history="", question=None, condense=False):
        self.calls.append(dict(user_query=user_query, history=history, question=question, condense=condense))
        return RAGResponse(answer=f"answer to {question or user_query}", in_scope=True)


def test_orchestrator_passes_history_and_requests_rewrite_for_follow_ups():
    rag = FakeRag()
    orch = ChatOrchestrator(FakeStore(), rag=rag)
    orch.chat("s", "What are N-glycans?", "u")
    orch.chat("s", "Which enzyme starts their synthesis?", "u")
    first, second = rag.calls
    assert first["history"] == "" and first["condense"] is False
    assert "User: What are N-glycans?" in second["history"]
    assert "---" not in second["history"]  # footer not leaked into the prompt
    assert second["question"] == "Which enzyme starts their synthesis?"
    assert second["condense"] is True


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)

    def bind(self, **kwargs):
        return self

    def invoke(self, messages):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply, additional_kwargs={})


def test_condense_rewrites_and_falls_back_on_error():
    config = RAGConfig.from_env(ROOT)
    gen = AnswerGenerator(config, llm=FakeLLM([json.dumps({"question": "Which enzyme starts N-glycan synthesis?"})]))
    assert gen.condense("Which enzyme starts their synthesis?", "User: What are N-glycans?") == (
        "Which enzyme starts N-glycan synthesis?"
    )
    broken = AnswerGenerator(config, llm=FakeLLM([TimeoutError("slow")]))
    assert broken.condense("Tell me more about it", "User: x") == "Tell me more about it"


def test_name_is_remembered_from_the_messages():
    orch = ChatOrchestrator(FakeStore(), rag=FakeRag())
    assert "have not told me" in orch.chat("s", "What is my name?", "u").answer
    orch.chat("s", "My name is Alex", "u")
    assert orch.chat("s", "What is my name?", "u").answer.strip() == "Your name is Alex."
    orch.chat("s", "Call me Sam", "u")
    assert orch.chat("s", "What is my name?", "u").answer.strip() == "Your name is Sam."


def test_follow_up_skips_messages_that_were_not_about_the_textbook():
    rag = FakeRag()
    orch = ChatOrchestrator(FakeStore(), rag=rag)
    for text in ("What are N-glycans?", "Who are you?", "My name is Alex", "Tell me more about it"):
        orch.chat("s", text, "u")
    assert rag.calls[-1]["user_query"].endswith("What are N-glycans?")


def test_failed_question_is_saved_with_its_message_and_kept_from_the_model():
    import pytest
    from api.answer_stream import BUSY, NO_ANSWER
    from llm.pool import LLMBusy
    from llm.usage import record_usage

    rag, store, saved = FakeRag(), FakeStore(), []
    add = store.add_message
    store.add_message = lambda sid, **m: saved.append(m) or add(sid, **m)
    store.set_input_tokens = lambda message_id, tokens: saved.append(tokens)
    orch = ChatOrchestrator(store, rag=rag)
    answer = rag.ask

    def broken(error, tokens):
        def ask(*args, **kwargs):
            if tokens:  # the search was planned before it failed
                record_usage(SimpleNamespace(
                    usage_metadata={"input_tokens": 90, "output_tokens": 10, "total_tokens": 100}))
            raise error
        return ask

    for error, tokens, text in ((RuntimeError("secret"), 0, NO_ANSWER), (LLMBusy("x"), 1, BUSY)):
        rag.ask = broken(error, tokens)
        saved.clear()
        with pytest.raises(type(error)):
            orch.chat("s", "What are N-glycans?", "u")
        assert saved[1:] == [{"role": "assistant", "content": text, "failed": True,
                              "output_tokens": 10 * tokens, "total_tokens": 100 * tokens}, 90 * tokens]
    rag.ask = answer
    orch.chat("s", "What are O-glycans?", "u")
    assert rag.calls[-1]["history"] == ""  # a question without an answer is not part of it either

    store.add_message = lambda sid, **m: add(sid, **m) if m["role"] == "user" else 1 / 0
    rag.ask = broken(RuntimeError("first"), 0)
    with pytest.raises(RuntimeError, match="first"):  # not the error of saving it
        orch.chat("s", "What are N-glycans?", "u")
