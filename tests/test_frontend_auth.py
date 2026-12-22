"""Login persistence in the Streamlit UI (issues #41 and #42).

The browser side (localStorage) is replaced by an in-memory dict, and the API client by a
fake, so these tests check the app's decisions: what is stored, when the user is signed in
automatically, and what logout removes.
"""

import sys
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / "apps" / "frontend" / "src"
if str(FRONTEND) not in sys.path:
    sys.path.insert(0, str(FRONTEND))

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

import browser_auth  # noqa: E402
import client as client_module  # noqa: E402
from client import ApiError  # noqa: E402

USERS = {"alice": {"user_id": "u1", "username": "alice", "first_name": "Alice", "last_name": "Lee"}}
BROWSER_USER = {"user_id": "b1", "username": "browser_x", "first_name": "Browser", "last_name": "user"}


@pytest.fixture
def browser(monkeypatch):
    """Fake localStorage. ``answer=False`` simulates a browser that has not replied yet."""
    state = {"storage": {"glyco_browser_id": "browser-1"}, "answer": True, "logins": [],
             "mode": "login", "disabled": set(), "blocked_browsers": set(), "browser_logins": [],
             "sessions": [{"session_id": "s1", "preview": "Earlier chat"}]}

    def fake_storage(op, username=None):
        if not state["answer"]:
            return None
        storage = state["storage"]
        if op == "set" and username:
            storage["glyco_username"] = username
        elif op == "clear":
            storage.pop("glyco_username", None)
        return {"op": op, "ok": True, "username": storage.get("glyco_username"),
                "browser_id": storage["glyco_browser_id"]}

    def login(self, username, browser_id=None, user_agent=None):
        state["logins"].append((username, browser_id))
        if browser_id in state["blocked_browsers"]:
            raise ApiError(403, f"browser blocked {browser_id}", "browser_blocked")
        if username in state["disabled"]:
            raise ApiError(403, f"@{username} is not enabled", "user_disabled")
        if username not in USERS:
            raise ApiError(401, "We could not find that username.", "user_not_found")
        return {"access_token": f"token-{username}", "user": USERS[username]}

    def browser_login(self, browser_id, user_agent=None):
        state["browser_logins"].append(browser_id)
        if browser_id in state["blocked_browsers"]:
            raise ApiError(403, f"browser blocked {browser_id}", "browser_blocked")
        return {"access_token": f"token-{browser_id}", "user": BROWSER_USER}

    def me(self):
        return BROWSER_USER if self.token and self.token.startswith("token-browser") else USERS["alice"]

    monkeypatch.setattr(browser_auth, "_storage", fake_storage)
    monkeypatch.setattr(client_module.GlygenApiClient, "login", login)
    monkeypatch.setattr(client_module.GlygenApiClient, "browser_login", browser_login)
    monkeypatch.setattr(client_module.GlygenApiClient, "me", me)
    monkeypatch.setattr(client_module.GlygenApiClient, "access_mode",
                        lambda self: {"mode": state["mode"], "show_history": state["mode"] != "single_chat"})
    monkeypatch.setattr(client_module.GlygenApiClient, "list_sessions", lambda self: [])
    return state


def run_app():
    at = AppTest.from_file(str(FRONTEND / "app.py"), default_timeout=30)
    at.run()
    return at


def signed_in(at):
    return any(t.value.startswith("Hello,") for t in at.title)


def test_nothing_stored_shows_login_and_stores_only_browser_id(browser):
    at = run_app()
    assert not signed_in(at)
    assert at.text_input[0].label == "Username"
    assert browser["storage"] == {"glyco_browser_id": "browser-1"}


def test_stored_username_signs_in_after_refresh(browser):
    browser["storage"]["glyco_username"] = "alice"
    at = run_app()
    assert signed_in(at)
    assert browser["logins"] == [("alice", "browser-1")]  # stored username and browser id sent to the API


def test_login_form_saves_only_the_username(browser):
    at = run_app()
    at.text_input[0].input("alice")
    at.button[0].click()
    at.run()
    at.run()  # next run saves the username to the browser
    assert signed_in(at)
    assert browser["storage"] == {"glyco_browser_id": "browser-1", "glyco_username": "alice"}


def test_logout_removes_stored_username(browser):
    browser["storage"]["glyco_username"] = "alice"
    at = run_app()
    logout = next(b for b in at.button if b.label == "Log out")
    logout.click()
    at.run()
    assert not signed_in(at)
    assert "glyco_username" not in browser["storage"]
    assert browser["storage"]["glyco_browser_id"] == "browser-1"  # the browser id is not user data
    at.run()  # stays signed out, no automatic login
    assert not signed_in(at)
    assert browser["logins"] == [("alice", "browser-1")]


