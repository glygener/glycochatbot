import json
from types import SimpleNamespace

from api.orchestrator import ChatOrchestrator
from rag.config import RAGConfig
from rag.generator import AnswerGenerator
from rag.schemas import RAGResponse
from session.helpers import (
    build_conversation_history, build_planner_conversation, enrich_query_with_history, format_history, past_answers,
)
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

    def set_names_topic(self, message_id, names_topic):
        self.messages[-2].names_topic = names_topic

    def set_searched_question(self, message_id, searched_question):
        self.messages[-2].searched_question = searched_question

    def get_preferences(self, sid):
        return []

    def set_corrected_question(self, message_id, corrected_question):
        self.messages[-2].corrected_question = corrected_question


class FakeRag:
    def __init__(self):
        self.config = RAGConfig.from_env(ROOT)
        self.calls = []

    def ask(self, user_query, routing_text=None, history="", question=None, condense=False,
            conversation="", past_answers=None):
        self.calls.append(dict(user_query=user_query, history=history, question=question, condense=condense,
                               conversation=conversation, past_answers=past_answers))
        return RAGResponse(answer=f"answer to {question or user_query}", in_scope=True,
                           names_topic=question != "Why not?" if condense else None)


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


def test_planner_reads_every_message_after_the_first():
    for follow_up in ("Why not?", "Which sugar is added first?", "What happens if the tagging fails?"):
        rag = FakeRag()
        orch = ChatOrchestrator(FakeStore(), rag=rag)
        orch.chat("s", "Do humans make Neu5Gc?", "u")
        orch.chat("s", follow_up, "u")
        first, second = rag.calls
        assert first["condense"] is False
        assert second["condense"] is True and second["question"] == follow_up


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


def chat_messages(*questions):
    return [m for q in questions for m in (msg("user", q), msg("assistant", f"answer to {q}"))]


def test_planner_gets_older_questions_that_name_a_topic_with_their_numbers():
    messages = chat_messages("What is heparan sulfate?", "Why not?", "My name is Alex", "What about type O?",
                             "What is chitin?", "What is dolichol?", "And in plants?")
    messages[2].names_topic = False
    messages[-2].names_topic = False
    older, latest = build_planner_conversation(messages, 3).split("LATEST QUESTIONS AND ANSWERS:")
    assert "NOT SHOWN here: 2-3." in older
    assert older.strip().splitlines()[3:] == [
        "1. What is heparan sulfate?", "Answer: answer to What is heparan sulfate?",
        "4. What about type O?", "Answer: answer to What about type O?"]
    assert "5. What is chitin?\nAnswer: answer to What is chitin?" in latest
    assert "7. And in plants?" in latest  # the latest ones are always complete
    assert build_planner_conversation([], 3) == ""
    assert "EARLIER" not in build_planner_conversation(messages[:4], 3)


def test_planner_gets_at_most_thirty_older_questions():
    messages = chat_messages(*(f"What is lectin {n}?" for n in range(1, 41)))
    older = build_planner_conversation(messages, 3).split("LATEST")[0].strip().splitlines()[3:]
    asked = [line for line in older if not line.startswith("Answer: ")]
    assert len(asked) == 30 and asked[0].startswith("8. ") and asked[-1].startswith("37. ")
    assert build_planner_conversation(messages, 3, 2).count("Answer: ") == 3 + 2
    # Only the latest ten of them with their answer.
    assert len(older) - len(asked) == 10 and older[-20].startswith("28. ") and older[-21].startswith("27. ")


def test_past_answers_are_those_the_model_does_not_have_in_full():
    messages = chat_messages(*(f"What is lectin {n}?" for n in range(1, 6)))
    messages[1].content = "one " * 400 + "end (Ch. 9)\n---\n**Sources**"
    messages[7].content = "four " * 200 + "end"
    found = past_answers(messages, 3)
    assert list(found) == [1, 2, 4]
    assert found[1][1].endswith("one end") and found[4][1].endswith("four end")
    assert build_conversation_history(messages, 3)[1][1].endswith("four ...")
    messages[1].content = "one " * 5000
    assert len(past_answers(messages, 3)[1][1]) < 4010


