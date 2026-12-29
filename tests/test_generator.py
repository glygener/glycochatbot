import json
from types import SimpleNamespace

from rag.config import RAGConfig
from rag.generator import FORMAT_ERROR_ANSWER, AnswerGenerator

from conftest import ROOT


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def bind(self, **kwargs):
        return self

    def invoke(self, messages):
        self.calls += 1
        return SimpleNamespace(content=self.replies.pop(0), additional_kwargs={})


def make(replies):
    config = RAGConfig.from_env(ROOT)
    llm = FakeLLM(replies)
    return AnswerGenerator(config, llm=llm), llm


def test_parses_json_and_bare_source_ids():
    payload = {"answer": "N-glycans are...", "confidence": "HIGH", "in_scope": True, "sources": [2, "3"]}
    gen, _ = make([json.dumps(payload)])
    result = gen.generate("q", "ctx")
    assert result.answer == "N-glycans are..."
    assert result.confidence == "high"
    assert [s.source_id for s in result.sources] == [2, 3]


def test_fenced_json_is_accepted():
    gen, _ = make(['```json\n{"answer": "Yes.", "sources": [{"source_id": "1"}]}\n```'])
    result = gen.generate("q", "ctx")
    assert result.answer == "Yes." and result.sources[0].source_id == 1


def test_retries_then_falls_back_to_prose_instead_of_500():
    prose = "Sialic acids are nine-carbon sugars found at the outer ends of glycan chains."
    gen, llm = make(["not json", prose])
    result = gen.generate("q", "ctx")
    assert llm.calls == 2
    assert result.answer == prose and result.confidence == "low"


def test_unusable_output_gives_polite_refusal():
    gen, _ = make(["{", "{"])
    result = gen.generate("q", "ctx")
    assert result.answer == FORMAT_ERROR_ANSWER and result.in_scope is False


def test_prompt_files_render():
    gen, _ = make([])
    messages = gen.prompt.invoke({
        "context": "[SOURCE 1 | Chapter 9: N-Glycans]\ntext",
        "question": "q",
        "history": "User: what are n-glycans\nAssistant: N-glycans are ...",
        "preferences": "",
    })
    text = messages.to_string()
    assert "SOURCE 1" in text and "JSON" in text
    assert "CONVERSATION SO FAR" in text and "what are n-glycans" in text


def test_generate_passes_history_to_prompt():
    seen = {}

    class Capture(FakeLLM):
        def invoke(self, messages):
            seen["text"] = messages.to_string()
            return super().invoke(messages)

    config = RAGConfig.from_env(ROOT)
    gen = AnswerGenerator(config, llm=Capture(['{"answer": "ok", "sources": []}']))
    gen.generate("Tell me more about it", "ctx", history="User: what is hyaluronan?\nAssistant: A GAG.")
    assert "what is hyaluronan?" in seen["text"]
    gen2 = AnswerGenerator(config, llm=Capture(['{"answer": "ok", "sources": []}']))
    gen2.generate("q", "ctx")
    assert "(no earlier messages)" in seen["text"]
