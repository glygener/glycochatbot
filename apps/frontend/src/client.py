import json
import os
import threading
import time
from collections.abc import Callable

import requests
import requests.adapters


API_PATH = "/chatbot_api"  # as in the backend's api/server.py
NO_ANSWER = "Something went wrong and there is no answer. Please try again in a few minutes."
TIMEOUT = "The answer is taking too long. Please try again."
NOT_REACHED = "The chatbot could not be reached. Please try again in a few minutes."


class ApiError(RuntimeError):
    """An error answer from the API, with a message for the visitor. ``status`` is 0 when the
    API could not be reached. ``code`` is set for access errors, e.g. user_disabled,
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
        detail = response.json().get("detail")
    except (ValueError, AttributeError):  # not the API's own answer, e.g. a proxy's error page
        detail = None
    raise _error(response.status_code, detail)


def _error(status: int, detail) -> ApiError:
    if status >= 500 and status != 503:
        # 503 says why (busy); the text of other server errors is of no use to a visitor.
        return ApiError(status, NO_ANSWER)
    if isinstance(detail, dict):
        return ApiError(status, str(detail.get("message", "")), detail.get("code"))
    if isinstance(detail, list):  # validation errors
        detail = "; ".join(str(item.get("msg", item)) for item in detail)
    return ApiError(status, str(detail or NO_ANSWER))


def error_text(exc: Exception) -> str:
    """What to show the visitor; never internal details such as the API's address."""
    return (exc.message if isinstance(exc, ApiError) else "") or NO_ANSWER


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
                size = int(os.getenv("GLYGEN_CHATBOT_API_POOL_SIZE", "100"))
                session = requests.Session()
                adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=size)
                session.mount("http://", adapter)
                session.mount("https://", adapter)
                _session = session
    return _session


def _call(method: str, url: str, **options) -> requests.Response:
    try:
        response = _http().request(method, url, **options)
    except requests.Timeout as exc:
        raise ApiError(0, TIMEOUT) from exc
    except requests.RequestException as exc:
        raise ApiError(0, NOT_REACHED) from exc
    return _check(response)


class GlygenApiClient:
    def __init__(
        self, base_url: str | None = None, timeout: float = 300.0, forwarded_for: str | None = None
    ) -> None:
        self.base_url = (base_url or os.getenv("GLYGEN_CHATBOT_API_URL", "http://127.0.0.1:8000")).rstrip("/")
        self.timeout = timeout or 300.0
        self.token: str | None = None
        self.forwarded_for = forwarded_for  # the visitor's address, see the backend's api/visitor.py

    def set_token(self, token: str | None) -> None:
        self.token = token

    def _url(self, path: str) -> str:
        return f"{self.base_url}{API_PATH}{path}"

    def _headers(self, auth: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {"X-Forwarded-For": self.forwarded_for} if self.forwarded_for else {}
        if auth:
            if not self.token:
                raise RuntimeError("Not logged in.")
            headers["Authorization"] = f"Bearer {self.token}"
        elif token := os.getenv("INTERFACE_TOKEN", "").strip():
            # Before sign-in: shows the API that this is the chatbot's own interface.
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def health(self) -> dict:
        response = _call("GET", self._url("/health"), timeout=self.timeout)
        return response.json()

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
        response = _call(
            "POST",
            self._url("/auth/register"),
            headers=self._headers(),
            json=payload,
            timeout=15,
        )
        return response.json()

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
        response = _call(
            "POST",
            self._url("/auth/login"),
            headers=self._headers(),
            json=payload,
            timeout=15,
        )
        return response.json()

    def access_mode(self) -> dict:
        """{"mode": "login" | "browser_history" | "single_chat", "show_history": bool,
        "streaming": bool}"""
        return _call("GET", self._url("/auth/mode"), headers=self._headers(), timeout=10).json()

    def browser_login(self, browser_id: str, user_agent: str | None = None) -> dict:
        response = _call(
            "POST",
            self._url("/auth/browser"),
            headers=self._headers(),
            json={"browser_id": browser_id, "user_agent": user_agent},
            timeout=15,
        )
        return response.json()

    def me(self) -> dict:
        response = _call(
            "GET",
            self._url("/auth/me"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return response.json()

    def create_session(self) -> dict:
        response = _call(
            "POST",
            self._url("/sessions/create"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return response.json()

    def list_sessions(self) -> list[dict]:
        response = _call(
            "GET",
            self._url("/sessions/list"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return response.json()

    def delete_session(self, session_id: str) -> dict:
        response = _call(
            "DELETE",
            self._url(f"/sessions/{session_id}/delete"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return response.json()

    def get_messages(self, session_id: str) -> dict:
        response = _call(
            "GET",
            self._url(f"/sessions/{session_id}/messages"),
            headers=self._headers(auth=True),
            timeout=10,
        )
        return response.json()

    def follow_answer(self, session_id: str, on_event: Callable[[dict], None]) -> dict:
        """Wait for an answer that was asked for by an earlier page (``pending`` in
        ``get_messages``). ``on_event`` gets the stage and the text so far, like ``chat_stream``."""
        end = time.monotonic() + self.timeout
        while True:
            try:
                chat = self.get_messages(session_id)
            except ApiError as exc:
                # A short interruption is no reason to give up.
                if exc.status in (401, 403, 404) or time.monotonic() > end:
                    raise
            else:
                pending = chat.get("pending")
                if not pending:
                    last = chat["messages"][-1] if chat["messages"] else {}
                    if last.get("role") != "assistant":
                        raise ApiError(0, NO_ANSWER)
                    return {"answer": last["content"]}
                if time.monotonic() > end:
                    raise ApiError(0, TIMEOUT)
                # The text says more than the stage.
                for kind in ("corrected_question", "text" if pending.get("text") else "stage"):
                    if pending.get(kind):
                        on_event({"type": kind, kind: pending[kind]})
            time.sleep(1)

    def chat(self, session_id: str, question: str) -> dict:
        response = _call(
            "POST",
            self._url("/chat"),
            headers=self._headers(auth=True),
            json={"session_id": session_id, "question": question},
            timeout=self.timeout,
        )
        return response.json()

    def chat_stream(self, session_id: str, question: str, on_event: Callable[[dict], None]) -> dict:
        """Like ``chat``; ``on_event`` gets the stages and the text while the answer is made
        (see the backend's api/answer_stream.py)."""
        with _call(
            "POST",
            self._url("/chat/stream"),
            headers=self._headers(auth=True),
            json={"session_id": session_id, "question": question},
            timeout=self.timeout,
            stream=True,
        ) as response:
            try:
                for line in response.iter_lines(chunk_size=None):
                    event = json.loads(line)
                    if event["type"] == "done":
                        return event
                    if event["type"] == "error":
                        raise _error(event["status"], event["detail"])
                    on_event(event)
            except (requests.RequestException, ValueError) as exc:
                raise ApiError(0, NOT_REACHED) from exc
        raise ApiError(0, NOT_REACHED)  # the answer ended too early
