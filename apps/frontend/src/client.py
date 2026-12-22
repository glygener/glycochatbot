import os
import threading

import requests
import requests.adapters


class ApiError(RuntimeError):
    """An error answer from the API. ``code`` is set for access errors, e.g. user_disabled,
    browser_blocked, user_not_found (see the backend's api/access.py)."""

    def __init__(self, status: int, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _check(response: requests.Response) -> requests.Response:
    if response.status_code < 400:
        return response
    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        detail = response.text
    if isinstance(detail, dict):
        raise ApiError(response.status_code, str(detail.get("message", "")), detail.get("code"))
    if isinstance(detail, list):  # validation errors
        detail = "; ".join(str(item.get("msg", item)) for item in detail)
    raise ApiError(response.status_code, str(detail or f"HTTP {response.status_code}"))


_session: requests.Session | None = None
_session_lock = threading.Lock()


def _http() -> requests.Session:
    """One keep-alive connection pool to the backend, shared by every browser tab.

    Each tab still has its own GlygenApiClient and token; the token is sent per request in
    the Authorization header, never stored on the shared session, and the backend sets no
    cookies, so tabs cannot see each other's sign-in.
    """
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                size = int(os.getenv("GLYGEN_API_POOL_SIZE", "100"))
                session = requests.Session()
                adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=size)
                session.mount("http://", adapter)
                session.mount("https://", adapter)
                _session = session
    return _session


class GlygenApiClient:
    def __init__(self, base_url: str | None = None, timeout: float = 300.0) -> None:
        self.base_url = (base_url or os.getenv("GLYGEN_API_URL", "http://127.0.0.1:8000")).rstrip("/")
        self.timeout = timeout or 300.0
        self.token: str | None = None

    def set_token(self, token: str | None) -> None:
        self.token = token

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _headers(self, auth: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {}
        if auth:
            if not self.token:
                raise RuntimeError("Not logged in.")
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def health(self) -> dict:
        response = _http().get(self._url("/health"), timeout=self.timeout)
        return _check(response).json()

    def register(
        self,
        first_name: str,
        last_name: str,
        username: str,
        email: str | None = None,
        browser_id: str | None = None,
        user_agent: str | None = None,
    ) -> dict:
        payload = {
            "first_name": first_name,
            "last_name": last_name,
            "username": username,
        }
        if email:
            payload["email"] = email
        if browser_id:
            payload["browser_id"] = browser_id
        if user_agent:
            payload["user_agent"] = user_agent
        response = _http().post(
            self._url("/api/v1/auth/register"),
            json=payload,
            timeout=15,
        )
        return _check(response).json()

    def login(
        self,
        username: str,
        browser_id: str | None = None,
        user_agent: str | None = None,
    ) -> dict:
        payload: dict = {"username": username}
        if browser_id:
            payload["browser_id"] = browser_id
        if user_agent:
            payload["user_agent"] = user_agent
        response = _http().post(
            self._url("/api/v1/auth/login"),
            json=payload,
            timeout=15,
        )
        return _check(response).json()

    def access_mode(self) -> dict:
        """{"mode": "login" | "browser_history" | "single_chat", "show_history": bool}"""
        return _check(_http().get(self._url("/api/v1/auth/mode"), timeout=10)).json()

    def browser_login(self, browser_id: str, user_agent: str | None = None) -> dict:
        response = _http().post(
            self._url("/api/v1/auth/browser"),
            json={"browser_id": browser_id, "user_agent": user_agent},
            timeout=15,
        )
        return _check(response).json()

    def me(self) -> dict:
        response = _http().get(
            self._url("/api/v1/auth/me"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return _check(response).json()

    def create_session(self) -> dict:
        response = _http().post(
            self._url("/api/v1/sessions"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return _check(response).json()

    def list_sessions(self) -> list[dict]:
        response = _http().get(
            self._url("/api/v1/sessions"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return _check(response).json()

    def delete_session(self, session_id: str) -> dict:
        response = _http().delete(
            self._url(f"/api/v1/sessions/{session_id}"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return _check(response).json()

    def get_messages(self, session_id: str) -> dict:
        response = _http().get(
            self._url(f"/api/v1/sessions/{session_id}/messages"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return _check(response).json()

    def chat(self, session_id: str, question: str) -> dict:
        response = _http().post(
            self._url("/api/v1/chat"),
            headers=self._headers(auth=True),
            json={"session_id": session_id, "question": question},
            timeout=self.timeout,
        )
        return _check(response).json()
