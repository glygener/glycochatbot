"""Login persistence in the Streamlit UI (issues #41 and #42).

The browser side (localStorage) is replaced by an in-memory dict, and the API client by a
fake, so these tests check the app's decisions: what is stored, when the user is signed in
automatically, and what signing out removes.
"""

import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

FRONTEND = Path(__file__).resolve().parents[1] / "apps" / "frontend" / "src"
if str(FRONTEND) not in sys.path:
    sys.path.insert(0, str(FRONTEND))

streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

import browser_auth  # noqa: E402
import client as client_module  # noqa: E402
import pending_answer  # noqa: E402
from client import ApiError  # noqa: E402

USERS = {"alice": {"user_id": "u1", "username": "alice", "first_name": "Alice", "last_name": "Lee"}}
BROWSER_USER = {"user_id": "b1", "username": "browser_x", "first_name": "Browser", "last_name": "user"}


@pytest.fixture
def browser(monkeypatch):
    """Fake localStorage. ``answer=False`` simulates a browser that has not replied yet."""
    state = {"storage": {"glyco_browser_id": "browser-1"}, "answer": True, "logins": [],
             "mode": "login", "open_chat": None, "disabled": set(), "blocked_browsers": set(), "browser_logins": [],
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
                "browser_id": storage["glyco_browser_id"], "open_chat": state["open_chat"]}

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
    logout = next(b for b in at.button if b.label == "Sign out")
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
    assert "Sign out" not in labels(at)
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
    assert not at.sidebar.button  # no Sign out, no New chat, no past chats
    assert not listed  # past chats are never requested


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
    visitor = api.GlygenApiClient("http://x", forwarded_for="10.2.3.4")
    assert visitor._headers() == {"X-Forwarded-For": "10.2.3.4"} and a._headers() == {}
    assert b._headers(auth=True)["Authorization"] == "Bearer token-b"
    assert "Authorization" not in api._http().headers


def test_scroll_runs_after_a_new_answer_only(browser, monkeypatch):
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
    assert scroll_targets(at) == []  # nothing on an empty chat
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
    """The open chat in the list: bold and in a frame."""
    return [b.label for b in at.sidebar.button if b.label.startswith("**")]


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
    assert marked(at) == ["**What are N\\-glycans?**"]  # marked on the very first run
    next(b for b in at.sidebar.button if b.label == "New chat").click().run()
    for page in (at, run_app()):  # after the click, and after a refresh
        assert marked(page) == ["**New chat**"]
        assert page.session_state["session_id"] == "new" and not page.chat_message


# --- Chats, errors and the question box ------------------------------------------------------

@pytest.fixture
def chats(browser, monkeypatch):
    """Browser history mode with two saved chats; set ``fail`` to make a call fail."""
    browser["mode"] = "browser_history"
    saved = {"new": [{"role": "user", "content": "Newer"}, {"role": "assistant", "content": "B"}],
             "old": [{"role": "user", "content": "Older"}, {"role": "assistant", "content": "A"}]}
    state = {"saved": saved, "fail": {}, "browser": browser}

    def api(name, action):
        def call(self, *args):
            if name in state["fail"]:
                raise state["fail"][name]
            return action(*args)
        monkeypatch.setattr(client_module.GlygenApiClient, name, call)

    def get_messages(sid):
        if sid not in saved:
            raise ApiError(404, "Session not found.")
        return {"messages": list(saved[sid])}

    def chat(sid, question):
        saved[sid] += [{"role": "user", "content": question}, {"role": "assistant", "content": "Yes."}]
        return {"answer": "Yes."}

    api("list_sessions", lambda: [{"session_id": k, "preview": v[0]["content"] if v else "New chat"}
                                  for k, v in saved.items()])
    api("get_messages", get_messages)
    api("delete_session", lambda sid: saved.pop(sid))
    api("create_session", lambda: saved.update(made=[]) or {"session_id": "made"})
    api("chat", chat)
    return state


def button(at, label=None, key=None):
    return next(b for b in at.button if (b.label == label if label else b.key == key))


def errors(at):
    return [e.value for e in at.error]


def test_refresh_opens_the_chat_that_was_open(chats):
    at = run_app()
    assert at.session_state["session_id"] == "new"  # a new tab opens the latest chat
    button(at, key="chat_old").click().run()
    assert any('"glyco_open_chat", "old"' in e.proto.body for e in at.get("html"))
    chats["browser"]["open_chat"] = "old"
    assert run_app().session_state["session_id"] == "old"
    chats["browser"]["open_chat"] = "deleted-elsewhere"
    assert run_app().session_state["session_id"] == "new"


