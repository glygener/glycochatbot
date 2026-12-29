"""The search models are loaded at the start of the API, once, also if questions come meanwhile."""

import threading
import time
from types import SimpleNamespace

import pytest

from api import dependencies
from rag.pipeline import RAGPipeline


@pytest.fixture
def built(monkeypatch):
    """Notes what happens to pipelines that are slow to build."""
    events = []

    class Slow:
        def __init__(self):
            events.append("built")
            time.sleep(0.05)

        def warm_up(self):
            events.append("warm")

    monkeypatch.setattr(dependencies, "RAGPipeline", Slow)
    monkeypatch.setattr(dependencies, "_rag", None)
    return events


def test_models_are_loaded_once(built):
    loading = dependencies.load_rag_in_background()
    got = []
    questions = [threading.Thread(target=lambda: got.append(dependencies.get_rag_pipeline())) for _ in range(5)]
    for thread in questions:
        thread.start()
    for thread in [loading, *questions]:
        thread.join()
    assert built == ["built", "warm"] and len({id(p) for p in got}) == 1


def test_failure_at_the_start_leaves_it_to_the_first_question(built, monkeypatch):
    slow = dependencies.RAGPipeline
    monkeypatch.setattr(dependencies, "RAGPipeline", lambda: 1 / 0)
    dependencies.load_rag_in_background().join()
    monkeypatch.setattr(dependencies, "RAGPipeline", slow)
    assert isinstance(dependencies.get_rag_pipeline(), slow)


def test_warm_up_searches_without_the_model_and_never_fails():
    calls = []
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.hyphens = SimpleNamespace(restore=lambda text: calls.append("terms") or text)
    pipeline.query_processor = SimpleNamespace(process=lambda text: text)
    pipeline.retriever = SimpleNamespace(retrieve=lambda q, routed_chapters: calls.append("search") or ["passage"])
    pipeline.reranker = SimpleNamespace(rerank=lambda q, found: calls.append(found))
    pipeline.warm_up()
    assert calls == ["terms", "search", ["passage"]]
    pipeline.retriever = None
    pipeline.warm_up()
