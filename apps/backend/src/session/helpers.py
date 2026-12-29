import re

from rag.pipeline import PREFERENCE_REPLIES
from rag.source_meta import REFERENCE
from session.memory import extract_display_name, is_likely_glyco_topic
from session.router import QuestionType, classify_question
from session.store import MessageRecord


_FOLLOW_UP_RE = re.compile(
    r"\b(?:that|this|these|those|it|its|they|them|their|theirs|one|ones|former|latter"
    r"|above|previous|earlier|last answer|you mentioned|you said|mentioned"
    r"|summari[sz]e|elaborate|tell me more|more detail|more about|for example|an example)\b",
    re.I,
)


def without_preference_messages(messages: list[MessageRecord]) -> list[MessageRecord]:
    """Without the messages that only set or ask for preferences, and their replies: "your first
    answer" and "explain it" mean an answer about the subject."""
    kept: list[MessageRecord] = []
    for message in messages:
        if message.role == "assistant" and message.content.startswith(PREFERENCE_REPLIES):
            if kept and kept[-1].role == "user":
                kept.pop()
        else:
            kept.append(message)
    return kept


def enrich_query_with_history(question: str, messages: list[MessageRecord]) -> str:
    last_textbook_question = None
    for message in reversed(messages):
        if message.role != "user":
            continue
        if classify_question(message.content) == QuestionType.TEXTBOOK_RAG:
            last_textbook_question = message.question_for_model
            break

    if not last_textbook_question:
        return question

    # Whole-word match only. The old substring test matched "it" inside words such as
    # "with", "site" or "units", so most questions were silently polluted with the
    # previous question, which pulled retrieval toward the wrong chapter.
    # Used for the search only if the planner could not read the conversation.
    if _FOLLOW_UP_RE.search(question) or not is_likely_glyco_topic(question):
        return f"{question}\n\nContext from earlier in this session: {last_textbook_question}"
    return question


def build_name_statement_answer(name: str) -> str:
    return (
        f"Nice to meet you, {name}. I am GlyGen Tutor. "
        "Ask me any glycobiology question."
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
    return [
        (message.question_for_model, _shorten(answer, HISTORY_ANSWER_CHARS))
        for _, message, answer in _answered_questions(messages)
    ][-max_turns:]


def _answered_questions(messages: list[MessageRecord]) -> list[tuple[int, MessageRecord, str]]:
    """The number in the chat, the message and the answer of every question that has one."""
    found: list[tuple[int, MessageRecord, str]] = []
    number, asked = 0, None
    for message in messages:
        if message.role == "user":
            number += 1
            asked = message
        elif message.role == "assistant" and asked:
            answer = message.content.split("\n---\n", 1)[0].strip()
            # Chapter references like "(Ch. 9)" are added by the server; keep them out of the
            # prompt so the model cites the new passages instead of copying old references.
            found.append((number, asked, re.sub(r"\s*" + REFERENCE, "", answer)))
            asked = None
    return found


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


MAX_EARLIER_QUESTIONS = 30
EARLIER_QUESTION_CHARS = 300
PAST_ANSWER_CHARS = 4000


def build_planner_conversation(
    messages: list[MessageRecord], max_turns: int = 3, earlier_answers: int = 10
) -> str:
    """The chat for the planner: the last ``max_turns`` questions with their answers, and before
    them the older questions, so that a follow-up can go back to any of them. The latest
    ``earlier_answers`` of the older ones come with the start of their answer.

    Older messages that name no topic ("Why not?") are left out. Every question keeps its number
    in the chat, for "my second question", and the planner is told how many there are and which
    ones it does not get, so that it can ask the user about those."""
    answered = _answered_questions(messages)
    if max_turns <= 0 or not answered:
        return ""
    older = [
        (number, message, answer)
        for number, message, answer in answered[:-max_turns]
        if message.names_topic is not False
        and classify_question(message.content) == QuestionType.TEXTBOOK_RAG
    ][-MAX_EARLIER_QUESTIONS:]
    lines = []
    for place, (number, message, answer) in enumerate(older):
        line = f"{number}. {' '.join(message.question_for_model.split())[:EARLIER_QUESTION_CHARS]}"
        if place >= len(older) - earlier_answers:
            line += f"\nAnswer: {_shorten(' '.join(answer.split()), HISTORY_ANSWER_CHARS)}"
        lines.append(line)
    latest = [
        f"{number}. {message.question_for_model}\nAnswer: {_shorten(answer, HISTORY_ANSWER_CHARS)}"
        for number, message, answer in answered[-max_turns:]
    ]
    parts = ["LATEST QUESTIONS AND ANSWERS:\n" + "\n\n".join(latest)]
    if lines:
        parts.insert(0, "EARLIER QUESTIONS (some short follow-ups are left out):\n" + "\n".join(lines))
    total = sum(message.role == "user" for message in messages)
    shown = {number for number, _, _ in older + answered[-max_turns:]}
    count = f"The user has asked {total} question{'s' if total != 1 else ''} in this chat before the latest message."
    if missing := _ranges([n for n in range(1, total + 1) if n not in shown]):
        count += f" NOT SHOWN here: {missing}."
    return "\n\n".join([count, *parts])


def _ranges(numbers: list[int]) -> str:
    """[1, 2, 3, 7] as "1-3, 7"."""
    groups: list[list[int]] = []
    for number in numbers:
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    return ", ".join(f"{g[0]}-{g[-1]}" if len(g) > 1 else str(g[0]) for g in groups)


def past_answers(messages: list[MessageRecord], max_turns: int = 3) -> dict[int, tuple[str, str]]:
    """Questions with their full answers, by number, that ``build_conversation_history`` lacks or
    cuts short; the answering model gets one only if the planner says it is needed."""
    answered = _answered_questions(messages)
    recent = {number for number, _, _ in answered[-max_turns:]} if max_turns > 0 else set()
    return {
        number: (message.question_for_model, _shorten(answer, PAST_ANSWER_CHARS))
        for number, message, answer in answered
        if number not in recent or len(answer) > HISTORY_ANSWER_CHARS
    }


def format_history(pairs: list[tuple[str, str]]) -> str:
    if not pairs:
        return "(no earlier messages)"
    return "\n\n".join(f"User: {q}\nAssistant: {a}" for q, a in pairs)
