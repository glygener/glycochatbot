import dataclasses
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from langchain_core.documents import Document

from llm.config import resolve_llm_option
from rag.chapter_catalog import load_catalog
from rag.config import RAGConfig
from rag.generator import AnswerGenerator
from rag.pipeline import RAGPipeline
from rag.processor import QueryProcessor
from rag.schemas import RAGResponse

from conftest import ROOT


class FakeLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def bind(self, **kwargs):
        return self

    def invoke(self, messages):
        self.prompts.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(content=reply, additional_kwargs={})


def config_with(**changes):
    config = RAGConfig.from_env(ROOT)
    return dataclasses.replace(config, llm=dataclasses.replace(config.llm, **changes))


def generator(replies, **changes):
    gen = AnswerGenerator(config_with(**changes), llm=FakeLLM([]))
    gen._planner = FakeLLM(replies)
    return gen


def test_openai_option_turns_on_wider_context_and_sub_queries(monkeypatch):
    monkeypatch.setenv("LLM_OPTION", "openai")
    option = resolve_llm_option(ROOT)
    assert (option.top_k_rerank, option.max_chunks_per_chapter) == (12, 6)
    assert (option.sub_queries, option.sub_query_chunks, option.max_extra_chunks) == (4, 3, 8)
    assert option.sub_query_candidates == 30
    assert option.question_chunks == 1
    assert option.planner_reasoning_effort == "low"
    assert (option.related_score_margin, option.max_related_chapters) == (4.0, 3)


def test_free_option_keeps_sub_queries_off(monkeypatch):
    monkeypatch.setenv("LLM_OPTION", "free")
    option = resolve_llm_option(ROOT)
    assert option.sub_queries == 0
    assert option.question_chunks == 0
    assert (option.top_k_rerank, option.max_chunks_per_chapter) == (6, 3)


def test_plan_queries_parses_cleans_and_limits():
    reply = json.dumps({"queries": ["N-glycan  attachment", "O-glycan attachment", "", 7,
                                    "N-glycan  attachment", "consensus sequon", "extra"]})
    gen = generator([reply], sub_queries=3)
    assert gen.plan_queries("Compare N- and O-glycosylation") == [
        "N-glycan attachment", "O-glycan attachment", "consensus sequon",
    ]


def test_plan_queries_is_off_or_safe_on_errors():
    gen = generator([], sub_queries=0)
    assert gen.plan_queries("q") == []
    assert generator([RuntimeError("timeout")], sub_queries=4).plan_queries("q") == []
    assert generator(["not json"], sub_queries=4).plan_queries("q") == []


def test_planner_uses_low_effort_copy_of_the_model(monkeypatch):
    seen = []
    monkeypatch.setattr("rag.generator.create_chat_llm", lambda option: seen.append(option) or FakeLLM([]))
    gen = AnswerGenerator(config_with(provider="openai", reasoning_effort="medium"), llm=FakeLLM([]))
    gen._get_planner()
    gen._get_planner()
    assert len(seen) == 1 and seen[0].reasoning_effort == "low"
    assert gen.config.llm.reasoning_effort == "medium"  # the answer model is unchanged


def doc(text, chapter):
    return Document(page_content=text, metadata={"chapter_number": chapter})


class FakeRetriever:
    def __init__(self, results):
        self.results = results
        self.queries = []

    def retrieve(self, query, routed_chapters=None, k=None):
        self.queries.append((query, k))
        return self.results[query]


class FakeReranker:
    gate_applies = True

    def __init__(self):
        self.calls = 0

    def rerank(self, query, documents, routed_chapters=None, known=None):
        return [(d, 5.0 - i) for i, d in enumerate(documents)]

    def score(self, query, documents, known):
        return self.rerank(query, documents)

    def rerank_many(self, queries, document_lists, routed_chapters=None):
        self.calls += 1
        return [self.rerank(q, docs) for q, docs in zip(queries, document_lists)]


class FakeGenerator:
    def __init__(self, sub_queries):
        self.sub_queries = sub_queries
        self.context = None

    def plan_queries(self, question):
        return self.sub_queries

    def generate(self, question, context, history=""):
        self.context = context
        return RAGResponse(answer="A [SOURCE 1].", in_scope=True, sources=[])


def make_pipeline(results, plan, **changes):
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.config = config_with(**changes)
    pipeline.query_processor = QueryProcessor()
    pipeline.hyphens = SimpleNamespace(restore=lambda text: text.replace("Nglycan", "N-glycan"))
    pipeline.catalog = load_catalog(ROOT)
    pipeline.retriever = FakeRetriever(results)
    pipeline.reranker = FakeReranker()
    pipeline.gate = SimpleNamespace(passes=lambda ranked, scores_are_calibrated: bool(ranked))
    pipeline.generator = FakeGenerator(plan)
    pipeline._executor = ThreadPoolExecutor(max_workers=1)
    pipeline._planners = ThreadPoolExecutor(max_workers=1)
    pipeline._cpu_slots = threading.BoundedSemaphore(1)
    return pipeline