def test_question_without_a_topic_is_marked_and_left_out_later():
    rag, store = FakeRag(), FakeStore()
    orch = ChatOrchestrator(store, rag=rag)
    for text in ("Do humans make Neu5Gc?", "Why not?", "What is chitin?", "What is dolichol?", "What are mucins?",
                 "What is a lectin?"):
        orch.chat("s", text, "u")
    assert [m.names_topic for m in store.messages if m.role == "user"] == [None, False, True, True, True, True]
    conversation = rag.calls[-1]["conversation"]
    assert "1. Do humans make Neu5Gc?" in conversation and "Why not?" not in conversation


def test_model_gets_earlier_questions_as_they_were_searched():
    messages = chat_messages("What is kitin?", "Why not?", "What is dolichol?")
    messages[0].searched_question = "What is chitin?"
    messages[2].searched_question = "Why do humans not make chitin?"
    seen = [format_history(build_conversation_history(messages, 3)), build_planner_conversation(messages, 1),
            str(past_answers(messages, 1)), enrich_query_with_history("Why not?", messages[:2])]
    assert all("What is chitin?" in text and "kitin?" not in text.replace("answer to What is kitin?", "") for text in seen)
    assert "Why do humans not make chitin?" in seen[0] and "What is dolichol?" in seen[0]


def test_question_is_saved_as_typed_and_the_searched_one_next_to_it():
    for typed, searched in [("What is kitin?", "What is chitin?"), ("What is  chitin?", "What is chitin?"),
                            ("What is chitin?", None)]:
        store = FakeStore()
        rag = SimpleNamespace(config=RAGConfig.from_env(ROOT), ask=lambda *a, **k: RAGResponse(
            answer="x", in_scope=True, searched_question=searched, corrected_question="Corrected?"))
        shown = ChatOrchestrator(store, rag=rag).chat("s", typed, "u")
        assert store.messages[0].content == typed == shown.question
        assert store.messages[0].searched_question == (searched if "kitin" in typed else None)
        assert store.messages[0].corrected_question == "Corrected?"
        assert not {"searched_question", "corrected_question"} & set(shown.model_dump())


def test_plan_message_reads_the_reply_and_is_safe_on_errors():
    def plan(reply):
        gen = AnswerGenerator(RAGConfig.from_env(ROOT), llm=FakeLLM([]))
        gen._planner = FakeLLM([reply])
        return gen.plan_message("Why not?", "1. Do humans make Neu5Gc?")

    full = "Why don't humans make Neu5Gc?"
    got = plan(json.dumps({"stands_alone": False, "question": full, "names_topic": False, "queries": ["CMAH loss"]}))
    assert (got.follow_up, got.question, got.names_topic, got.queries) == (True, full, False, ["CMAH loss"])
    got = plan(json.dumps({"stands_alone": False, "question": full, "refers_to": [3, "1", "x", 3]}))
    assert got.refers_to == [1, 3] and plan(json.dumps(
        {"stands_alone": False, "question": full, "refers_to": "first"})).refers_to == []
    # A question of its own stays exactly as typed, whatever the reply says.
    got = plan(json.dumps({"stands_alone": True, "question": full, "names_topic": False, "refers_to": [1],
                           "queries": []}))
    assert (got.question, got.names_topic, got.refers_to) == ("Why not?", True, [])
    for bad in (TimeoutError("slow"), "not json", "{}", json.dumps({"stands_alone": False, "question": ""})):
        assert plan(bad) is None


def test_chat_planner_keeps_the_rules_of_the_planner():
    from rag.generator import CHAT_PLAN_PROMPT, PLAN_PROMPT

    plain = PLAN_PROMPT.invoke({"question": "q", "limit": 4}).messages[0].content
    chat = CHAT_PLAN_PROMPT.invoke({"question": "q", "limit": 4, "conversation": "c"}).messages[0].content
    rules = plain[: plain.index("Reply in JSON")]
    assert chat.startswith(rules) and '"stands_alone"' in chat and chat.count("Reply in JSON") == 1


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


def test_planner_is_told_how_many_questions_there_are_and_which_it_does_not_get():
    messages = chat_messages(*(f"What is glycan {n}?" for n in range(1, 36)))
    start = build_planner_conversation(messages, 3).splitlines()[0]
    assert start == "The user has asked 35 questions in this chat before the latest message. NOT SHOWN here: 1-2."
    messages[20].names_topic = False  # question 11
    assert build_planner_conversation(messages, 3).splitlines()[0].endswith("NOT SHOWN here: 1, 11.")
    assert "NOT SHOWN" not in build_planner_conversation(messages[:8], 3)