def test_failed_answer_keeps_the_question_and_hides_details(chats):
    at = run_app()
    chats["fail"]["chat"] = RuntimeError("HTTPConnectionPool(host='backend', port=8000)")
    at.chat_input[0].set_value("Why?").run()
    assert errors(at) == [client_module.NO_ANSWER]
    assert at.chat_input[0].proto.value == "Why?" and at.chat_input[0].proto.set_value
    assert at.chat_message[-1].markdown[0].value == "Why?"
    chats["fail"].clear()
    at.chat_input[0].set_value("Why?").run()
    assert not at.error and at.chat_message[-1].markdown[0].value == "Yes."


@pytest.mark.parametrize("fails", [False, True])
def test_a_question_goes_on_while_another_chat_is_open(chats, monkeypatch, fails):
    answer_now = threading.Event()
    asked = []

    def chat(self, sid, question):
        asked.append((sid, question))
        chats["saved"][sid].append({"role": "user", "content": question})  # saved at once
        assert answer_now.wait(10)
        if fails:
            raise ApiError(503, "Busy.")
        chats["saved"][sid].append({"role": "assistant", "content": "Late answer"})
        return {"answer": "Late answer"}

    class Interrupted(threading.Event):
        def wait(self, timeout=None):
            streamlit.stop()  # a click ends the run that is waiting for the answer

    monkeypatch.setattr(client_module.GlygenApiClient, "chat", chat)
    monkeypatch.setattr(pending_answer, "threading",
                        SimpleNamespace(Event=Interrupted, Thread=threading.Thread))
    at = run_app()
    at.chat_input[0].set_value("Slow one?").run()
    assert at.chat_input[0].disabled and at.chat_message[-1].markdown[0].value == "Slow one?"
    button(at, key="chat_old").click().run()
    assert at.session_state["session_id"] == "old" and not at.exception
    assert not at.chat_input[0].disabled  # another question can be asked here
    assert [m.markdown[0].value for m in at.chat_message] == ["Older", "A"]
    button(at, key="chat_new").click().run()  # back too early: still waiting
    assert at.chat_input[0].disabled and at.chat_message[-1].markdown[0].value == "Slow one?"
    assert len(at.chat_message) == 3

    pending = at.session_state["pending_answers"]["new"]
    answer_now.set()
    assert threading.Event.wait(pending.done, 10)
    at.run()
    assert asked == [("new", "Slow one?")] and not at.session_state["pending_answers"]
    last = at.chat_message[-1].markdown[0].value
    if fails:
        assert errors(at) == ["Busy."] and last == "Slow one?"
        assert at.chat_input[0].proto.value == "Slow one?"
    else:
        assert not at.error and last == "Late answer"
    assert not at.chat_input[0].disabled


def test_opening_a_chat_deleted_elsewhere(chats):
    at = run_app()
    chats["fail"]["get_messages"] = ApiError(404, "Session not found.")
    button(at, key="chat_old").click().run()
    assert errors(at) == ["This chat no longer exists."] and not at.exception
    assert "session_id" not in at.session_state


def test_delete_asks_first(chats):
    at = run_app()
    button(at, key="del_new").click().run()
    assert set(chats["saved"]) == {"new", "old"}
    button(at, "Delete").click().run()
    assert set(chats["saved"]) == {"old"} and not at.exception
    assert at.session_state["session_id"] == "old"


def test_welcome_example_fills_the_box_and_first_question_starts_a_chat(chats):
    chats["saved"].clear()
    at = run_app()
    assert any("No chats yet" in c.value for c in at.sidebar.caption)
    button(at, "What do siglecs bind?").click().run()
    assert at.chat_input[0].proto.value == "What do siglecs bind?"
    assert not chats["saved"]  # not sent yet
    at.chat_input[0].set_value("What do siglecs bind?").run()
    assert len(chats["saved"]["made"]) == 2 and len(at.chat_message) == 2
    assert not any(b.label == "What do siglecs bind?" and b.key is None for b in at.main.button)


def test_login_page_says_how_to_get_an_account(browser):
    assert any("glygen.org/contact-us" in c.value for c in run_app().caption)


def test_stored_username_is_kept_while_the_api_is_down(browser, monkeypatch):
    browser["storage"]["glyco_username"] = "alice"
    working = client_module.GlygenApiClient.login

    def down(self, *args, **kwargs):
        raise ApiError(0, client_module.NOT_REACHED)

    monkeypatch.setattr(client_module.GlygenApiClient, "login", down)
    at = run_app()
    assert at.error and not at.exception and not at.text_input
    assert browser["storage"]["glyco_username"] == "alice"
    monkeypatch.setattr(client_module.GlygenApiClient, "login", working)
    assert signed_in(at.run())