def test_unknown_stored_username_is_forgotten(browser):
    browser["storage"]["glyco_username"] = "ghost"
    at = run_app()
    assert not signed_in(at)
    assert "glyco_username" not in browser["storage"]


def test_waits_for_the_browser_before_showing_login(browser):
    browser["answer"] = False
    at = run_app()
    assert not signed_in(at)
    assert not at.text_input  # no login form flash while the browser has not answered
    assert any("Loading" in c.value for c in at.caption)


# --- CHAT_ACCESS_MODE and blocked access (issue #36) ---------------------------------------

def labels(at):
    return [b.label for b in at.button] + [b.label for b in at.sidebar.button]


def warnings(at):
    return " ".join(w.value for w in at.warning)


def test_browser_history_mode_skips_login_and_shows_past_chats(browser, monkeypatch):
    browser["mode"] = "browser_history"
    monkeypatch.setattr(client_module.GlygenApiClient, "list_sessions", lambda self: browser["sessions"])
    monkeypatch.setattr(client_module.GlygenApiClient, "get_messages",
                        lambda self, sid: {"messages": [{"role": "user", "content": "hi"}]})
    at = run_app()
    assert not at.text_input  # no login form
    assert browser["browser_logins"] == ["browser-1"] and browser["logins"] == []
    assert "Log out" not in labels(at)
    assert "New chat" in labels(at)
    assert any("Earlier chat" in label for label in labels(at))
    assert "glyco_username" not in browser["storage"]


def test_single_chat_mode_has_no_history_logout_or_new_chat(browser, monkeypatch):
    browser["mode"] = "single_chat"
    listed = []
    monkeypatch.setattr(client_module.GlygenApiClient, "list_sessions",
                        lambda self: listed.append(1) or browser["sessions"])
    at = run_app()
    assert not at.text_input
    assert browser["browser_logins"] == ["browser-1"]
    assert not labels(at)  # no Log out, no New chat, no past chats
    assert not listed  # past chats are never requested
    assert not at.info  # no "Click New chat" hint either


def test_single_chat_mode_starts_empty_after_refresh(browser, monkeypatch):
    browser["mode"] = "single_chat"
    created = []
    monkeypatch.setattr(client_module.GlygenApiClient, "create_session",
                        lambda self: created.append(1) or {"session_id": f"s{len(created)}"})
    monkeypatch.setattr(client_module.GlygenApiClient, "chat",
                        lambda self, sid, q: {"answer": "Answer."})
    monkeypatch.setattr(client_module.GlygenApiClient, "get_messages",
                        lambda self, sid: {"messages": [{"role": "user", "content": "Q?"},
                                                        {"role": "assistant", "content": "Answer."}]})
    at = run_app()
    at.chat_input[0].set_value("Q?").run()
    at.run()
    assert len(at.chat_message) == 2  # the conversation stays while the page is open
    refreshed = run_app()  # a page refresh is a new Streamlit session
    assert len(refreshed.chat_message) == 0


def test_disabled_stored_username_shows_message_and_keeps_username(browser):
    browser["storage"]["glyco_username"] = "alice"
    browser["disabled"].add("alice")
    at = run_app()
    assert not signed_in(at)
    assert "not enabled" in warnings(at)
    assert not at.text_input  # message screen, not the login form
    assert browser["storage"]["glyco_username"] == "alice"  # a refresh signs in once enabled
    at.button[0].click()  # "Sign in with a different username"
    at.run()
    at.run()
    assert at.text_input[0].label == "Username"
    assert "glyco_username" not in browser["storage"]


def test_disabled_username_from_login_form_shows_message(browser):
    browser["disabled"].add("alice")
    at = run_app()
    at.text_input[0].input("alice")
    at.button[0].click()
    at.run()
    assert "not enabled" in warnings(at)
    assert at.subheader[0].value == "Your username is not enabled"


def test_blocked_browser_in_login_mode(browser):
    browser["storage"]["glyco_username"] = "alice"
    browser["blocked_browsers"].add("browser-1")
    at = run_app()
    assert at.subheader[0].value == "This browser is blocked"
    assert "browser-1" in warnings(at)
    assert not labels(at)  # no way around it from the UI


@pytest.mark.parametrize("mode", ["browser_history", "single_chat"])
def test_blocked_browser_in_browser_modes(browser, mode):
    browser["mode"] = mode
    browser["blocked_browsers"].add("browser-1")
    at = run_app()
    assert at.subheader[0].value == "This browser is blocked"
    assert not at.chat_input


