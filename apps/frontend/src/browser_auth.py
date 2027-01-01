"""Keep users signed in across page refreshes until they sign out.

The browser stores only two values in localStorage:

* ``glyco_username``: the signed-in username (removed on sign-out);
* ``glyco_browser_id``: a random id for this browser, sent to the API on login.

Each tab also keeps the id of its open chat (``glyco_open_chat``) in sessionStorage, so a page
refresh opens the same chat. It is gone when the tab closes, and removed on sign-out. In
``single_chat`` it only keeps the chat whose question is waiting (``glyco_waiting_chat``).

When the server's CHAT_ACCESS_MODE skips sign-in (``browser_history`` or ``single_chat``),
only the browser id is used: ``ensure_browser_session`` exchanges it for a token, and no
username is ever stored.

The access token and user details stay in the server-side Streamlit session and are never
written to the browser. On a refresh the stored username is sent to the login API again,
which returns a fresh token, so the user stays signed in and their chats reload.

localStorage is read and written by a small component (``browser_storage/index.html``)
that returns the result to Python, so each change is confirmed before the app moves on.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import uuid

import streamlit as st
import streamlit.components.v1 as components

from client import ApiError

_storage_component = components.declare_component(
    "glyco_browser_storage",
    path=str(Path(__file__).resolve().parent / "browser_storage"),
)

# Session keys cleared on sign-out.
_AUTH_KEYS = (
    "access_token", "user", "session_id", "messages", "pending_username", "access_error",
    "stored_chat", "chat_error", "refill_question",
)

# API answers that mean "you may not use the chatbot": shown as a message, not a login form.
BLOCKING_CODES = ("user_disabled", "browser_blocked")


def blocked(exc: Exception) -> bool:
    return isinstance(exc, ApiError) and exc.code in BLOCKING_CODES


def show_blocked(exc: ApiError) -> None:
    """Remember an access error; the app shows it instead of the chat."""
    st.session_state.access_error = {"code": exc.code, "message": exc.message}


def _storage(op: str, username: str | None = None) -> dict[str, Any] | None:
    """Run one storage operation in the browser; None until the browser has answered.

    Each request gets its own widget key (bumped on sign-out), so an answer from before a
    sign-out is never reused afterwards.
    """
    nonce = st.session_state.setdefault("storage_nonce", 0)
    key = f"glyco_storage_{op}_{nonce}_{username or ''}"
    return _storage_component(op=op, username=username, key=key, default=None)


def user_agent() -> str | None:
    """The visitor's browser details, saved with the browser id for administrators."""
    try:
        return st.context.headers.get("User-Agent")
    except Exception:  # details are optional: never block sign-in
        return None


def _forget_chat() -> None:
    """A new sign-in opens the latest chat, not the one an earlier user had open."""
    for key in ("session_id", "stored_chat", "chat_error", "refill_question", "pending_answers"):
        st.session_state.pop(key, None)
    st.session_state.messages = []


def _sign_in(client, username: str) -> None:
    result = client.login(
        username, browser_id=st.session_state.get("browser_id"), user_agent=user_agent()
    )
    st.session_state.access_token = result["access_token"]
    st.session_state.user = result["user"]
    client.set_token(result["access_token"])


def remember_login(client, username: str) -> None:
    """Sign in from the login form; the username is saved to the browser on the next run."""
    _sign_in(client, username)
    st.session_state.pending_username = username
    _forget_chat()


def remember_registration(result: dict) -> None:
    """Keep the session from /register and save the username to the browser."""
    st.session_state.access_token = result["access_token"]
    st.session_state.user = result["user"]
    st.session_state.pending_username = result["user"]["username"]
    _forget_chat()


def sign_out() -> None:
    """Forget the session now; the stored username is removed on the next run."""
    for key in _AUTH_KEYS:
        st.session_state.pop(key, None)
    st.session_state.storage_nonce = st.session_state.get("storage_nonce", 0) + 1
    st.session_state.logout_pending = True
    st.session_state.storage_checked = False


def _save_pending_username() -> None:
    pending = st.session_state.get("pending_username")
    if not pending:
        return
    result = _storage("set", pending)
    if result is not None and (result.get("username") == pending or not result.get("ok")):
        st.session_state.pop("pending_username", None)


def ensure_signed_in(client) -> bool:
    """True when the user is signed in, restoring the login from the browser if possible.

    Returns False when the login form should be shown. While the browser has not answered
    yet, it shows a short loading message and stops the script; the browser's answer
    reruns it.
    """
    if st.session_state.get("logout_pending"):
        result = _storage("clear")
        if result is None:
            st.caption("Signing out…")
            st.stop()
        st.session_state.pop("logout_pending", None)
        st.session_state.storage_checked = True
        st.session_state.browser_id = result.get("browser_id") or st.session_state.get("browser_id")
        return False

    if st.session_state.get("access_token") and st.session_state.get("user"):
        _save_pending_username()
        return True

    if st.session_state.get("storage_checked"):
        return False

    stored = _storage("get")
    if stored is None:
        st.caption("Loading…")
        st.stop()
    st.session_state.storage_checked = True
    st.session_state.browser_id = stored.get("browser_id") or st.session_state.get("browser_id")
    username = stored.get("username")
    if not username:
        return False
    st.session_state.stored_chat = stored.get("open_chat")
    try:
        _sign_in(client, username)
    except Exception as exc:
        if blocked(exc):
            # Keep the stored username: once it is enabled again, a refresh signs in.
            show_blocked(exc)
            return False
        if not (isinstance(exc, ApiError) and exc.status == 401):
            # The API is down or busy: keep the username, so the next try signs in.
            st.session_state.storage_checked = False
            raise
        # The stored user no longer exists: forget it and ask again.
        sign_out()
        st.rerun()
    return True


def session_expired(client) -> None:
    """The API rejected the token: sign in again with the stored username."""
    for key in ("access_token", "user"):
        st.session_state.pop(key, None)
    client.set_token(None)
    st.session_state.storage_checked = False


def ensure_browser_session(client) -> bool:
    """Sign-in-free modes: get a token for this browser's id. False when access is blocked.

    The browser id comes from localStorage. If storage is unavailable (for example a private
    window that blocks it), a temporary id is used for this page only.
    """
    if st.session_state.get("access_error"):
        return False
    if st.session_state.get("access_token") and st.session_state.get("user"):
        return True

    if not st.session_state.get("browser_id"):
        stored = _storage("get")
        if stored is None:
            st.caption("Loading…")
            st.stop()
        st.session_state.browser_id = stored.get("browser_id") or str(uuid.uuid4())
        st.session_state.stored_chat = stored.get("open_chat")
        st.session_state.waiting_chat = stored.get("waiting_chat")

    try:
        result = client.browser_login(st.session_state.browser_id, user_agent=user_agent())
    except Exception as exc:
        if blocked(exc):
            show_blocked(exc)
            return False
        raise
    st.session_state.access_token = result["access_token"]
    st.session_state.user = result["user"]
    client.set_token(result["access_token"])
    return True


def forwarded_for() -> str | None:
    """The addresses that the visitor's request came through, for the backend (api/visitor.py):
    those a web server in front sent, then the one Streamlit sees (none for this computer)."""
    try:
        addresses = [st.context.headers.get("X-Forwarded-For"), st.context.ip_address or "127.0.0.1"]
        return ", ".join(address for address in addresses if address)
    except Exception:  # never keeps the page from opening
        return None
