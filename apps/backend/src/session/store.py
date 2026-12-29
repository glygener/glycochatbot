import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from session.db import connect, fetchall, fetchone, init_db
from session.owner import ChatOwner
from session.tokens import message_tokens

MAX_PREVIEW = 1000  # characters of a chat's first question in the list of chats


def _utc_now():
    return datetime.now(timezone.utc)


def _format_ts(value) -> str:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


@dataclass
class SessionSummary:
    id: str
    created_at: str
    preview: str


@dataclass
class SessionRecord:
    id: str
    created_at: str
    title: str | None = None


@dataclass
class MessageRecord:
    id: str
    session_id: str
    role: str
    content: str
    citations_json: str | None
    created_at: str
    token_count: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    failed: bool = False
    names_topic: bool | None = None
    searched_question: str | None = None
    corrected_question: str | None = None

    @property
    def question_for_model(self) -> str:
        """An earlier question as the planner and the answering model get it: as it was searched
        (spelling corrected, follow-up completed) if that was saved, otherwise as typed."""
        return (self.searched_question or self.content).strip()


class SessionStore:
    def __init__(self) -> None:
        init_db()

    def create_session(self, owner: ChatOwner) -> SessionRecord:
        session_id = str(uuid.uuid4())
        created_at = _utc_now()
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO chat_sessions
                    (session_id, user_id, browser_id, access_mode, title, is_active, created_at)
                VALUES (
                    %s::uuid, %s::uuid,
                    (SELECT browser_id FROM browser_uuids WHERE browser_id = %s::uuid),
                    %s, %s, TRUE, %s
                )
                """,
                (session_id, owner.user_id, owner.browser_id, owner.access_mode, "New chat",
                 created_at),
            )
        return SessionRecord(id=session_id, created_at=_format_ts(created_at), title="New chat")

    def get_session(self, session_id: str, owner: ChatOwner) -> SessionRecord | None:
        condition, values = owner.where("chat_sessions")
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"""
                SELECT session_id, title, created_at
                FROM chat_sessions
                WHERE session_id = %s::uuid AND is_active = TRUE AND {condition}
                """,
                [session_id, *values],
            )
            row = fetchone(cursor)
        if row is None:
            return None
        return SessionRecord(
            id=str(row["session_id"]),
            created_at=_format_ts(row["created_at"]),
            title=row["title"],
        )

    def delete_session(self, session_id: str, owner: ChatOwner) -> bool:
        condition, values = owner.where("chat_sessions")
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"""
                UPDATE chat_sessions
                SET is_active = FALSE, ended_at = NOW()
                WHERE session_id = %s::uuid AND is_active = TRUE AND {condition}
                """,
                [session_id, *values],
            )
            return cursor.rowcount > 0

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        citations: list | None = None,
        output_tokens: int | None = None,
        total_tokens: int | None = None,
        step_seconds: dict[str, float] | None = None,
        failed: bool = False,
    ) -> MessageRecord:
        """``output_tokens`` and ``total_tokens`` are the provider's, for answers only.
        ``step_seconds`` is how long each step of an answer from the book took.
        ``failed`` marks a message that says there is no answer."""
        message_id = str(uuid.uuid4())
        created_at = _utc_now()
        citations_json = json.dumps(citations) if citations else None
        token_count = message_tokens(content, citations_json)
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO messages
                    (message_id, session_id, role, content, token_count, output_tokens,
                     total_tokens, step_seconds, failed, citations_json, created_at)
                VALUES (%s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)
                """,
                (
                    message_id,
                    session_id,
                    role,
                    content,
                    token_count,
                    output_tokens,
                    total_tokens,
                    json.dumps(step_seconds) if step_seconds else None,
                    failed,
                    citations_json,
                    created_at,
                ),
            )
            if role == "user":
                preview = content[:60] + ("..." if len(content) > 60 else "")
                cursor.execute(
                    """
                    UPDATE chat_sessions
                    SET title = %s
                    WHERE session_id = %s::uuid AND (title IS NULL OR title = 'New chat')
                    """,
                    (preview, session_id),
                )
        return MessageRecord(
            id=message_id,
            session_id=session_id,
            role=role,
            content=content,
            citations_json=citations_json,
            created_at=_format_ts(created_at),
            token_count=token_count,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            failed=failed,
        )

    def set_input_tokens(self, message_id: str, input_tokens: int) -> None:
        """Record what the model read to answer this question (known only afterwards)."""
        with connect() as conn:
            conn.cursor().execute(
                "UPDATE messages SET input_tokens = %s WHERE message_id = %s::uuid",
                (input_tokens, message_id),
            )

    def set_names_topic(self, message_id: str, names_topic: bool) -> None:
        """Whether this question names a topic itself; "Why not?" does not."""
        with connect() as conn:
            conn.cursor().execute(
                "UPDATE messages SET names_topic = %s WHERE message_id = %s::uuid",
                (names_topic, message_id),
            )

    def set_searched_question(self, message_id: str, searched_question: str) -> None:
        """The question as it was searched; ``content`` keeps what the user typed."""
        with connect() as conn:
            conn.cursor().execute(
                "UPDATE messages SET searched_question = %s WHERE message_id = %s::uuid",
                (searched_question, message_id),
            )

    def set_corrected_question(self, message_id: str, corrected_question: str) -> None:
        """What the page shows next to the question: only its spelling and hyphens corrected."""
        with connect() as conn:
            conn.cursor().execute(
                "UPDATE messages SET corrected_question = %s WHERE message_id = %s::uuid",
                (corrected_question, message_id),
            )

    def get_preferences(self, session_id: str) -> list[str]:
        """What the user asked of all answers in this chat ("Keep answers short")."""
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT preferences FROM chat_sessions WHERE session_id = %s::uuid", (session_id,)
            )
            row = fetchone(cursor)
        found = row["preferences"] if row else None
        return json.loads(found) if isinstance(found, str) else found or []

    def set_preferences(self, session_id: str, preferences: list[str]) -> None:
        with connect() as conn:
            conn.cursor().execute(
                "UPDATE chat_sessions SET preferences = %s::jsonb WHERE session_id = %s::uuid",
                (json.dumps(preferences, ensure_ascii=False), session_id),
            )

    def get_messages(self, session_id: str) -> list[MessageRecord]:
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT message_id, session_id, role, content, token_count, input_tokens,
                       output_tokens, total_tokens, failed, names_topic, searched_question,
                       corrected_question, citations_json, created_at
                FROM messages
                WHERE session_id = %s::uuid
                ORDER BY created_at ASC
                """,
                (session_id,),
            )
            rows = fetchall(cursor)
        return [
            MessageRecord(
                id=str(row["message_id"]),
                session_id=str(row["session_id"]),
                role=row["role"],
                content=row["content"],
                citations_json=row["citations_json"],
                created_at=_format_ts(row["created_at"]),
                token_count=row["token_count"],
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
                total_tokens=row["total_tokens"],
                failed=row["failed"],
                names_topic=row["names_topic"],
                searched_question=row["searched_question"],
                corrected_question=row["corrected_question"],
            )
            for row in rows
        ]

    def get_user_questions(self, session_id: str) -> list[str]:
        return [
            message.content
            for message in self.get_messages(session_id)
            if message.role == "user"
        ]

    def list_sessions(self, owner: ChatOwner, limit: int = 100) -> list[SessionSummary]:
        """The owner's chats, the one they last wrote in first (a new, empty chat counts from
        when it was created). Opening a chat does not move it."""
        condition, values = owner.where("s")
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"""
                SELECT s.session_id, s.created_at, s.title,
                       (
                           SELECT m.content
                           FROM messages m
                           WHERE m.session_id = s.session_id AND m.role = 'user'
                           ORDER BY m.created_at ASC
                           LIMIT 1
                       ) AS first_user_message
                FROM chat_sessions s
                WHERE {condition} AND s.is_active = TRUE
                ORDER BY COALESCE(
                    (
                        SELECT MAX(m.created_at)
                        FROM messages m
                        WHERE m.session_id = s.session_id AND m.role = 'user'
                    ),
                    s.created_at
                ) DESC
                LIMIT %s
                """,
                [*values, limit],
            )
            rows = fetchall(cursor)

        summaries: list[SessionSummary] = []
        for row in rows:
            preview = row["title"] or "New chat"
            if row["first_user_message"]:
                text = row["first_user_message"]
                # The whole question: the interface cuts it to the width of the list
                preview = text[:MAX_PREVIEW] + ("..." if len(text) > MAX_PREVIEW else "")
            summaries.append(
                SessionSummary(
                    id=str(row["session_id"]),
                    created_at=_format_ts(row["created_at"]),
                    preview=preview,
                )
            )
        return summaries
