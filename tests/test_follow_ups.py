"""Messages in a running chat: planned alone first, and with the conversation if needed."""

import json

import pytest
from conftest import ROOT
from rag.config import RAGConfig
from rag.follow_ups import points_back
from rag.gate import RetrievalGate
from rag.generator import AnswerGenerator, MessagePlan
from rag.pipeline import MORE_CONTEXT_ANSWER, NOT_FOUND_ANSWER, NOT_FOUND_AS_UNDERSTOOD, OFF_TOPIC_ANSWER
from rag.schemas import RAGResponse
from rag.words import WordIndex
from test_conversation_memory import FakeLLM
from test_sub_queries import ask_in_chat, chat_pipeline, doc

FULL = "Which sugar is added first in N-glycan synthesis?"


def test_only_short_messages_that_point_back_skip_the_first_call():
    for message in ("Why not?", "Which enzymes make it?", "And in plants?", "What about type O?",
                    "Explain the second point of your first answer", "Summarize that"):
        assert points_back(message)
    for message in ("What is chitin?", "Which sugar is added first?", "What is the capital of France?",
                    "What defines a lectin, and how is it functionally distinguished from an antibody?"):
        assert not points_back(message)


def alone(question):
    """The first planner call's plan for a complete question."""
    return MessagePlan(False, question, True, ["part"])


INCOMPLETE = MessagePlan(True, "", False, [])  # the first call says: this needs the chat


def pipeline_with(results, first, plan=None, score=lambda q: 5.0):
    """Notes in ``calls`` which planner call read which message."""
    pipeline = chat_pipeline(None, results)
    pipeline.calls = []
    pipeline.generator.plan_alone = lambda q, words=(), translate=False: pipeline.calls.append(("alone", q)) or first
    pipeline.generator.plan_message = lambda q, c, words=(), translate=False: pipeline.calls.append(("chat", q)) or plan
    pipeline.gate = RetrievalGate(pipeline.config)
    pipeline.reranker.score = lambda q, docs, known: [(d, score(q)) for d in docs]
    pipeline.reranker.rerank = lambda q, docs, routed_chapters=None, known=None: [(d, score(q)) for d in docs]
    return pipeline


def test_new_question_is_planned_without_the_conversation():
    typed = "What is chitin?"
    pipeline = pipeline_with({typed: [doc("main chunk", 9)], "part": [doc("part chunk", 10)]}, alone(typed))
    response = ask_in_chat(pipeline, typed)
    assert pipeline.calls == [("alone", typed)] and pipeline.generator.asked == [typed]
    assert pipeline.retriever.queries[0][0] == typed and "part chunk" in pipeline.generator.context
    assert response.names_topic is True and "follow_up" not in response.step_seconds


@pytest.mark.parametrize("score", [5.0, -9.0])
def test_follow_up_found_by_the_first_call_is_searched_as_a_full_question(score):
    """Also when nothing in the books fits the message as typed."""
    typed = "Which sugar is added first?"
    pipeline = pipeline_with({typed: [doc("other topic", 1)], FULL: [doc("main chunk", 9)], "part": []}, INCOMPLETE,
                             MessagePlan(True, FULL, False, ["part"]), lambda q: 5.0 if q == FULL else score)
    response = ask_in_chat(pipeline, typed)
    assert pipeline.calls == [("alone", typed), ("chat", typed)]
    assert response.in_scope and pipeline.generator.asked == [f"{typed}\n\n(In full: {FULL})"]
    assert "main chunk" in pipeline.generator.context and "other topic" not in pipeline.generator.context
    assert response.names_topic is False and "follow_up" in response.step_seconds


def test_message_that_points_back_needs_one_call():
    pipeline = pipeline_with({FULL: [doc("main chunk", 9)], "part": []}, INCOMPLETE, MessagePlan(True, FULL, False, ["part"]))
    assert ask_in_chat(pipeline, "Why not?").in_scope and pipeline.calls == [("chat", "Why not?")]


def test_off_topic_question_is_refused_without_reading_the_conversation():
    typed = "What is the capital of France?"
    pipeline = pipeline_with({typed: [doc("poor", 1)]}, alone(typed), score=lambda q: -9.0)
    assert not ask_in_chat(pipeline, typed).in_scope
    assert pipeline.calls == [("alone", typed)] and pipeline.generator.asked == []


def test_if_both_calls_fail_the_previous_question_helps_the_search():
    typed = "Which sugar is added first?"
    pipeline = pipeline_with({typed: [doc("other", 1)], f"{typed} + previous": [doc("main chunk", 9)], "not used": []}, None)
    assert ask_in_chat(pipeline, typed).in_scope and pipeline.retriever.queries[-1][0] != typed
    assert "main chunk" in pipeline.generator.context


def planner(reply):
    generator = AnswerGenerator(RAGConfig.from_env(ROOT), llm=FakeLLM([]))
    generator._planner = FakeLLM([reply])
    return generator


