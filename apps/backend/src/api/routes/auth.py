import uuid

from fastapi import APIRouter, Depends, HTTPException

from api import access
from api.auth import check_access, create_access_token, get_current_user
from api.schemas import (
    AccessModeResponse,
    AuthResponse,
    BrowserLoginRequest,
    LoginRequest,
    RegisterRequest,
    UserResponse,
)
from session.users import UserRecord, UserStore

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _user_response(user: UserRecord) -> UserResponse:
    return UserResponse(
        user_id=user.user_id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        is_enabled=user.is_enabled,
    )


def _auth_response(user: UserRecord, browser_id: str | None = None) -> AuthResponse:
    return AuthResponse(
        access_token=create_access_token(user, browser_id),
        user=_user_response(user),
    )


@router.get("/mode", response_model=AccessModeResponse)
def mode() -> AccessModeResponse:
    """How this deployment lets users in (CHAT_ACCESS_MODE); read by the UI on start-up."""
    current = access.access_mode()
    return AccessModeResponse(mode=current, show_history=access.shows_history(current))


@router.post("/register", response_model=AuthResponse)
def register(request: RegisterRequest) -> AuthResponse:
    if not access.uses_login():
        raise access.login_off()
    try:
        user = UserStore().register(
            username=request.username,
            first_name=request.first_name,
            last_name=request.last_name,
            email=request.email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _auth_response(user)


@router.post("/login", response_model=AuthResponse)
def login(request: LoginRequest) -> AuthResponse:
    if not access.uses_login():
        raise access.login_off()
    store = UserStore()
    user = store.get_by_username(request.username)
    if user is None or user.account_type != "user":
        raise access.user_not_found()
    # browser_id is stored as a UUID; a malformed one is ignored rather than failing login.
    browser_id = request.browser_id if request.browser_id and _is_uuid(request.browser_id) else None
    check_access(user, browser_id, store)
    if browser_id:
        store.touch_browser(browser_id, user.user_id)
    return _auth_response(user, browser_id)


@router.post("/browser", response_model=AuthResponse)
def browser_login(request: BrowserLoginRequest) -> AuthResponse:
    """Start a chat session for a browser id, without a username (browser modes only)."""
    if access.uses_login():
        raise access.browser_access_off()
    if not _is_uuid(request.browser_id):
        raise HTTPException(status_code=400, detail="browser_id must be a UUID.")
    browser_id = str(uuid.UUID(request.browser_id))
    store = UserStore()
    if store.is_browser_blocked(browser_id):
        raise access.browser_blocked(browser_id)
    store.touch_browser(browser_id)  # keeps the last signed-in user, if any
    user = store.get_or_create_browser_user(browser_id)
    check_access(user, browser_id, store)
    return _auth_response(user, browser_id)


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return True


@router.get("/me", response_model=UserResponse)
def me(user: UserRecord = Depends(get_current_user)) -> UserResponse:
    return _user_response(user)