def test_sub_query_chunks_are_new_capped_and_after_main_results():
    main = [doc("m1", 9), doc("m2", 9)]
    results = {
        "q": main,
        "part a": [doc("m1", 9), doc("a1", 10), doc("a2", 10), doc("a3", 10), doc("a4", 10)],
        "part b": [doc("b1", 11), doc("a1", 10), doc("b2", 11)],
    }
    pipeline = make_pipeline(results, ["part a", "part b"], sub_queries=4, sub_query_chunks=3,
                             max_extra_chunks=4)
    added = pipeline._sub_query_chunks(["part a", "part b"], [], main)
    # The parts take turns; m1 is already shown, so part a moves on to its next best chunks.
    assert [d.page_content for d in added] == ["a1", "b1", "a2", "b2"]
    # each part is searched with the smaller candidate count, and reranked in one call
    assert ("part a", pipeline.config.sub_query_candidates) in pipeline.retriever.queries and pipeline.reranker.calls == 1

    pipeline.config = config_with(sub_queries=4, sub_query_chunks=3, max_extra_chunks=3)
    assert len(pipeline._sub_query_chunks(["part a", "part b"], [], main)) == 3


def test_question_chunks_never_take_a_place_from_the_parts():
    main = [doc("m1", 9)]
    results = {
        "part a": [doc("a1", 10), doc("a2", 10), doc("a3", 10)],
        "whole question": [doc("m1", 9), doc("a1", 10), doc("w1", 12), doc("w2", 12), doc("w3", 12)],
    }
    texts = {}
    for count in (0, 2):
        pipeline = make_pipeline(results, ["part a"], sub_queries=4, sub_query_chunks=3,
                                 max_extra_chunks=2, question_chunks=count)
        added = pipeline._sub_query_chunks(["part a"], [], main,
                                           question_ranked=pipeline._search_deeper("whole question", []))
        texts[count] = [d.page_content for d in added]
    assert texts[0] == ["a1", "a2"]
    # The same chunks, then the best ones for the whole question that are not shown yet.
    assert texts[2] == ["a1", "a2", "w1", "w2"]


def test_question_chunks_are_off_for_list_items_and_when_no_question_is_given():
    results = {"part a": [doc("a1", 10)]}
    pipeline = make_pipeline(results, ["part a"], sub_queries=4, question_chunks=3)
    added = pipeline._sub_query_chunks(["part a"], [], [])
    assert [d.page_content for d in added] == ["a1"]
    assert len(pipeline.retriever.queries) == 1


def test_ask_adds_sub_query_chunks_to_the_context():
    results = {"q": [doc("main chunk", 9)], "part": [doc("part chunk", 10)]}
    pipeline = make_pipeline(results, ["part"], sub_queries=4)
    pipeline.ask("q")
    context = pipeline.generator.context
    assert context.index("main chunk") < context.index("part chunk")
    assert "[SOURCE 2" in context


def test_part_scores_do_not_hide_chapters_related_to_the_question():
    main = [doc("m1", 10)]
    results = {"part": [doc("p1", 18)], "whole question": [doc("m1", 10), doc("w1", 9)]}
    pipeline = make_pipeline(results, ["part"], sub_queries=4, question_chunks=1)
    score_of = {id(main[0]): 4.0}
    added = pipeline._sub_query_chunks(["part"], [], main, score_of,
                                       question_ranked=pipeline._search_deeper("whole question", []))
    by_text = {d.page_content: score_of.get(id(d)) for d in added}
    assert by_text["p1"] is None
    assert by_text["w1"] is not None


def test_follow_up_chunks_are_marked_for_the_model():
    results = {"q": [doc("main chunk", 9)], "part": [doc("part chunk", 10)]}
    pipeline = make_pipeline(results, ["part"], sub_queries=4)
    pipeline.ask("q")
    context = pipeline.generator.context
    heading = "FOLLOW-UP SOURCES (found by searching for each part of the question: part)"
    assert context.index("main chunk") < context.index(heading) < context.index("[SOURCE 2")


def test_no_follow_up_heading_without_follow_up_chunks():
    results = {"q": [doc("main chunk", 9)], "part": [doc("main chunk", 9)]}
    pipeline = make_pipeline(results, ["part"], sub_queries=4)
    pipeline.ask("q")
    assert "FOLLOW-UP" not in pipeline.generator.context


