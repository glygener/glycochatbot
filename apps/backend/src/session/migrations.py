"""Database schema, as numbered updates applied in order by ``python -m session.migrate``.

``schema_migrations`` records which updates a database has. To change the schema, add a new
function at the end of ``MIGRATIONS``; never edit one that has been released, because servers
that already ran it will not run it again. Each update runs in its own transaction: if it
fails, the database stays exactly as it was before that update.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from session.tokens import count_tokens, message_tokens

logger = logging.getLogger("session.migrations")

LOCK_ID = 724100  # only one process updates the schema at a time


class SchemaError(RuntimeError):
    """The database does not have the schema this version of the app needs."""


def _run(cursor, *statements: str) -> None:
    for statement in statements:
        cursor.execute(statement)


def _001_base_tables(cursor) -> None:
    """The schema before numbered updates. Safe on new and on existing databases."""
    _run(
        cursor,
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id UUID PRIMARY KEY,
            username VARCHAR(64) NOT NULL UNIQUE,
            first_name VARCHAR(120) NOT NULL,
            last_name VARCHAR(120) NOT NULL,
            email VARCHAR(255) UNIQUE,
            is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS is_enabled BOOLEAN NOT NULL DEFAULT TRUE",
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS account_type VARCHAR(16) NOT NULL DEFAULT 'user'
        """,
        """
        CREATE TABLE IF NOT EXISTS browser_uuids (
            browser_id UUID PRIMARY KEY,
            user_id UUID REFERENCES users(user_id) ON DELETE SET NULL,
            browser_info VARCHAR(500),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            is_active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS chat_sessions (
            session_id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            title VARCHAR(500),
            user_display_name VARCHAR(255),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            ended_at TIMESTAMPTZ
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS messages (
            message_id UUID PRIMARY KEY,
            session_id UUID NOT NULL REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
            role VARCHAR(32) NOT NULL,
            content TEXT NOT NULL,
            question_type VARCHAR(64),
            citations_json TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_sessions_user ON chat_sessions(user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at)",
    )


def _002_browsers_own_chats(cursor) -> None:
    """Chats written without sign-in belong to the browser, not to a stand-in user.

    ``browser_users`` lists who signed in from which browser. The stand-in users
    (``account_type = 'browser'``, username ``browser_<id>``) are removed after their chats
    have moved to the browser.
    """
    _run(
        cursor,
        """
        CREATE TABLE browser_users (
            browser_id UUID NOT NULL REFERENCES browser_uuids(browser_id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            first_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (browser_id, user_id)
        )
        """,
        "CREATE INDEX idx_browser_users_user ON browser_users(user_id)",
        """
        INSERT INTO browser_users (browser_id, user_id, first_seen_at, last_seen_at)
        SELECT b.browser_id, b.user_id, b.created_at, b.last_seen_at
        FROM browser_uuids b JOIN users u ON u.user_id = b.user_id
        WHERE u.account_type = 'user'
        """,
        """
        CREATE TEMP TABLE stand_ins ON COMMIT DROP AS
        SELECT user_id, substring(username FROM 9)::uuid AS browser_id, is_enabled, created_at
        FROM users
        WHERE account_type = 'browser' AND username ~ '^browser_[0-9a-f]{32}$'
        """,
        """
        INSERT INTO browser_uuids (browser_id, created_at, last_seen_at)
        SELECT browser_id, created_at, created_at FROM stand_ins
        ON CONFLICT (browser_id) DO NOTHING
        """,
        # A disabled stand-in user meant "this browser is blocked".
        """
        UPDATE browser_uuids b SET is_active = FALSE
        FROM stand_ins s WHERE s.browser_id = b.browser_id AND NOT s.is_enabled
        """,
        """
        ALTER TABLE chat_sessions
            ADD COLUMN browser_id UUID REFERENCES browser_uuids(browser_id) ON DELETE SET NULL,
            ADD COLUMN access_mode VARCHAR(16),
            ALTER COLUMN user_id DROP NOT NULL
        """,
        # The mode was not recorded before; browser_history keeps these chats visible.
        """
        UPDATE chat_sessions c
        SET browser_id = s.browser_id, access_mode = 'browser_history', user_id = NULL
        FROM stand_ins s WHERE s.user_id = c.user_id
        """,
        "UPDATE chat_sessions SET access_mode = 'login' WHERE access_mode IS NULL",
        "DELETE FROM users u USING stand_ins s WHERE s.user_id = u.user_id",
    )
    cursor.execute("SELECT COUNT(*) FROM users WHERE account_type <> 'user'")
    left = cursor.fetchone()[0]
    if left:
        raise SchemaError(f"{left} browser accounts have an unexpected username; nothing changed.")
    _run(
        cursor,
        """
        ALTER TABLE chat_sessions
            ALTER COLUMN access_mode SET NOT NULL,
            ADD CONSTRAINT chat_sessions_owner CHECK (
                (access_mode = 'login' AND user_id IS NOT NULL)
                OR (access_mode IN ('browser_history', 'single_chat')
                    AND browser_id IS NOT NULL AND user_id IS NULL)
            )
        """,
        "CREATE INDEX idx_sessions_browser ON chat_sessions(browser_id, created_at DESC)",
        "ALTER TABLE browser_uuids DROP COLUMN user_id",
        "ALTER TABLE users DROP COLUMN account_type",
    )


def _003_message_token_counts(cursor) -> None:
    """Add ``messages.token_count``; drop columns that can be worked out from the messages."""
    cursor.execute("ALTER TABLE messages ADD COLUMN token_count INTEGER")
    last = "00000000-0000-0000-0000-000000000000"
    while True:
        cursor.execute(
            """
            SELECT message_id, content FROM messages
            WHERE message_id > %s::uuid ORDER BY message_id LIMIT 500
            """,
            (last,),
        )
        rows = cursor.fetchall()
        if not rows:
            break
        cursor.executemany(
            "UPDATE messages SET token_count = %s WHERE message_id = %s::uuid",
            [(count_tokens(content), str(message_id)) for message_id, content in rows],
        )
        last = str(rows[-1][0])
    _run(
        cursor,
        "ALTER TABLE messages ALTER COLUMN token_count SET NOT NULL, DROP COLUMN question_type",
        "ALTER TABLE chat_sessions DROP COLUMN user_display_name",
    )


def _004_model_usage(cursor) -> None:
    """Tokens reported by the provider; ``token_count`` also counts the saved citations.

    The new columns stay empty for older messages: their usage was not recorded.
    """
    cursor.execute(
        """
        ALTER TABLE messages
            ADD COLUMN input_tokens INTEGER,
            ADD COLUMN output_tokens INTEGER,
            ADD COLUMN total_tokens INTEGER
        """
    )
    last = "00000000-0000-0000-0000-000000000000"
    while True:
        cursor.execute(
            """
            SELECT message_id, content, citations_json FROM messages
            WHERE citations_json IS NOT NULL AND message_id > %s::uuid
            ORDER BY message_id LIMIT 500
            """,
            (last,),
        )
        rows = cursor.fetchall()
        if not rows:
            break
        cursor.executemany(
            "UPDATE messages SET token_count = %s WHERE message_id = %s::uuid",
            [(message_tokens(text, citations), str(mid)) for mid, text, citations in rows],
        )
        last = str(rows[-1][0])


def _005_step_seconds(cursor) -> None:
    """How long each step of an answer took. Empty for older messages."""
    cursor.execute("ALTER TABLE messages ADD COLUMN step_seconds JSONB")


def _006_failed_answers(cursor) -> None:
    """Marks a message that says there is no answer. Such messages were not saved before."""
    cursor.execute("ALTER TABLE messages ADD COLUMN failed BOOLEAN NOT NULL DEFAULT FALSE")



def _007_names_topic(cursor) -> None:
    """Whether a question names a topic itself. Empty for older messages, first messages and
    answers."""
    cursor.execute("ALTER TABLE messages ADD COLUMN names_topic BOOLEAN")


def _008_searched_question(cursor) -> None:
    """The question as it was searched, if it differs from what the user typed."""
    cursor.execute("ALTER TABLE messages ADD COLUMN searched_question TEXT")


def _009_corrected_question(cursor) -> None:
    """The question with only its spelling and hyphens corrected, which is shown to the user."""
    cursor.execute("ALTER TABLE messages ADD COLUMN corrected_question TEXT")


def _010_chat_preferences(cursor) -> None:
    """What the user asked of all answers in a chat, as a list of short instructions.
    Those for the next answer only start with "Next answer only: "."""
    cursor.execute("ALTER TABLE chat_sessions ADD COLUMN preferences JSONB NOT NULL DEFAULT '[]'")


MIGRATIONS: list[tuple[int, str, Callable]] = [
    (1, "base tables", _001_base_tables),
    (2, "browsers own their chats; browser_users table", _002_browsers_own_chats),
    (3, "message token counts; drop unused columns", _003_message_token_counts),
    (4, "input, output and total tokens of the model", _004_model_usage),
    (5, "seconds per step of an answer", _005_step_seconds),
    (6, "failed answers", _006_failed_answers),
    (7, "questions that name no topic", _007_names_topic),
    (8, "questions as they were searched", _008_searched_question),
    (9, "corrected questions", _009_corrected_question),
    (10, "preferences for the answers of a chat", _010_chat_preferences),
]
LATEST = MIGRATIONS[-1][0]


def current_version(conn) -> int:
    """The last update this database has; 0 for a new one or one from before the updates."""
    cursor = conn.cursor()
    cursor.execute("SELECT to_regclass('schema_migrations') IS NOT NULL")
    if not cursor.fetchone()[0]:
        return 0
    cursor.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations")
    return int(cursor.fetchone()[0])


def apply_migrations(connect) -> list[int]:
    """Run every missing update and return their numbers. ``connect`` opens a transaction."""
    done = []
    for version, name, step in MIGRATIONS:
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_ID,))
            # Give up instead of hanging if a running app holds a table.
            cursor.execute("SET LOCAL lock_timeout = '30s'")
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name VARCHAR(200) NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cursor.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (version,))
            if cursor.fetchone():
                continue
            logger.info("Applying schema update %03d: %s", version, name)
            step(cursor)
            cursor.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (%s, %s)", (version, name)
            )
        done.append(version)
    return done


def check_version(version: int) -> None:
    if version < LATEST:
        raise SchemaError(
            f"The database schema is at version {version}, but this version of the app needs "
            f"{LATEST}. Run scripts/update_server.sh, or python -m session.migrate."
        )
    if version > LATEST:
        raise SchemaError(
            f"The database schema is at version {version}, newer than this version of the app "
            f"({LATEST}). Deploy the newer app, or restore the backup made before the update."
        )
