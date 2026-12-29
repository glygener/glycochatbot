"""What a user asks of all answers in a chat ("Keep answers short from now on")."""

import json

import pytest
from conftest import ROOT
from rag.config import RAGConfig
from rag.generator import NEXT_ONLY, AnswerGenerator, MessagePlan, preferences_block
from rag.pipeline import _preferences_reply
from rag.stage_timer import StageTimer
from session.router import QuestionType
from test_conversation_memory import FakeLLM, FakeStore
from test_follow_ups import FULL, INCOMPLETE, pipeline_with
from test_sub_queries import ask_in_chat, doc

SHORT, SPANISH = "Keep answers short.", "Answer in Spanish."


def planner(reply):
    generator = AnswerGenerator(RAGConfig.from_env(ROOT), llm=FakeLLM([]))
    generator._planner = FakeLLM([json.dumps(reply)])
    return generator


def plan(message="What is chitin? Keep it short from now on.", saved=(), misspelled=(), **reply):
    return planner({"stands_alone": True, "queries": ["chitin structure"], **reply}).plan_alone(message, misspelled, saved)


def test_ordinary_message_changes_nothing():
    for reply in ({}, {"preferences_add": [], "preferences_remove": [], "rest": ""}, {"preferences_only": True},
                  {"preferences_add": "x", "preferences_remove": None}, {"preferences_remove": [7]}):
        read = plan(saved=[SHORT], **reply)
        assert (read.preferences, read.asked, read.only_preferences) == (None, "", False)


def test_preferences_are_added_replaced_and_removed():
    def after(saved, **reply):
        return plan(saved=saved, **reply).preferences

    assert after([], preferences_add=[SHORT]) == [SHORT]
    assert after([SHORT], preferences_add=[SPANISH, SPANISH]) == [SHORT, SPANISH]
    assert after([SHORT, SPANISH], preferences_add=["Give long answers."], preferences_remove=[1]) == [SPANISH, "Give long answers."]
    assert after([SHORT, SPANISH], preferences_remove=["2"]) == [SHORT]
    assert after([SHORT], preferences_add=[SHORT.upper(), SPANISH]) == [SHORT.upper(), SPANISH]
    many = after([f"p{n}" for n in range(10)], preferences_add=["x" * 500])
    assert len(many) == 10 and many[0] == "p1" and len(many[-1]) == 200


def test_repeated_preference_is_no_change_and_references_cannot_be_left_out():
    assert plan(saved=[SHORT], preferences_add=["keep answers short"]).preferences is None
    for wish in ("Do not include references.", "Answer without citations"):
        read = plan("No references please", saved=[SHORT], preferences_add=[wish], preferences_only=True, queries=[])
        assert read.preferences == [SHORT] and read.references_stay
        assert _preferences_reply(read, [SHORT], StageTimer()).answer.startswith("The references stay")
    assert plan(preferences_add=["Focus on natural sources of chitin."]).preferences


def test_question_is_kept_apart_from_the_preference():
    assert plan(preferences_add=[SHORT], rest="What is chitin?").asked == "What is chitin?"
    typed = "What is chitin? Keep it short from now on."
    assert plan(preferences_add=[SHORT], rest="Explain the polymer chitin").asked == typed  # reworded
    read = plan("What is kitin? Keep it short.", misspelled=["kitin"], preferences_add=[SHORT],
                rest="What is kitin?", corrected="What is chitin? Keep it short.")
    assert (read.asked, read.question) == ("What is chitin?", "What is chitin? Keep it short.")


def test_message_with_only_a_preference():
    for method in ("plan_alone", "plan_message"):
        generator = planner({"stands_alone": False, "queries": [], "preferences_add": [SHORT], "preferences_only": True})
        read = getattr(generator, method)("Keep answers short", *(["1. x"] if method == "plan_message" else []))
        assert read.only_preferences and read.preferences == [SHORT] and not (read.follow_up or read.off_topic)


def test_planner_and_model_get_the_saved_preferences():
    generator = planner({"stands_alone": True, "queries": ["x y z"]})
    invoke, asked = generator._planner.invoke, []
    generator._planner.invoke = lambda messages: asked.append(messages.to_messages()[1].content) or invoke(messages)
    generator.plan_alone("What is chitin?", (), [SHORT, SPANISH])
    assert "SAVED PREFERENCES:\n1. Keep answers short.\n2. Answer in Spanish." in asked[0]
    values = {"context": "c", "question": "q", "history": "h"}
    without = generator.prompt.invoke({**values, "preferences": preferences_block([])}).to_messages()[1].content
    with_one = generator.prompt.invoke({**values, "preferences": preferences_block([SHORT])}).to_messages()[1].content
    assert "PREFERENCES" not in without and "CONTEXT:\nc\n\nQUESTION:\nq" in without
    assert with_one.index("- Keep answers short.") < with_one.index("QUESTION:\nq")