def test_api_failures_have_messages_for_visitors(monkeypatch):
    import requests

    api = client_module.GlygenApiClient("http://backend:8000")

    def answer(status, body):
        response = requests.Response()
        response.status_code, response._content = status, body
        return lambda *a, **k: response

    def refuse(*a, **k):
        raise requests.ConnectionError("HTTPConnectionPool(host='backend', port=8000)")

    def slow(*a, **k):
        raise requests.ReadTimeout("read timed out")

    for request, expected in (
        (refuse, client_module.NOT_REACHED), (slow, client_module.TIMEOUT),
        (answer(500, b'{"detail": "Traceback"}'), client_module.NO_ANSWER),
        (answer(502, b"<html>Bad gateway</html>"), client_module.NO_ANSWER),
        (answer(503, b'{"detail": "Very busy."}'), "Very busy."),
        (answer(404, b'{"detail": "Session not found."}'), "Session not found."),
    ):
        monkeypatch.setattr(client_module._http(), "request", request)
        with pytest.raises(ApiError) as caught:
            api.access_mode()
        assert caught.value.message == expected


# --- CHAT_STREAMING ---------------------------------------------------------------------------

def test_streamed_answer_is_shown_while_it_is_written(chats, monkeypatch):
    """The page shows the text so far; the finished answer then comes from the saved chat."""
    seen, finish = [], threading.Event()
    monkeypatch.setattr(client_module.GlygenApiClient, "access_mode",
                        lambda self: {"mode": "browser_history", "streaming": True})

    def chat_stream(self, sid, question, on_event):
        on_event({"type": "stage", "stage": "searching"})
        on_event({"type": "corrected_question", "corrected_question": "What are glycans?"})
        on_event({"type": "text", "text": "Sugar"})
        assert finish.wait(10)
        chats["saved"][sid] += [{"role": "user", "content": question},
                                {"role": "assistant", "content": "Sugar chains."}]
        return {"answer": "Sugar chains."}

    class OneLook(threading.Event):
        """The page looks once at the unfinished answer; then a click ends that run."""

        def wait(self, timeout=None):
            if seen:
                streamlit.stop()
            seen.append(True)
            return threading.Event.wait(self, 0.3)

    monkeypatch.setattr(client_module.GlygenApiClient, "chat_stream", chat_stream)
    monkeypatch.setattr(pending_answer, "threading",
                        SimpleNamespace(Event=OneLook, Thread=threading.Thread))
    at = run_app()
    at.chat_input[0].set_value("What?").run()
    assert [m.markdown[0].value for m in at.chat_message][-2:] == ["What?", "Sugar"]
    assert "Writing the answer..." in [m.value for m in at.markdown]
    # Shown before the answer is finished, and once.
    assert [m.value for m in at.markdown].count("**Understood as:** What **are** **glycans**?") == 1
    assert any('const target = "writing"' in e.proto.body for e in at.get("html"))
    assert at.chat_input[0].disabled

    pending = at.session_state["pending_answers"]["new"]
    finish.set()
    assert threading.Event.wait(pending.done, 10)
    at.run()
    assert [m.markdown[0].value for m in at.chat_message][-2:] == ["What?", "Sugar chains."]
    assert any('const target = "written"' in e.proto.body for e in at.get("html"))
    assert not at.chat_input[0].disabled and not at.error


def test_client_reads_a_streamed_answer(monkeypatch):
    lines = [{"type": "text", "text": "Su"}, {"type": "text", "text": "Sugar"}, {"type": "done", "answer": "Sugar."}]

    class Reply:
        status_code = 200
        __enter__ = lambda self: self
        __exit__ = lambda self, *exc: None

        def iter_lines(self, chunk_size):
            for line in lines:
                yield json.dumps(line).encode()

    monkeypatch.setattr(client_module, "_http", lambda: SimpleNamespace(request=lambda *a, **k: Reply()))
    client = client_module.GlygenApiClient()
    client.set_token("t")
    texts = []
    assert client.chat_stream("s", "q", texts.append)["answer"] == "Sugar."
    assert [event["text"] for event in texts] == ["Su", "Sugar"]
    for end, status, message in [
        ([{"type": "error", "status": 503, "detail": "Busy."}], 503, "Busy."),
        ([{"type": "error", "status": 500, "detail": "Internal"}], 500, client_module.NO_ANSWER),
        ([], 0, client_module.NOT_REACHED),
    ]:
        lines[:] = [{"type": "text", "text": "Su"}, *end]
        with pytest.raises(ApiError) as info:
            client.chat_stream("s", "q", texts.append)
        assert (info.value.status, info.value.message) == (status, message)


