import uuid

from fastapi import APIRouter, Depends, HTTPException

from api import access
from api.answer_stream import streaming_on
from api.auth import check_access, create_access_token, get_current_owner, require_interface
from api.rate_limit import limit_sign_ins
from api.schemas import (
    AccessModeResponse,
    AuthResponse,
    BrowserLoginRequest,
    LoginRequest,
    RegisterRequest,
    UserResponse,
)
from session.browser_info import describe_browser
from session.owner import ChatOwner
from session.users import UserRecord, UserStore

router = APIRouter(prefix="/auth", tags=["auth"])
FROM_PAGE = [Depends(require_interface)]
SIGN_IN = [*FROM_PAGE, Depends(limit_sign_ins)]


def _user_response(user: UserRecord | None) -> UserResponse:
    if user is None:
        return UserResponse()  # browser modes: nobody is signed in
    return UserResponse(
        user_id=user.user_id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        is_enabled=user.is_enabled,
    )


def _auth_response(user: UserRecord | None, browser_id: str | None = None) -> AuthResponse:
    return AuthResponse(
        access_token=create_access_token(user, browser_id),
        user=_user_response(user),
    )


@router.get("/mode", response_model=AccessModeResponse, dependencies=FROM_PAGE)
@router.post("/mode", response_model=AccessModeResponse, dependencies=FROM_PAGE)
def mode() -> AccessModeResponse:
    """How this deployment lets users in (CHAT_ACCESS_MODE) and whether answers are shown while
    they are written (CHAT_STREAMING); read by the UI on start-up."""
    current = access.access_mode()
    return AccessModeResponse(
        mode=current,
        show_history=access.shows_history(current),
        widget=access.shows_widget(),
        streaming=streaming_on(),
    )


@router.post("/register", response_model=AuthResponse, dependencies=SIGN_IN)
def register(request: RegisterRequest) -> AuthResponse:
    if not access.uses_login():
        raise access.login_off()
    store = UserStore()
    browser_id = _known_browser_id(request.browser_id)
    check_access(None, browser_id, store)  # before the account is created
    try:
        user = store.register(
            username=request.username,
            first_name=request.first_name,
            last_name=request.last_name,
            email=request.email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if browser_id:
        store.touch_browser(
            browser_id, user.user_id, browser_info=describe_browser(request.user_agent)
        )
    return _auth_response(user, browser_id)


@router.post("/login", response_model=AuthResponse, dependencies=SIGN_IN)
def login(request: LoginRequest) -> AuthResponse:
    if not access.uses_login():
        raise access.login_off()
    store = UserStore()
    user = store.get_by_username(request.username)
    if user is None:
        raise access.user_not_found()
    browser_id = _known_browser_id(request.browser_id)
    check_access(user, browser_id, store)
    if browser_id:
        store.touch_browser(
            browser_id, user.user_id, browser_info=describe_browser(request.user_agent)
        )
    return _auth_response(user, browser_id)


@router.post("/browser", response_model=AuthResponse, dependencies=SIGN_IN)
def browser_login(request: BrowserLoginRequest) -> AuthResponse:
    """Start a chat session for a browser id, without a username (browser modes only)."""
    if access.uses_login():
        raise access.browser_access_off()
    if not _is_uuid(request.browser_id):
        raise HTTPException(status_code=400, detail="browser_id must be a UUID.")
    browser_id = str(uuid.UUID(request.browser_id))
    store = UserStore()
    check_access(None, browser_id, store)
    store.touch_browser(browser_id, browser_info=describe_browser(request.user_agent))
    return _auth_response(None, browser_id)


def _known_browser_id(value: str | None) -> str | None:
    """The browser id if it is a UUID; a malformed one is ignored rather than failing."""
    return value if value and _is_uuid(value) else None


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return True


@router.get("/me", response_model=UserResponse)
@router.post("/me", response_model=UserResponse)
def me(owner: ChatOwner = Depends(get_current_owner)) -> UserResponse:
    return _user_response(owner.user)
