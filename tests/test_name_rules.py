from session.memory import extract_display_name, is_name_statement
from session.router import QuestionType, classify_question


def test_names_may_contain_digits():
    for message in ("My name is Tester5", "call me Sam2", "I'm R2D2"):
        assert is_name_statement(message), message
        assert classify_question(message) == QuestionType.SESSION_NAME
    assert extract_display_name("My name is Tester5") == "Tester5"


def test_numbers_and_questions_are_not_names():
    assert not is_name_statement("I am 25")
    assert not is_name_statement("My name is 42")
    assert classify_question("What is a glycan?") == QuestionType.TEXTBOOK_RAG
