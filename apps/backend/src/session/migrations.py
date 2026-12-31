"""Database schema, as numbered updates applied in order by ``python -m session.migrate``.

``schema_migrations`` records which updates a database has. To change the schema, add a new
function at the end of ``MIGRATIONS``; never edit one that has been released, because servers
that already ran it will not run it again. Each update runs in its own transaction: if it
fails, the database stays exactly as it was before that update.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

logger = logging.getLogger("session.migrations")

LOCK_ID = 724100  # only one process updates the schema at a time


class SchemaError(RuntimeError):
    """The database does not have the schema this version of the app needs."""


def _run(cursor, *statements: str) -> None:
    for statement in statements:
        cursor.execute(statement)


def _010_base_tables(cursor) -> None:
    """All tables of a new database. Updates 1 to 10 of earlier versions are combined here."""
    cursor.execute("SELECT to_regclass('users') IS NOT NULL")
    if cursor.fetchone()[0]:
        raise SchemaError(
            "The database is from an earlier version, before schema update 10; nothing was changed. "
            "Update it with version 8e267b4 of the app first."
        )
    _run(
        cursor,
        """
        CREATE TABLE users (
            user_id UUID PRIMARY KEY,
            username VARCHAR(64) NOT NULL UNIQUE,
            first_name VARCHAR(120) NOT NULL,
            last_name VARCHAR(120) NOT NULL,
            email VARCHAR(255) UNIQUE,
            is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        # is_active = FALSE: this browser is blocked.
        """
        CREATE TABLE browser_uuids (
            browser_id UUID PRIMARY KEY,
            browser_info VARCHAR(500),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            is_active BOOLEAN NOT NULL DEFAULT TRUE
        )
        """,
        # Who signed in from which browser.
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
        # Chats written without sign-in belong to the browser. preferences: what the user asked of all
        # answers in a chat; those for the next answer only start with "Next answer only: ".
        """
        CREATE TABLE chat_sessions (
            session_id UUID PRIMARY KEY,
            user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
            title VARCHAR(500),
            is_active BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            ended_at TIMESTAMPTZ,
            browser_id UUID REFERENCES browser_uuids(browser_id) ON DELETE SET NULL,
            access_mode VARCHAR(16) NOT NULL,
            preferences JSONB NOT NULL DEFAULT '[]',
            CONSTRAINT chat_sessions_owner CHECK (
                (access_mode = 'login' AND user_id IS NOT NULL)
                OR (access_mode IN ('browser_history', 'single_chat')
                    AND browser_id IS NOT NULL AND user_id IS NULL)
            )
        )
        """,
        "CREATE INDEX idx_sessions_user ON chat_sessions(user_id, created_at DESC)",
        "CREATE INDEX idx_sessions_browser ON chat_sessions(browser_id, created_at DESC)",
        # token_count also counts the saved citations; input, output and total tokens are the ones
        # reported by the provider. failed: the message says that there is no answer. names_topic:
        # whether a question names a topic itself. searched_question: the question as it was searched,
        # if it differs from what the user typed; corrected_question: with only its spelling and
        # hyphens corrected, which is shown to the user.
        """
        CREATE TABLE messages (
            message_id UUID PRIMARY KEY,
            session_id UUID NOT NULL REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
            role VARCHAR(32) NOT NULL,
            content TEXT NOT NULL,
            citations_json TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            token_count INTEGER NOT NULL,
            input_tokens INTEGER,
            output_tokens INTEGER,
            total_tokens INTEGER,
            step_seconds JSONB,
            failed BOOLEAN NOT NULL DEFAULT FALSE,
            names_topic BOOLEAN,
            searched_question TEXT,
            corrected_question TEXT
        )
        """,
        "CREATE INDEX idx_messages_session ON messages(session_id, created_at)",
    )


# The first one keeps number 10, so databases that have it skip it. The next one is 11.
MIGRATIONS: list[tuple[int, str, Callable]] = [
    (10, "base tables", _010_base_tables),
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
    with connect() as conn:  # entries of the updates that are combined in the first one
        conn.cursor().execute("DELETE FROM schema_migrations WHERE version < %s", (MIGRATIONS[0][0],))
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