def test_plan_alone_reads_the_reply_and_is_safe_on_errors():
    def plan(reply):
        return planner(reply).plan_alone("What is chitin?")

    assert plan(json.dumps({"stands_alone": True, "queries": ["chitin structure"]})) == MessagePlan(
        False, "What is chitin?", True, ["chitin structure"])
    assert plan(json.dumps({"stands_alone": True, "queries": []})).off_topic
    needs_chat = plan(json.dumps({"stands_alone": False, "queries": ["x y z"]}))
    assert needs_chat.follow_up and not needs_chat.queries and not needs_chat.off_topic
    for reply in (json.dumps({"queries": ["x y z"]}),
                  "no json", TimeoutError("slow")):
        assert plan(reply) is None


def test_only_words_that_nobody_knows_may_be_misspelled():
    index = WordIndex([("1", "Chitin and siglecs")], {"where", "found", "what"})
    assert index.unknown("Where is kitin found, and what is ST6GAL1 or chitin?") == ["kitin"]
    assert WordIndex([("1", "Chitin")]).unknown("Where is kitin?") == []  # no vocabulary: no guesses


def test_corrected_follow_up_is_kept_apart_from_the_full_question():
    reply = {"stands_alone": False, "question": "Which organisms make chitin?", "queries": ["x y z"],
             "corrected": "Which organisms make it?"}
    plan = planner(json.dumps(reply)).plan_message("Which orgnisms make it?", "1. What is chitin?", ["orgnisms"])
    assert (plan.question, plan.corrected) == ("Which organisms make chitin?", "Which organisms make it?")
    assert planner(json.dumps(reply)).plan_message("Which organisms make it?", "1. x").corrected == "Which organisms make it?"


def test_planner_may_correct_only_the_misspelled_words():
    typed = "Where is kitin found?"

    def question(corrected, words=("kitin",)):
        reply = json.dumps({"stands_alone": True, "queries": [], "corrected": corrected})
        return planner(reply).plan_alone(typed, words).question

    assert question("Where is chitin found?") == "Where is chitin found?"
    assert question("Where is chitin found?", ()) == typed
    for other in ("", "In which organisms is chitin found?", "Where is chitin found? " + "And more. " * 5):
        assert question(other) == typed
    assert question("Where is chitin located?") == "Where is chitin found?"  # only the allowed word


@pytest.mark.parametrize("typed,call", [("Where is kitin?", "alone"), ("Where is kitin and who makes it?", "chat")])
def test_misspelled_question_in_a_chat_is_corrected_before_the_search(typed, call):
    fixed = typed.replace("kitin", "chitin")
    plan = MessagePlan(False, fixed, True, ["part"])
    pipeline = pipeline_with({fixed: [doc("main chunk", 9)], "part": []}, plan, plan)
    pipeline.hyphens.words = WordIndex([("1", "chitin")], {"where", "makes"})
    response = ask_in_chat(pipeline, typed)
    assert response.searched_question == response.corrected_question == fixed and pipeline.calls == [(call, typed)]
    assert [q for q, _ in pipeline.retriever.queries][0] == fixed
    assert pipeline.generator.asked == [fixed]


def test_misspelled_first_question_is_corrected_too():
    plan = MessagePlan(False, "Where is chitin?", True, ["part"])
    pipeline = pipeline_with({"Where is chitin?": [doc("main chunk", 9)], "part": []}, plan)
    pipeline.hyphens.words = WordIndex([("1", "chitin")], {"where"})
    assert pipeline.ask("Where is kitin?").in_scope and pipeline.calls == [("alone", "Where is kitin?")]


@pytest.mark.parametrize("first,plan,typed,words,kept", [
    (alone("What is chitin?"), None, "What is chitin?", set(), False),
    (None, MessagePlan(False, "What is chitin?", True, ["part"]), "What is chitin?", set(), False),
    (alone("What is chitin?"), None, "What is kitin?", {"what"}, False),  # its spelling is corrected first
    (INCOMPLETE, MessagePlan(True, FULL, False, ["part"]), "Which sugar is added first?", set(), True),
    (None, None, "What is chitin?", set(), True),  # both calls failed: it may be a follow-up
])
def test_model_sees_the_chat_only_with_a_follow_up(first, plan, typed, words, kept):
    pipeline = pipeline_with({q: [doc("main chunk", 9)] for q in ("What is chitin?", FULL, typed, f"{typed} + previous")} | {"part": []},
                             first, plan)
    if words:
        pipeline.hyphens.words = WordIndex([("1", "chitin")], words)
    generate, seen = pipeline.generator.generate, []
    pipeline.generator.generate = lambda q, c, h="": seen.append(h) or generate(q, c, h)
    assert ask_in_chat(pipeline, typed).in_scope
    assert seen == ["User: x" if kept else ""]


def off_topic(question, follow_up=False):
    return MessagePlan(follow_up, question, True, [], off_topic=True)


