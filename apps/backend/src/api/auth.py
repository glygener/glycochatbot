import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api import access
from session.users import UserRecord, UserStore

ALGORITHM = "HS256"
TOKEN_HOURS = 24 * 14
security = HTTPBearer(auto_error=False)


def auth_secret() -> str:
    return os.getenv("AUTH_SECRET", "glycochat-dev-secret-change-me-32b")


def create_access_token(user: UserRecord, browser_id: str | None = None) -> str:
    payload = {
        "sub": user.user_id,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "exp": datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS),
        "iat": datetime.now(timezone.utc),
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


def check_access(user: UserRecord, browser_id: str | None, store: UserStore) -> None:
    """Raise a 403 when the browser id or the username has been turned off."""
    if browser_id and store.is_browser_blocked(browser_id):
        raise access.browser_blocked(browser_id)
    if not user.is_enabled:
        if user.account_type == "browser" and browser_id:
            raise access.browser_blocked(browser_id)
        raise access.user_disabled(user.username)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
) -> UserRecord:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentication required.")
    payload = decode_token(credentials.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token payload.")
    store = UserStore()
    user = store.get_by_id(str(user_id))
    if user is None:
        raise HTTPException(status_code=401, detail="User not found.")
    check_access(user, payload.get("bid"), store)
    return user