def test_status_follows_the_stages():
    go_on = threading.Event()

    def chat_stream(sid, question, on_event):
        for stage in ("searching", "preparing", "something new"):
            on_event({"type": "stage", "stage": stage})
            seen.append(pending_status())
        on_event({"type": "text", "text": "Sugar"})
        return {"answer": "Sugar."}

    seen, holder = [], {}

    def pending_status():
        go_on.wait(5)
        return holder["pending"].status

    client = SimpleNamespace(chat_stream=chat_stream, chat=lambda *a: {"answer": "Sugar."})
    holder["pending"] = pending = pending_answer.PendingAnswer(client, "s", "q", streaming=True)
    go_on.set()
    assert pending.done.wait(5)
    assert seen == ["Searching the book...", "Preparing the answer...", "Preparing the answer..."]
    assert pending.status == "Writing the answer..."
    normal = pending_answer.PendingAnswer(client, "s", "q")
    assert normal.done.wait(5) and normal.status == "Thinking..."


@pytest.mark.parametrize("status", [503, 429])  # failed, over the request limit
@pytest.mark.parametrize("saved_by_backend", [True, False])
def test_failed_question_is_shown_once_and_stays(chats, monkeypatch, saved_by_backend, status):
    chats["saved"]["new"].append({"id": "f1", "role": "assistant", "content": "No answer.", "failed": True})

    def chat(self, sid, question):
        chats["saved"][sid].append({"id": "q2", "role": "user", "content": question})
        if saved_by_backend:
            chats["saved"][sid].append({"id": "f2", "role": "assistant", "content": "Busy.", "failed": True})
        raise ApiError(status, "Busy.")

    monkeypatch.setattr(client_module.GlygenApiClient, "chat", chat)
    at = run_app()
    assert errors(at) == ["No answer."]
    at.chat_input[0].set_value("Why?").run()
    assert errors(at) == ["No answer.", "Busy."]
    assert [m.markdown[0].value for m in at.chat_message].count("Why?") == 1
    assert at.chat_input[0].proto.value == "Why?"
    assert errors(run_app()) == (["No answer.", "Busy."] if saved_by_backend else ["No answer."])


@pytest.mark.parametrize("mode", ["login", "browser_history"])
@pytest.mark.parametrize("ending", ["answer", "failed", "lost"])
def test_refresh_while_a_question_is_answered(browser, monkeypatch, mode, ending):
    browser["storage"]["glyco_username"] = "alice"
    browser["mode"] = mode
    question = {"id": "q", "role": "user", "content": "Slow one?"}
    chat = {"messages": [question], "pending": {"question": "Slow one?", "stage": "preparing", "text": "Half",
                                               "corrected_question": "Slower one?"}}
    monkeypatch.setattr(client_module.GlygenApiClient, "list_sessions",
                        lambda self: [{"session_id": "s1", "preview": "Slow one?"}])
    monkeypatch.setattr(client_module.GlygenApiClient, "get_messages", lambda self, sid: dict(chat))
    monkeypatch.setattr(client_module.time, "sleep", lambda seconds: threading.Event().wait(0.01))

    class Interrupted(threading.Event):
        def wait(self, timeout=None):
            streamlit.stop()

    monkeypatch.setattr(pending_answer, "threading", SimpleNamespace(Event=Interrupted, Thread=threading.Thread))
    at = run_app()  # the page after the refresh
    assert at.chat_input[0].disabled and [m.markdown[0].value for m in at.chat_message] == ["Slow one?"]
    pending = at.session_state["pending_answers"]["s1"]
    for _ in range(300):
        if pending.text:
            break
        threading.Event().wait(0.01)
    assert (pending.text, pending.status) == ("Half", "Writing the answer...")
    assert pending.corrected_question == "Slower one?"

    if ending != "lost":  # lost: the server was restarted
        chat["messages"] = [question, {"id": "a", "role": "assistant", "content": "The end", "failed": ending == "failed"}]
    chat["pending"] = None
    assert threading.Event.wait(pending.done, 10)
    at.run()
    assert not at.session_state["pending_answers"] and not at.chat_input[0].disabled and not at.exception
    if ending == "answer":
        assert at.chat_message[-1].markdown[0].value == "The end" and not errors(at)
    else:
        assert errors(at) == ["The end" if ending == "failed" else client_module.NO_ANSWER]