def test_ask_restores_lost_hyphens_for_search_planner_and_model():
    results = {"What is an N-glycan?": [doc("main chunk", 9)], "part": [doc("part chunk", 10)]}
    pipeline = make_pipeline(results, ["part"], sub_queries=4)
    seen = []
    pipeline.generator.plan_queries = lambda q: seen.append(q) or ["part"]
    generate = pipeline.generator.generate
    pipeline.generator.generate = lambda q, c, h="": seen.append(q) or generate(q, c, h)
    typed = "What is an Nglycan?"
    pipeline.ask(typed, routing_text=typed, question=typed)
    assert pipeline.retriever.queries[0][0] == "What is an N-glycan?"
    assert seen == ["What is an N-glycan?"] * 2


def test_ask_skips_sub_queries_when_turned_off():
    results = {"q": [doc("main chunk", 9)], "part": [doc("part chunk", 10)]}
    pipeline = make_pipeline(results, ["part"], sub_queries=0)
    pipeline.ask("q")
    assert "part chunk" not in pipeline.generator.context
    assert pipeline.retriever.queries == [("q", None)]


def test_failed_sub_query_search_does_not_break_the_answer():
    results = {"q": [doc("main chunk", 9)]}  # "missing" raises KeyError in the fake retriever
    pipeline = make_pipeline(results, ["missing"], sub_queries=4)
    response = pipeline.ask("q")
    assert response.in_scope and "main chunk" in pipeline.generator.context


def test_rerank_many_scores_all_queries_in_one_model_call():
    from rag.reranker import BGEReranker

    class Model:
        calls = []

        def predict(self, pairs, show_progress_bar=False):
            self.calls.append(list(pairs))
            return [len(text) for _, text in pairs]

    reranker = BGEReranker(config_with(top_k_rerank=2, max_chunks_per_chapter=0))
    reranker._model = Model()
    lists = [[doc("aa", 1), doc("aaaa", 2), doc("a", 3)], [doc("bbb", 4)], []]
    ranked = reranker.rerank_many(["q1", "q2", "q3"], lists)
    assert len(Model.calls) == 1 and len(Model.calls[0]) == 4
    assert [[d.page_content for d, _ in r] for r in ranked] == [["aaaa", "aa"], ["bbb"], []]
    assert [d.page_content for d, _ in reranker.rerank("q", lists[0])] == ["aaaa", "aa"]


def test_known_scores_are_used_again_and_change_nothing():
    from rag.reranker import BGEReranker

    class Model:
        def __init__(self):
            self.scored = []

        def predict(self, pairs, show_progress_bar=False):
            self.scored += [text for _, text in pairs]
            return [len(text) for _, text in pairs]

    first = [doc("aa", 1), doc("aaaa", 2)]
    second = [*first, doc("aaa", 3), doc("a", 4)]
    reranker = BGEReranker(config_with(top_k_rerank=4, max_chunks_per_chapter=0))
    reranker._model = Model()
    known = {}
    reranker.rerank("q", first, known=known)
    again = reranker.rerank("q", second, known=known)
    assert reranker._model.scored == ["aa", "aaaa", "aaa", "a"]  # none of them twice
    assert again == reranker.rerank("q", second)


def test_planning_runs_during_the_search_in_the_context_of_the_request():
    from contextvars import ContextVar

    results = {"q": [doc("main chunk", 9)], "part": [doc("part chunk", 10)]}
    pipeline = make_pipeline(results, ["part"], sub_queries=4)
    request, started, seen = ContextVar("request", default=None), threading.Event(), []
    rerank = pipeline.reranker.rerank
    pipeline.reranker.score = lambda q, docs, known: [(d, 5.0) for d in docs]

    def plan(question):
        seen.append(request.get())
        started.set()
        return ["part"]

    def rank(query, documents, **kwargs):
        assert started.wait(5)  # would never be set if planning waited for all the scores
        return rerank(query, documents, **kwargs)

    pipeline.generator.plan_queries, pipeline.reranker.rerank = plan, rank
    request.set("mine")
    response = pipeline.ask("q")
    assert seen == ["mine"] and "part chunk" in pipeline.generator.context
    assert list(response.step_seconds) == ["search", "planning", "more_search", "answer", "total"]


@pytest.mark.parametrize("first,final,calls", [(-9, -9, 0), (-9, 3, 1), (3, 3, 1)])
def test_refused_questions_make_no_planner_call_and_others_one(first, final, calls):
    """Also when the first few passages are poor and a later one is good."""
    from rag.gate import RetrievalGate

    pipeline = make_pipeline({"q": [doc("main chunk", 9)], "part": []}, ["part"], sub_queries=4)
    pipeline.gate = RetrievalGate(pipeline.config)
    pipeline.reranker.score = lambda q, docs, known: [(d, first) for d in docs]
    pipeline.reranker.rerank = lambda q, docs, routed_chapters=None, known=None: [(d, final) for d in docs]
    planned = []
    pipeline.generator.plan_queries = lambda q: planned.append(q) or ["part"]
    assert pipeline.ask("q").in_scope == bool(calls) and len(planned) == calls
