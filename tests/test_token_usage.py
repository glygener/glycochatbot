"""Tokens reported by the provider are saved with the question and the answer."""

import json
from types import SimpleNamespace

from api.orchestrator import ChatOrchestrator
from llm.usage import record_usage, track_usage
from rag.config import RAGConfig
from rag.generator import AnswerGenerator
from rag.schemas import RAGResponse
from session.tokens import count_tokens, message_tokens

from conftest import ROOT


class FakeLLM:
    def __init__(self, *replies):
        self.replies = list(replies)

    def bind(self, **kwargs):
        return self

    def invoke(self, messages):
        text, tokens = self.replies.pop(0)
        usage = {"input_tokens": tokens, "output_tokens": 9} if tokens else None
        return SimpleNamespace(content=text, additional_kwargs={}, usage_metadata=usage)


def test_every_model_call_is_added_up_including_retries():
    answer = json.dumps({"answer": "Sugar chains.", "sources": [], "in_scope": True})
    llm = FakeLLM((json.dumps({"question": "What are N-glycans?"}), 100), ("not json", 4000), (answer, 4000))
    generator = AnswerGenerator(RAGConfig.from_env(ROOT), llm=llm)
    generator._planner = FakeLLM((json.dumps({"queries": ["N-glycan core"]}), 30))
    with track_usage() as usage:
        generator.condense("What are they?", "User: N-glycans")
        generator.plan_alone("What are N-glycans?")
        generator.generate("What are N-glycans?", "context")
    planned = 30 if generator.config.sub_queries > 0 else 0
    calls = 4 if planned else 3
    assert usage.input_tokens == 100 + planned + 8000
    assert usage.output_tokens == 9 * calls
    assert usage.total_tokens == usage.input_tokens + usage.output_tokens


def test_calls_without_usage_and_outside_an_answer_are_ignored():
    record_usage(SimpleNamespace(usage_metadata={"input_tokens": 5}))
    with track_usage() as usage:
        record_usage(SimpleNamespace(content="x"))
    assert usage.input_tokens == usage.output_tokens == usage.total_tokens == 0


def test_message_tokens_adds_text_and_citations():
    assert message_tokens("Hello there", None) == count_tokens("Hello there")
    assert message_tokens("Hello there", "[1]") == count_tokens("Hello there") + count_tokens("[1]")


def test_question_gets_input_tokens_and_answer_gets_output_tokens():
    saved, read = [], {}

    def add_message(sid, **kwargs):
        saved.append(kwargs)
        return SimpleNamespace(id=len(saved))

    store = SimpleNamespace(
        get_session=lambda sid, owner: SimpleNamespace(),
        get_messages=lambda sid: [],
        add_message=add_message,
        get_preferences=lambda sid: [],
        set_input_tokens=read.__setitem__,
    )

    def ask(*args, **kwargs):
        record_usage(SimpleNamespace(
            usage_metadata={"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200}))
        return RAGResponse(answer="Sugar chains.", in_scope=True)

    chat = ChatOrchestrator(store, rag=SimpleNamespace(config=RAGConfig.from_env(ROOT), ask=ask))
    chat.chat("s", "What are N-glycans?", None)
    chat.chat("s", "Who are you?", None)  # answered without the model
    assert read == {1: 1000, 3: 0}
    assert [(m.get("output_tokens"), m.get("total_tokens")) for m in saved] == [
        (None, None), (200, 1200), (None, None), (0, 0)]