@pytest.mark.parametrize("first,plan,typed,reply", [
    (off_topic("Who won?"), None, "Who won the match?", OFF_TOPIC_ANSWER),
    (alone("What is chitin?"), None, "What is chitin?", NOT_FOUND_ANSWER),
    (INCOMPLETE, MessagePlan(True, FULL, False, ["part"]), "Which sugar is added first?", NOT_FOUND_AS_UNDERSTOOD),
    (INCOMPLETE, off_topic("What is the capital of Spain?", True), "And of Spain?", OFF_TOPIC_ANSWER),
    (INCOMPLETE, MessagePlan(True, "", False, [], ask="Which enzyme do you mean?"), "Why not?", "Which enzyme do you mean?"),
])
def test_reply_in_a_chat_says_why_there_is_no_answer(first, plan, typed, reply):
    pipeline = pipeline_with({typed: [doc("poor", 1)], FULL: [doc("poor", 1)],
                              "What is the capital of Spain?": [doc("poor", 1)]}, first, plan, lambda q: -9.0)
    response = ask_in_chat(pipeline, typed)
    assert (response.in_scope, response.answer, pipeline.generator.asked) == (False, reply, [])


@pytest.mark.parametrize("score", [5.0, -9.0])
@pytest.mark.parametrize("words", [set(), {"know"}])
def test_first_message_without_a_topic_is_asked_for_context(score, words):
    typed = "Why is that unknwon?"
    pipeline = pipeline_with({typed: [doc("any", 1)]}, INCOMPLETE, score=lambda q: score)
    pipeline.hyphens.words = WordIndex([("1", "chitin")], words)
    response = pipeline.ask(typed)
    assert (response.in_scope, response.answer, response.names_topic) == (False, MORE_CONTEXT_ANSWER, False)
    assert pipeline.calls == [("alone", typed)] and pipeline.generator.asked == []


@pytest.mark.parametrize("first,reply", [(off_topic("q"), OFF_TOPIC_ANSWER), (alone("q"), NOT_FOUND_ANSWER), (None, NOT_FOUND_ANSWER)])
def test_first_question_without_an_answer(first, reply):
    pipeline = pipeline_with({"q": [doc("poor", 1)]}, first, score=lambda q: -9.0)
    assert pipeline.ask("q").answer == reply


@pytest.mark.parametrize("answer,shown", [("Not covered.", NOT_FOUND_ANSWER), ("Please try again.", "Please try again.")])
def test_only_a_bare_reason_of_the_model_is_replaced(answer, shown):
    pipeline = pipeline_with({"q": [doc("main chunk", 9)], "part": []}, alone("q"))
    pipeline.generator.generate = lambda q, c, h="": RAGResponse(
        answer=answer, in_scope=False, refusal_reason="Not covered.")
    assert pipeline.ask("q").answer == shown


def test_plan_message_can_ask_the_user():
    def plan(**reply):
        return planner(json.dumps({"stands_alone": False, "question": FULL, "queries": ["x y z"], **reply})).plan_message("Why?", "1. x")

    assert plan(ask="Which file do you mean?").ask == "Which file do you mean?"
    assert plan(ask="").question == FULL and not plan(ask="").off_topic and plan(queries=[]).off_topic
    assert plan(ask="Which one?", stands_alone=True).ask == ""


def test_message_about_an_earlier_question_is_not_the_list_of_questions():
    from session.router import QuestionType, classify_question

    for message in ("What was my last question?", "What did I ask about chitin?", "List the questions I asked"):
        assert classify_question(message) == QuestionType.SESSION_RECAP
    for message in ("Tell me more about my last question", "Explain my previous question", "Tell me something about the first question I asked"):
        assert classify_question(message) == QuestionType.TEXTBOOK_RAG


@pytest.mark.parametrize("typed,fixed,shown", [
    ("What is chitin?", "", []),
    ("Which sugar is added first?", "", []),  # the user knows what the follow-up is about
    ("Which suger is added first?", "Which sugar is added first?", ["Which sugar is added first?"]),
    ("Which Nglycan is made first?", "", ["Which N-glycan is made first?"]),
])
def test_page_is_told_before_the_answer_what_was_corrected_but_not_the_topic(typed, fixed, shown):
    follow_up = typed != "What is chitin?"
    chunks = {q: [doc("main chunk", 9)] for q in (typed, *shown, FULL)}
    pipeline = pipeline_with({**chunks, "part": []},
                             INCOMPLETE if follow_up else alone(typed),
                             MessagePlan(True, FULL, False, ["part"], corrected=fixed))
    if fixed:
        pipeline.hyphens.words = WordIndex([("1", "sugar")], {"which", "is", "added", "first"})
    generate, events = pipeline.generator.generate, []
    pipeline.generator.generate = lambda q, c, h="", on_text=None: generate(q, c, h)
    response = pipeline.ask(typed, routing_text=typed, history="User: x", question=typed, condense=True,
                            conversation="1. x", on_progress=lambda *event: events.append(event))
    assert response.searched_question == (FULL if follow_up else typed)
    assert [text for kind, text in events if kind == "corrected_question"] == shown
    assert response.corrected_question == (shown[0] if shown else None)
    assert events[-1] == ("stage", "preparing")
