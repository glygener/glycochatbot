import re

from session.memory import extract_display_name
from session.router import QuestionType
from session.store import MessageRecord, SessionRecord


_FOLLOW_UP_RE = re.compile(
    r"\b(?:that|this|these|those|it|its|they|them|more about|elaborate|tell me more)\b",
    re.I,
)


def enrich_query_with_history(question: str, messages: list[MessageRecord]) -> str:
    last_textbook_question = None
    for message in reversed(messages):
        if message.role != "user":
            continue
        if message.question_type in (None, QuestionType.TEXTBOOK_RAG.value):
            last_textbook_question = message.content
            break

    if not last_textbook_question:
        return question

    # Whole-word match only. The old substring test matched "it" inside words such as
    # "with", "site" or "units", so most questions were silently polluted with the
    # previous question, which pulled retrieval toward the wrong chapter.
    if _FOLLOW_UP_RE.search(question):
        return f"{question}\n\nContext from earlier in this session: {last_textbook_question}"
    return question


def build_name_statement_answer(name: str) -> str:
    return (
        f"Nice to meet you, {name}. I am GlyGen Tutor for Essentials of Glycobiology. "
        "Ask me any glycobiology question from the textbook."
    )


def build_name_question_answer(
    session: SessionRecord,
    messages: list[MessageRecord],
) -> tuple[str, bool]:
    name = session.user_display_name or extract_name_from_history(messages)
    if name:
        return f"Your name is {name}.", True
    return "You have not told me your name in this session yet.", False


def extract_name_from_history(messages: list[MessageRecord]) -> str | None:
    for message in messages:
        if message.role != "user":
            continue
        name = extract_display_name(message.content)
        if name:
            return name
    return None
