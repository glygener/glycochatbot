import hmac
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api import access
from session.owner import ChatOwner
from session.users import UserRecord, UserStore

ALGORITHM = "HS256"
TOKEN_HOURS = 24 * 14
PUBLIC_SECRET = "glycochat-dev-secret-change-me-32b"  # was in .env.example, never to be used
security = HTTPBearer(auto_error=False)


def auth_secret() -> str:
    secret = os.getenv("AUTH_SECRET", "").strip()
    if not secret or secret == PUBLIC_SECRET:
        raise RuntimeError(
            "AUTH_SECRET is missing or still the public example of earlier versions, with which "
            "anyone could sign in. Run scripts/setup_env.sh, then start the backend again."
        )
    return secret


def interface_token() -> str:
    """INTERFACE_TOKEN of .env, the same for all visitors; empty turns the check off."""
    return os.getenv("INTERFACE_TOKEN", "").strip()


def require_interface(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
) -> None:
    """Only for requests from the chatbot's own pages, which send INTERFACE_TOKEN as bearer token.

    For the requests before sign-in. They give out the visitor's own token, which all others need
    (get_current_owner), so nothing works without INTERFACE_TOKEN. It keeps out programs that call
    the API directly, but is no secret: whoever opens the page can find it there.
    """
    expected = interface_token()
    sent = credentials.credentials if credentials else ""
    if expected and not hmac.compare_digest(sent.encode(), expected.encode()):
        raise access.page_outdated()


def create_access_token(user: UserRecord | None, browser_id: str | None = None) -> str:
    """Token for a signed-in user, or (``user=None``, browser modes) for a browser."""
    now = datetime.now(timezone.utc)
    payload = {
        "exp": now + timedelta(hours=TOKEN_HOURS),
        "iat": now,
        "mode": access.access_mode(),
    }
    if user is not None:
        payload |= {
            "sub": user.user_id,
            "username": user.username,
            "first_name": user.first_name,
            "last_name": user.last_name,
        }
    if browser_id:
        # Lets every request re-check whether this browser has been blocked.
        payload["bid"] = browser_id
    return jwt.encode(payload, auth_secret(), algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, auth_secret(), algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token.") from exc


def check_access(user: UserRecord | None, browser_id: str | None, store: UserStore) -> None:
    """Raise a 403 when the browser id or the username has been turned off."""
    if browser_id and store.browser_active(browser_id) is False:
        raise access.browser_blocked(browser_id)
    if user is not None and not user.is_enabled:
        raise access.user_disabled(user.username)


def get_current_owner(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
) -> ChatOwner:
    """Who is asking: the signed-in user, or the browser when the server skips sign-in.

    A token from another access mode is refused, so changing CHAT_ACCESS_MODE takes effect at
    once; the UI then signs in again the way the new mode needs.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required.")
    payload = decode_token(credentials.credentials)
    user_id, browser_id = payload.get("sub"), payload.get("bid")
    mode = access.access_mode()
    if payload.get("mode", access.LOGIN) != mode:  # tokens from before "mode" were for login
        raise HTTPException(status_code=401, detail="Please reload the page.")
    store = UserStore()
    if access.uses_login(mode):
        if not user_id:
            raise HTTPException(status_code=401, detail="Please sign in.")
        user = store.get_by_id(str(user_id))
        if user is None:
            raise HTTPException(status_code=401, detail="User not found.")
        check_access(user, browser_id, store)
        return ChatOwner(mode, user=user, browser_id=browser_id)
    if user_id or not browser_id or store.browser_active(browser_id) is None:
        raise HTTPException(status_code=401, detail="Please reload the page.")
    check_access(None, browser_id, store)
    return ChatOwner(mode, browser_id=browser_id)
