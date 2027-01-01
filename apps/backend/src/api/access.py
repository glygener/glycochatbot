"""How users reach the chatbot, set per deployment with ``CHAT_ACCESS_MODE`` in ``.env``.

* ``login`` (default, also ``0``): users sign in with a username; chats belong to the user,
  so the same username sees the same chats in any browser. Sign out is shown.
* ``browser_history`` (also ``1``): no sign-in. Chats belong to this browser's id (kept in
  localStorage), so the browser sees its past chats after a refresh. No sign out.
* ``single_chat`` (also ``2``): no sign-in and no history. The user sees one conversation;
  a page refresh starts an empty one. Chats are still stored under the browser id.
* ``widget`` (also ``3``): for the React interface only, whose home page becomes a sample page
  with the chat widget. Everything else works as in ``single_chat``, which is also the mode
  that tokens and stored chats get. Streamlit shows its normal ``single_chat`` page.

Access can be turned off for a username (``users.is_enabled``) or for a browser id
(``browser_uuids.is_active``). Blocked requests get a 403 whose ``detail`` is
``{"code": ..., "message": ...}`` so the UI can show the right message.
"""

from __future__ import annotations

import logging
import os

from fastapi import HTTPException

logger = logging.getLogger("api.access")

LOGIN = "login"
BROWSER_HISTORY = "browser_history"
SINGLE_CHAT = "single_chat"
WIDGET = "widget"  # single_chat with another home page in React; see shows_widget()
MODES = (LOGIN, BROWSER_HISTORY, SINGLE_CHAT)
_ALIASES = {"0": LOGIN, "1": BROWSER_HISTORY, "2": SINGLE_CHAT, "3": WIDGET}


def _setting() -> str:
    raw = os.getenv("CHAT_ACCESS_MODE", LOGIN).strip().lower()
    return _ALIASES.get(raw, raw)


def shows_widget() -> bool:
    return _setting() == WIDGET


def access_mode() -> str:
    """One of MODES; ``widget`` counts as ``single_chat``."""
    mode = _setting()
    if mode == WIDGET:
        return SINGLE_CHAT
    if mode not in MODES:
        logger.warning("Unknown CHAT_ACCESS_MODE %r; using %r.", mode, LOGIN)
        return LOGIN
    return mode


def uses_login(mode: str | None = None) -> bool:
    return (mode or access_mode()) == LOGIN


def shows_history(mode: str | None = None) -> bool:
    return (mode or access_mode()) != SINGLE_CHAT


def denied(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def user_disabled(username: str) -> HTTPException:
    return denied(
        403,
        "user_disabled",
        f"The username @{username} is not enabled for the GlyGen Chatbot yet. "
        "Please contact the administrator to have it enabled.",
    )


def browser_blocked(browser_id: str) -> HTTPException:
    return denied(
        403,
        "browser_blocked",
        "The GlyGen Chatbot is not available in this browser because access from it has been "
        "turned off. If you think this is a mistake, contact the administrator and quote "
        f"browser ID {browser_id}.",
    )


def user_not_found() -> HTTPException:
    return denied(
        401,
        "user_not_found",
        "We could not find that username. Please check the spelling.",
    )


def page_outdated() -> HTTPException:
    """Not 401, after which a page would sign in again: it needs the new page first."""
    return denied(
        403,
        "page_outdated",
        "This page is out of date. Please refresh it.",
    )


def login_off() -> HTTPException:
    return denied(
        403,
        "login_off",
        "This chatbot does not use usernames. Open the chat page to start chatting.",
    )


def browser_access_off() -> HTTPException:
    return denied(
        403,
        "browser_access_off",
        "This chatbot requires signing in with a username.",
    )
