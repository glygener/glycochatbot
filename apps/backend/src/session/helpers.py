import re

from session.memory import extract_display_name
from session.router import QuestionType, classify_question
from session.store import MessageRecord


_FOLLOW_UP_RE = re.compile(
    r"\b(?:that|this|these|those|it|its|they|them|their|theirs|one|ones|former|latter"
    r"|above|previous|earlier|last answer|you mentioned|you said|mentioned"
    r"|summari[sz]e|elaborate|tell me more|more detail|more about|for example|an example)\b",
    re.I,
)


def is_follow_up_question(question: str) -> bool:
    """True when the question probably depends on earlier turns ("it", "the one you mentioned")."""
    return bool(_FOLLOW_UP_RE.search(question))


def enrich_query_with_history(question: str, messages: list[MessageRecord]) -> str:
    last_textbook_question = None
    for message in reversed(messages):
        if message.role != "user":
            continue
        if classify_question(message.content) == QuestionType.TEXTBOOK_RAG:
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


def build_name_question_answer(messages: list[MessageRecord]) -> tuple[str, bool]:
    name = extract_name_from_history(messages)
    if name:
        return f"Your name is {name}.", True
    return "You have not told me your name in this session yet.", False


def extract_name_from_history(messages: list[MessageRecord]) -> str | None:
    """The name the user gave in this chat; the latest one if they changed it."""
    for message in reversed(messages):
        if message.role != "user":
            continue
        name = extract_display_name(message.content)
        if name:
            return name
    return None


HISTORY_ANSWER_CHARS = 700


def build_conversation_history(
    messages: list[MessageRecord],
    max_turns: int = 3,
) -> list[tuple[str, str]]:
    """Last ``max_turns`` (question, answer) pairs, oldest first, for the LLM prompt.

    The source footer ("---" + Sources) is removed from stored answers and long answers
    are trimmed, so the history stays short and the model is not tempted to cite it.
    """
    if max_turns <= 0:
        return []
    pairs: list[tuple[str, str]] = []
    pending_question: str | None = None
    for message in messages:
        if message.role == "user":
            pending_question = message.content.strip()
        elif message.role == "assistant" and pending_question:
            answer = message.content.split("\n---\n", 1)[0].strip()
            # Chapter references like "(Ch. 9)" are added by the server; keep them out of the
            # prompt so the model cites the new passages instead of copying old references.
            answer = re.sub(r"\s*\((?:Ch\. [\d, ]+|Glossary)(?:; [^)]*)?\)", "", answer)
            if len(answer) > HISTORY_ANSWER_CHARS:
                answer = answer[:HISTORY_ANSWER_CHARS].rsplit(" ", 1)[0] + " ..."
            pairs.append((pending_question, answer))
            pending_question = None
    return pairs[-max_turns:]


def format_history(pairs: list[tuple[str, str]]) -> str:
    if not pairs:
        return "(no earlier messages)"
    return "\n\n".join(f"User: {q}\nAssistant: {a}" for q, a in pairs)