@pytest.mark.parametrize("case", ["answer", "ready", "lost", "never_arrived", "gone", "not_an_id"])
def test_single_chat_refresh_shows_only_a_waiting_question(browser, monkeypatch, case):
    browser["mode"] = "single_chat"
    old = [{"id": "1", "role": "user", "content": "Old?"}, {"id": "2", "role": "assistant", "content": "Old answer"}]
    new = {"id": "3", "role": "user", "content": "New?"}
    done = {"id": "4", "role": "assistant", "content": "New answer"}
    chat = {"messages": {"ready": [*old, new, done], "never_arrived": old}.get(case, [*old, new]),
            "pending": {"question": "New?", "stage": None, "text": ""} if case == "answer" else None}

    def get_messages(self, sid):
        assert sid == "s1"
        if case == "gone":
            raise ApiError(404, "Session not found.")
        return dict(chat)

    stored = {"id": "../s1" if case == "not_an_id" else "s1", "from": 2}
    real = browser_auth._storage
    monkeypatch.setattr(browser_auth, "_storage", lambda *a: {**real(*a), "waiting_chat": stored})
    monkeypatch.setattr(client_module.GlygenApiClient, "get_messages", get_messages)
    monkeypatch.setattr(client_module.time, "sleep", lambda seconds: threading.Event().wait(0.01))

    class Interrupted(threading.Event):
        def wait(self, timeout=None):
            streamlit.stop()

    monkeypatch.setattr(pending_answer, "threading", SimpleNamespace(Event=Interrupted, Thread=threading.Thread))
    at = run_app()

    def texts():
        return [m.markdown[0].value for m in at.chat_message]

    def scripts():
        return "".join(e.proto.body for e in at.get("html"))

    if case == "answer":
        assert texts() == ["New?"] and at.chat_input[0].disabled
        assert 'setItem("glyco_waiting_chat"' in scripts() and '\\"from\\": 2' in scripts()
        pending = at.session_state["pending_answers"]["s1"]
        chat.update(messages=[*old, new, done], pending=None)
        assert threading.Event.wait(pending.done, 10)
        at.run()
    expected = {"answer": ["New?", "New answer"], "ready": ["New?", "New answer"], "lost": ["New?"]}
    assert texts() == expected.get(case, []) and not at.exception
    assert errors(at) == ([client_module.NO_ANSWER] if case == "lost" else [])
    assert not at.chat_input[0].disabled
    assert 'removeItem("glyco_waiting_chat")' in scripts()  # the next refresh starts an empty chat


@pytest.mark.parametrize("choice", ["Delete", "Cancel"])
def test_delete_dialog_works_while_a_question_is_answered(chats, monkeypatch, choice):
    answer_now = threading.Event()

    def chat(self, sid, question):
        chats["saved"][sid].append({"role": "user", "content": question})
        assert answer_now.wait(10)
        return {"answer": "Late answer"}

    class Interrupted(threading.Event):
        def wait(self, timeout=None):
            waits.append(1)
            streamlit.stop()

    waits = []
    monkeypatch.setattr(client_module.GlygenApiClient, "chat", chat)
    monkeypatch.setattr(pending_answer, "threading", SimpleNamespace(Event=Interrupted, Thread=threading.Thread))
    at = run_app()
    at.chat_input[0].set_value("Slow one?").run()
    waits.clear()
    button(at, key="del_new").click().run()
    assert not waits  # the page does not wait, which would block the dialog's buttons
    assert any(m.value == "Thinking..." for m in at.markdown) and at.chat_input[0].disabled
    button(at, label=choice).click().run()
    assert not at.exception
    if choice == "Delete":
        assert "new" not in at.session_state["pending_answers"] and not waits
        assert at.session_state["session_id"] == "old" and not at.chat_input[0].disabled
    else:
        assert waits and at.chat_message[-1].markdown[0].value == "Slow one?"
    answer_now.set()


def test_corrected_question_is_one_line_with_the_corrected_words_in_bold():
    def shown(typed, corrected):
        def script(typed, corrected):
            import streamlit as st
            from app import mark_corrections

            st.text(mark_corrections(typed, corrected))

        at = AppTest.from_function(script, args=(typed, corrected)).run()
        assert not at.exception
        return at.text[-1].value

    assert shown("Is it\nin (kitin)?", "Is it\nin (chitin)?") == r"Is it in \(**chitin**\)?"
    assert shown("Is kitin like chitin?", "Is chitin like chitin?") == "Is **chitin** like chitin?"
    assert shown("which orgnism", "Which organism") == "Which **organism**"
    assert shown("Is an Nglycan", "Is an N-glycan") == r"Is an **N\-glycan**"