def recording(pipeline):
    generate, seen = pipeline.generator.generate, []

    def record(q, c, h="", preferences=(), on_text=None, style=()):
        seen.append((q, h, list(preferences), *([list(style)] if style else [])))
        return generate(q, c, h)

    pipeline.generator.generate = record
    return seen


@pytest.mark.parametrize("score", [5.0, -9.0])
@pytest.mark.parametrize("in_chat", [True, False])
def test_question_with_a_preference_is_searched_without_it(in_chat, score):
    typed, asked = "What is chitin? Short answers from now on.", "What is chitin?"
    read = MessagePlan(False, typed, True, ["part"], preferences=[SHORT], asked=asked)
    pipeline = pipeline_with({typed: [doc("noise", 1)], asked: [doc("main chunk", 9)], "part": []}, read,
                             score=lambda q: 5.0 if q == asked else score)
    seen = recording(pipeline)
    response = ask_in_chat(pipeline, typed) if in_chat else pipeline.ask(typed)
    assert response.in_scope and seen == [(asked, "", [SHORT])] and pipeline.calls == [("alone", typed)]
    assert response.preferences == [SHORT] and response.searched_question == asked
    assert response.corrected_question is None  # nothing to correct: not shown
    assert "main chunk" in pipeline.generator.context and "noise" not in pipeline.generator.context


def test_question_that_seems_to_point_back_is_searched_once():
    typed, asked = "What is chitin? Keep it short from now on.", "What is chitin?"
    pipeline = pipeline_with({asked: [doc("main chunk", 9)], "part": []}, None,
                             MessagePlan(False, typed, True, ["part"], preferences=[SHORT], asked=asked))
    seen = recording(pipeline)
    assert ask_in_chat(pipeline, typed).preferences == [SHORT] and pipeline.calls == [("chat", typed)]
    assert seen == [(asked, "", [SHORT])] and pipeline.retriever.queries[0][0] == asked


def test_follow_up_with_a_preference():
    typed = "Why not? Always answer in Spanish."
    pipeline = pipeline_with({typed: [doc("noise", 1)], FULL: [doc("main chunk", 9)], "part": []}, INCOMPLETE,
                             MessagePlan(True, FULL, False, ["part"], preferences=[SPANISH], asked="Why not?"))
    seen = recording(pipeline)
    response = ask_in_chat(pipeline, typed)
    assert seen[0][1:] == ("User: x", [SPANISH]) and response.preferences == [SPANISH]


@pytest.mark.parametrize("score", [5.0, -9.0])
@pytest.mark.parametrize("before,now,start", [
    ([], [SHORT], "Got it."), ([SHORT], [], "All your preferences in this chat are cleared."), ([SHORT, SPANISH], [SHORT], f"Cleared: {SPANISH}"), ([SHORT], [SHORT], "In this chat"), ([], [], "There are no preferences saved"),
])
def test_message_with_only_a_preference_gets_a_short_reply(before, now, start, score):
    typed = "Keep answers short"
    read = MessagePlan(False, typed, False, [], preferences=now, only_preferences=True)
    for first, plan_of_chat, message in ((read, None, typed), (None, read, "Keep your answers short")):
        pipeline = pipeline_with({message: [doc("any", 1)]}, first, plan_of_chat, lambda q: score)
        pipeline.generator.plan_alone = lambda q, words=(), saved=(), f=first: f
        pipeline.generator.plan_message = lambda q, c, words=(), saved=(), p=plan_of_chat: p
        response = pipeline.ask(message, routing_text=message, history="User: x", question=message, condense=True,
                                conversation="1. x", preferences=before)
        assert response.answer.startswith(start) and response.only_preferences and response.names_topic is False
        assert all(f"- {p}" in response.answer for p in now) and pipeline.generator.asked == []


def test_saved_preferences_are_used_and_the_response_changes_nothing():
    pipeline = pipeline_with({"q": [doc("main chunk", 9)], "part": []}, MessagePlan(False, "q", True, ["part"]))
    given = []
    pipeline.generator.plan_alone = lambda q, words=(), saved=(): given.append(saved) or MessagePlan(False, "q", True, ["part"])
    seen = recording(pipeline)
    response = pipeline.ask("q", preferences=[SHORT])
    assert seen == [("q", "", [SHORT])] and given == [[SHORT]] and response.preferences is None


def test_small_model_may_not_say_that_nothing_else_is_asked():
    reply = {"queries": [], "preferences_only": False, "rest": ""}
    assert plan("Forget my preferences", saved=[SHORT], preferences_remove=[1], **reply).only_preferences
    assert plan("Keep answers short", preferences_add=[SHORT], **reply).only_preferences
    assert not plan("Why not?", saved=[SHORT], **reply).only_preferences


