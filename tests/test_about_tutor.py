import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from api.orchestrator import ChatOrchestrator
from session.about import ABOUT_ANSWER, is_about_question
from session.router import QuestionType, classify_question

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("question", [
    "Who are you?", "who are you", "What are you?", "Hi, who are you?", "Hello! What can you do?",
    "Can you tell me who you are?", "Tell me about yourself", "Introduce yourself.",
    "Can you introduce yourself?", "What's your name?", "What’s your purpose?", "What do you do?",
    "How can you help me?", "What can you help me with?", "What kind of questions can I ask?",
    "What can I ask you?", "Are you an AI?", "Are you a chatbot?", "Are you human?",
    "What is GlyGen Tutor?", "What does this chatbot do?",
])
def test_questions_about_the_tutor(question):
    assert classify_question(question) == QuestionType.ABOUT_TUTOR


@pytest.mark.parametrize("question", [
    "What can you tell me about lectins?", "Who are you and what is a lectin?",
    "What are you referring to?", "What is GlyGen?", "What do galectins do?",
    "What are N-glycans?", "Tell me about yeast mannans", "Tell me more", "What can glycans do?",
    "What is my name?", "What did I ask?", "My name is Alex", "",
])
def test_other_questions_are_not_taken_over(question):
    assert not is_about_question(question)


def test_no_evaluation_question_is_taken_over():
    questions = [q["question"] for q in
                 json.loads((ROOT / "evaluation/study_questions.json").read_text(encoding="utf-8"))]
    with open(ROOT / "eval_questions.csv", newline="", encoding="utf-8") as handle:
        questions += [value for row in csv.DictReader(handle) for value in row.values() if value]
    assert len(questions) > 300
    assert [q for q in questions if is_about_question(q)] == []


def test_chat_answers_without_search_or_model():
    saved = []
    store = SimpleNamespace(
        get_session=lambda *a, **k: SimpleNamespace(),
        get_messages=lambda *a, **k: [],
        add_message=lambda *a, **k: saved.append(k) or SimpleNamespace(id="m"),
        get_preferences=lambda sid: [],
        set_input_tokens=lambda message_id, tokens: None,
    )
    rag = SimpleNamespace(config=None, ask=lambda *a, **k: pytest.fail("must not search"))
    response = ChatOrchestrator(store, rag).chat("s1", "Who are you?", "u1")
    assert response.answer.strip() == ABOUT_ANSWER
    assert response.in_scope and response.sources == []
    assert "Essentials of Glycobiology" in response.answer
    assert "paper" not in response.answer and "library" not in response.answer
    assert response.question_type == "about_tutor"
    assert [m["role"] for m in saved] == ["user", "assistant"]
