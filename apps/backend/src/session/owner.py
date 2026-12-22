"""Whose chats a request may see.

``login`` mode: the signed-in user's, from any browser. ``browser_history`` and
``single_chat``: this browser's, written in the same mode. Every query on a chat goes through
``where()``, so a chat can never be reached by another user, browser or mode.
"""

from __future__ import annotations

from dataclasses import dataclass

from session.users import UserRecord

LOGIN = "login"


@dataclass(frozen=True)
class ChatOwner:
    access_mode: str
    user: UserRecord | None = None  # set in login mode only
    browser_id: str | None = None  # always set in the browser modes

    def __post_init__(self) -> None:
        if self.access_mode == LOGIN:
            if self.user is None:
                raise ValueError("login mode needs a user")
        elif self.user is not None or not self.browser_id:
            raise ValueError("the browser modes need a browser id and no user")

    @property
    def user_id(self) -> str | None:
        return self.user.user_id if self.user else None

    def where(self, table: str) -> tuple[str, list]:
        """SQL condition (and its values) for the chats this owner may use."""
        if self.access_mode == LOGIN:
            return f"{table}.access_mode = 'login' AND {table}.user_id = %s::uuid", [self.user_id]
        return (
            f"{table}.access_mode = %s AND {table}.browser_id = %s::uuid",
            [self.access_mode, self.browser_id],
        )