def test_number_that_a_small_model_leaves_out_is_kept(monkeypatch):
    monkeypatch.setenv("LLM_OPTION", "free")
    reply = {"queries": [], "preferences_only": True, "rest": ""}
    typed = "Always keep answers under 40 words"
    assert plan(typed, preferences_add=[SHORT], **reply).preferences == [typed]
    assert plan(typed, preferences_add=["Keep answers under 40 words."], **reply).preferences == ["Keep answers under 40 words."]
    assert plan("Next answer in 3 sentences", preferences_next=[SHORT], **reply).preferences == [NEXT_ONLY + "Next answer in 3 sentences"]
    assert plan("Forget the 40 words", saved=[SHORT], preferences_remove=[1], **reply).preferences == []


def test_table_for_this_answer_is_not_kept_for_the_next_by_a_small_model(monkeypatch):
    """The reply of gpt-oss-20b to "Give that in a table": the style twice, or for the next answer, and no queries."""
    table = "Use a table."
    reply = {"stands_alone": False, "refers_to": [2], "question": "Give the main types of lectins in a table",
             "names_topic": True, "queries": [], "style": [table], "preferences_next": [table],
             "preferences_only": False, "rest": "Give that in a table"}
    monkeypatch.setenv("LLM_OPTION", "free")
    read = planner(reply).plan_message("Give that in a table", "2. x")
    assert (read.style, read.preferences, read.off_topic) == ([table], None, False)
    assert read.question == reply["question"]  # searched, and answered as usual
    # Its other reply to the same message: named for the next answer only.
    read = planner({**reply, "style": []}).plan_message("Give that in a table", "2. x")
    assert (read.style, read.preferences, read.off_topic) == ([table], None, False)
    both = "Give that in a table, and the next one short"
    read = planner({**reply, "preferences_next": [SHORT]}).plan_message(both, "2. x")
    assert (read.style, read.preferences) == ([table], [NEXT_ONLY + SHORT])
    alone = {"style": [table], "preferences_next": [table], "saved": [SHORT]}
    assert plan("Explain chitin in a table", **alone).preferences is None
    # Meant for the next answer only, and another style than now: kept.
    assert plan("My next answer in a table", saved=[SHORT], preferences_next=[table], queries=[], preferences_only=True,
                rest="").preferences == [SHORT, NEXT_ONLY + table]
    assert plan("What is chitin? In a table, and the next one short", style=[table],
                preferences_next=[SHORT]).preferences == [NEXT_ONLY + SHORT]


def test_option_without_planned_searches_gets_the_shorter_prompt(monkeypatch):
    for option, words in (("free", True), ("openai", False)):
        monkeypatch.setenv("LLM_OPTION", option)
        generator, asked = planner({"stands_alone": True, "queries": ["x y z"]}), []
        invoke = generator._planner.invoke
        generator._planner.invoke = lambda m, invoke=invoke, asked=asked: asked.append(m.to_string()) or invoke(m)
        assert generator.plan_alone("What is chitin?").queries == ["x y z"]
        assert asked[0].endswith("QUESTION:\nWhat is chitin?")  # instructions here were taken for the user's words
        assert ("The JSON must also have" in asked[0]) is words and ("one for each distinct part" in asked[0]) is not words


TABLE = "Use a table."


def test_planner_tells_apart_a_style_for_one_answer():
    read = plan("Explain chitin in a table", saved=[SHORT], style=[TABLE, " ", 3, "Leave out the references."])
    assert (read.style, read.preferences) == ([TABLE], None)
    follow_up = planner({"stands_alone": False, "question": "Which lectins are there?", "queries": ["x y z"],
                         "refers_to": [1], "style": [TABLE]}).plan_message("Put your first answer in a table", "1. x")
    assert (follow_up.style, follow_up.refers_to) == ([TABLE], [1])
    assert plan(style="x").style == [] and plan().style == []
    assert plan(saved=[SHORT], preferences_next=[TABLE]).preferences == [SHORT, NEXT_ONLY + TABLE]
    assert plan(saved=[SHORT, NEXT_ONLY + TABLE], preferences_remove=[2]).preferences == [SHORT]


def test_style_for_one_answer_goes_before_the_preferences():
    both = preferences_block([SHORT], [TABLE])
    assert both.index(SHORT) < both.index("FOR THIS ANSWER ONLY") < both.index(TABLE)
    assert "the style for this answer wins" in both and "that does not suit the content" in both
    assert "conflict" not in preferences_block([SHORT]) and "conflict" not in preferences_block([], [TABLE])