def test_user_disabled_while_chatting_shows_message(browser, monkeypatch):
    browser["storage"]["glyco_username"] = "alice"
    at = run_app()
    assert signed_in(at)

    def me(self):
        raise ApiError(403, "@alice is not enabled", "user_disabled")

    monkeypatch.setattr(client_module.GlygenApiClient, "me", me)
    at.run()
    assert "not enabled" in warnings(at)


def test_api_clients_share_one_http_pool_but_not_tokens():
    import client as api

    a, b = api.GlygenApiClient("http://x"), api.GlygenApiClient("http://x")
    a.set_token("token-a")
    b.set_token("token-b")
    assert api._http() is api._http()
    assert a._headers(auth=True)["Authorization"] == "Bearer token-a"
    assert b._headers(auth=True)["Authorization"] == "Bearer token-b"
    assert "Authorization" not in api._http().headers


def test_phone_scroll_runs_after_a_new_answer_only(browser, monkeypatch):
    browser["mode"] = "single_chat"
    monkeypatch.setattr(client_module.GlygenApiClient, "create_session",
                        lambda self: {"session_id": "s1"})
    monkeypatch.setattr(client_module.GlygenApiClient, "chat",
                        lambda self, sid, q: {"answer": "Answer."})
    monkeypatch.setattr(client_module.GlygenApiClient, "get_messages",
                        lambda self, sid: {"messages": [{"role": "user", "content": "Q?"},
                                                        {"role": "assistant", "content": "Answer."}]})

    def scroll_targets(at):
        bodies = [e.proto.body for e in at.get("html")]
        return [t for t in ("question", "answer") for b in bodies if f'const target = "{t}"' in b]

    at = run_app()
    assert scroll_targets(at) == []  # nothing on a plain page load
    at.chat_input[0].set_value("Q?").run()
    assert "answer" in scroll_targets(at)  # after the rerun: question at the top, answer below
    at.run()
    assert scroll_targets(at) == []  # later reruns leave the user's scroll position alone


def test_register_sends_the_browser_id_and_shows_a_block(browser, monkeypatch):
    sent = []

    def register(self, **fields):
        sent.append(fields)
        raise ApiError(403, "Access from this browser is off", "browser_blocked")

    monkeypatch.setattr(client_module.GlygenApiClient, "register", register)
    at = AppTest.from_file(str(FRONTEND / "pages" / "register.py"), default_timeout=30).run()
    for field, value in zip(at.text_input, ("Bob", "Cole", "", "bob")):
        field.input(value)
    at.button[0].click().run()
    assert sent[0]["browser_id"] == "browser-1" and sent[0]["username"] == "bob"
    assert [e.value for e in at.error] == ["Access from this browser is off"]
    assert "access_token" not in at.session_state


def test_open_page_follows_a_change_of_the_server_mode(browser, monkeypatch):
    browser["mode"] = "browser_history"
    at = run_app()
    at.session_state["session_id"] = "old-chat"
    at.session_state["messages"] = [{"role": "user", "content": "old question"}]
    browser["mode"] = "single_chat"
    answers = [ApiError(401, "Please reload the page."), BROWSER_USER]
    monkeypatch.setattr(client_module.GlygenApiClient, "me", lambda self: _next(answers))
    at.run()
    assert at.session_state["access_mode"] == "single_chat"
    assert "session_id" not in at.session_state and not at.exception
    assert not any("old question" in m.value for m in at.markdown)


def _next(answers):
    answer = answers.pop(0) if len(answers) > 1 else answers[0]
    if isinstance(answer, Exception):
        raise answer
    return answer


def marked(at):
    return [b.label for b in at.sidebar.button if b.label.startswith("•")]


@pytest.mark.parametrize("mode", ["login", "browser_history"])
def test_new_chat_is_current_and_stays_so_after_a_refresh(browser, monkeypatch, mode):
    browser["mode"] = mode
    browser["storage"]["glyco_username"] = "alice"
    chats = [{"session_id": "old", "preview": "What are N-glycans?"}]
    saved = {"old": [{"role": "user", "content": "What are N-glycans?"}], "new": []}

    def create_session(self):
        chats.insert(0, {"session_id": "new", "preview": "New chat"})
        return {"session_id": "new"}

    monkeypatch.setattr(client_module.GlygenApiClient, "list_sessions", lambda self: list(chats))
    monkeypatch.setattr(client_module.GlygenApiClient, "create_session", create_session)
    monkeypatch.setattr(client_module.GlygenApiClient, "get_messages",
                        lambda self, sid: {"messages": saved[sid]})
    at = run_app()
    assert marked(at) == ["• What are N-glycans?"]  # marked on the very first run
    next(b for b in at.sidebar.button if b.label == "New chat").click().run()
    for page in (at, run_app()):  # after the click, and after a refresh
        assert marked(page) == ["• New chat"]
        assert page.session_state["session_id"] == "new" and not page.chat_message
