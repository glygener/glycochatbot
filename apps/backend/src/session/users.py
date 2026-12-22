import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from session.db import connect, fetchone, init_db

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,32}$")


@dataclass
class UserRecord:
    user_id: str
    username: str
    first_name: str
    last_name: str
    email: str | None
    created_at: str
    is_enabled: bool = True


def _format_ts(value) -> str:
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _row_to_user(row: dict) -> UserRecord:
    return UserRecord(
        user_id=str(row["user_id"]),
        username=row["username"],
        first_name=row["first_name"],
        last_name=row["last_name"],
        email=row["email"],
        created_at=_format_ts(row["created_at"]),
        is_enabled=bool(row.get("is_enabled", True)),
    )


class UserStore:
    def __init__(self) -> None:
        init_db()

    def register(
        self,
        username: str,
        first_name: str,
        last_name: str,
        email: str | None = None,
    ) -> UserRecord:
        username = username.strip()
        first_name = first_name.strip()
        last_name = last_name.strip()
        email = (email or "").strip() or None

        if not USERNAME_RE.match(username):
            raise ValueError(
                "Username must be 3–32 characters and use only letters, numbers, or underscore."
            )
        if not first_name or not last_name:
            raise ValueError("First name and last name are required.")

        if self.get_by_username(username) is not None:
            raise ValueError("Username is already taken.")
        if email is not None:
            with connect() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT 1 FROM users WHERE email = %s", (email,))
                if fetchone(cursor) is not None:
                    raise ValueError("Email is already registered.")

        user_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc)
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO users
                    (user_id, username, first_name, last_name, email, is_enabled, created_at)
                VALUES (%s::uuid, %s, %s, %s, %s, TRUE, %s)
                """,
                (user_id, username.lower(), first_name, last_name, email, created_at),
            )

        return UserRecord(
            user_id=user_id,
            username=username.lower(),
            first_name=first_name,
            last_name=last_name,
            email=email,
            created_at=_format_ts(created_at),
            is_enabled=True,
        )

    def get_by_username(self, username: str) -> UserRecord | None:
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT user_id, username, first_name, last_name, email, is_enabled, created_at
                FROM users
                WHERE username = %s
                """,
                (username.strip().lower(),),
            )
            row = fetchone(cursor)
        return _row_to_user(row) if row else None

    def get_by_id(self, user_id: str) -> UserRecord | None:
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT user_id, username, first_name, last_name, email, is_enabled, created_at
                FROM users
                WHERE user_id = %s::uuid
                """,
                (user_id,),
            )
            row = fetchone(cursor)
        return _row_to_user(row) if row else None

    def touch_browser(
        self,
        browser_id: str,
        user_id: str | None = None,
        browser_info: str | None = None,
    ) -> None:
        """Record a visit: last seen now, the browser details, and who signed in, if anyone."""
        now = datetime.now(timezone.utc)
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO browser_uuids (browser_id, browser_info, created_at, last_seen_at)
                VALUES (%s::uuid, %s, %s, %s)
                ON CONFLICT (browser_id) DO UPDATE
                SET last_seen_at = EXCLUDED.last_seen_at,
                    browser_info = COALESCE(EXCLUDED.browser_info, browser_uuids.browser_info)
                """,
                (browser_id, browser_info, now, now),
            )
            if user_id is not None:
                cursor.execute(
                    """
                    INSERT INTO browser_users (browser_id, user_id, first_seen_at, last_seen_at)
                    VALUES (%s::uuid, %s::uuid, %s, %s)
                    ON CONFLICT (browser_id, user_id) DO UPDATE
                    SET last_seen_at = EXCLUDED.last_seen_at
                    """,
                    (browser_id, user_id, now, now),
                )

    def browser_active(self, browser_id: str) -> bool | None:
        """False when an administrator has turned this browser off (is_active = FALSE),
        None when it has never been recorded."""
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT is_active FROM browser_uuids WHERE browser_id = %s::uuid",
                (browser_id,),
            )
            row = fetchone(cursor)
        return None if row is None else bool(row["is_active"])