@pytest.mark.parametrize("in_chat", [True, False])
def test_style_is_for_this_answer_and_changes_nothing_saved(in_chat):
    read = MessagePlan(False, "What is chitin?", True, ["part"], style=[TABLE])
    pipeline = pipeline_with({"What is chitin?": [doc("main chunk", 9)], "part": []}, read)
    pipeline.generator.plan_alone = lambda q, words=(), saved=(): read
    seen = recording(pipeline)
    extra = dict(routing_text="What is chitin?", history="User: x", question="What is chitin?", condense=True, conversation="1. x") if in_chat else {}
    response = pipeline.ask("What is chitin?", preferences=[SHORT], **extra)
    assert seen == [("What is chitin?", "", [SHORT], [TABLE])] and response.preferences is None


def test_earlier_answer_is_given_in_another_form():
    typed = "Put your first answer in a table"
    pipeline = pipeline_with({FULL: [doc("main chunk", 9)], "part": []}, None,
                             MessagePlan(True, FULL, False, ["part"], refers_to=[1], style=[TABLE]))
    seen = recording(pipeline)
    pipeline.ask(typed, routing_text=typed, history="User: x", question=typed, condense=True, conversation="1. x",
                 past_answers={1: ("first question", "the first answer")})
    assert "the first answer" in seen[0][1] and seen[0][2:] == ([], [TABLE])


def test_style_for_the_next_answer_is_used_once():
    saved, read = [SHORT, NEXT_ONLY + TABLE], MessagePlan(False, "q", True, ["part"], style=["Two sentences."])
    pipeline = pipeline_with({"q": [doc("main chunk", 9)], "part": []}, read)
    pipeline.generator.plan_alone = lambda q, words=(), saved=(): read
    seen = recording(pipeline)
    assert pipeline.ask("q", preferences=saved).preferences == [SHORT]
    assert seen == [("q", "", [SHORT], [TABLE, "Two sentences."])]
    pipeline.reranker.rerank = lambda q, docs, routed_chapters=None, known=None: [(d, -9.0) for d in docs]
    refused = pipeline.ask("q", preferences=saved)
    assert not refused.in_scope and refused.preferences is None  # still to come


def test_style_for_the_next_answer_is_not_used_for_this_one():
    typed, after = "What is chitin? And the next one in a table", [NEXT_ONLY + TABLE]
    read = MessagePlan(False, typed, True, ["part"], preferences=after, asked="What is chitin?")
    pipeline = pipeline_with({typed: [doc("noise", 1)], "What is chitin?": [doc("main chunk", 9)], "part": []}, read)
    seen = recording(pipeline)
    assert pipeline.ask(typed).preferences == after and seen == [("What is chitin?", "", [])]


def test_messages_about_preferences_are_not_counted_as_questions():
    from types import SimpleNamespace as Message

    from rag.pipeline import _preferences_reply
    from session.helpers import build_planner_conversation, without_preference_messages

    def said(role, content):
        return Message(role=role, content=content, question_for_model=content, names_topic=None)

    plans = [([SHORT], [], False), ([SHORT], [SHORT], False), ([], [SHORT], False), ([], [], False),
             ([], [], True), ([SHORT], [], True), ([SHORT], [SHORT, TABLE], False)]
    chat = []
    for now, before, references in plans:
        plan = MessagePlan(False, "", False, [], preferences=now, only_preferences=True, references_stay=references)
        chat += [said("user", "Keep it"), said("assistant", _preferences_reply(plan, before, StageTimer()).answer)]
    about = [said("user", "What is chitin?"), said("assistant", "A polymer.")]
    assert without_preference_messages(chat) == [] and without_preference_messages(chat + about + chat) == about
    conversation = build_planner_conversation(without_preference_messages(chat + about))
    assert "1. What is chitin?" in conversation and "has asked 1 question " in conversation


def test_preferences_are_kept_with_the_chat():
    from api.orchestrator import ChatOrchestrator
    from rag.schemas import RAGResponse

    class Store(FakeStore):
        saved = []

        def get_preferences(self, sid):
            return self.saved

        def set_preferences(self, sid, preferences):
            self.saved = preferences

    class Rag:
        config = RAGConfig.from_env(ROOT)
        given = []

        def ask(self, query, preferences=(), **_):
            self.given.append(list(preferences))
            if query.startswith("Keep"):
                return RAGResponse(answer="Got it.", preferences=[SHORT], only_preferences=True, names_topic=False)
            return RAGResponse(answer="a")

    store, rag = Store(), Rag()
    chat = ChatOrchestrator(store, rag)
    reply = chat.chat("s", "Keep answers short", "u")
    assert (reply.question_type, reply.answer) == (QuestionType.SESSION_PREFERENCES.value, "Got it.")  # no sources
    chat.chat("s", "What is chitin?", "u")
    assert store.saved == [SHORT] and rag.given == [[], [SHORT]]
