"""CHAT_ACCESS_MODE and blocked access (issue #36), with an in-memory user store."""

import pytest
from fastapi import HTTPException

from api import access, auth as auth_core
from api.routes import auth, sessions
from session.owner import ChatOwner
from session.users import UserRecord

BID = "3f2b8c1e-9d4a-4e6b-8a1f-2c3d4e5f6a7b"


class FakeStore:
    users: dict = {}
    blocked: set = set()
    touched: list = []

    def register(self, username, first_name, last_name, email=None):
        self.users[username] = UserRecord("u-" + username, username, first_name, last_name, email, "t")
        return self.users[username]

    def get_by_username(self, username):
        return self.users.get(username.lower())

    def get_by_id(self, user_id):
        return next((u for u in self.users.values() if u.user_id == user_id), None)

    def touch_browser(self, browser_id, user_id=None, browser_info=None):
        self.touched.append((browser_id, user_id))

    def browser_active(self, browser_id):
        if browser_id in self.blocked:
            return False
        return True if any(b == browser_id for b, _ in self.touched) else None


@pytest.fixture
def store(monkeypatch):
    FakeStore.users = {"alice": UserRecord("u1", "alice", "Alice", "Lee", None, "t")}
    FakeStore.blocked = set()
    FakeStore.touched = []
    for module in (auth, auth_core):
        monkeypatch.setattr(module, "UserStore", FakeStore)
    return FakeStore


def code_of(call):
    with pytest.raises(HTTPException) as info:
        call()
    detail = info.value.detail
    return info.value.status_code, detail["code"] if isinstance(detail, dict) else detail


@pytest.mark.parametrize("raw,mode", [
    (None, "login"), ("login", "login"), ("0", "login"), ("1", "browser_history"),
    ("2", "single_chat"), ("widget", "single_chat"), ("3", "single_chat"), (" Browser_History ", "browser_history"), ("bogus", "login"),
])
def test_mode_values(monkeypatch, raw, mode):
    if raw is None:
        monkeypatch.delenv("CHAT_ACCESS_MODE", raising=False)
    else:
        monkeypatch.setenv("CHAT_ACCESS_MODE", raw)
    assert access.access_mode() == mode
    assert auth.mode().mode == mode
    assert auth.mode().show_history == (mode != "single_chat")
    assert auth.mode().widget == (raw in ("widget", "3"))


def test_login_mode_refuses_browser_sign_in(store, monkeypatch):
    monkeypatch.setenv("CHAT_ACCESS_MODE", "login")
    assert code_of(lambda: auth.browser_login(auth.BrowserLoginRequest(browser_id=BID))) == (
        403, "browser_access_off")


@pytest.mark.parametrize("mode", ["browser_history", "single_chat"])
def test_browser_modes_refuse_usernames(store, monkeypatch, mode):
    monkeypatch.setenv("CHAT_ACCESS_MODE", mode)
    assert code_of(lambda: auth.login(auth.LoginRequest(username="alice"))) == (403, "login_off")
    request = auth.RegisterRequest(first_name="A", last_name="B", username="bob")
    assert code_of(lambda: auth.register(request)) == (403, "login_off")


@pytest.mark.parametrize("mode", ["browser_history", "single_chat"])
def test_browser_sign_in_creates_no_user(store, monkeypatch, mode):
    monkeypatch.setenv("CHAT_ACCESS_MODE", mode)
    first = auth.browser_login(auth.BrowserLoginRequest(browser_id=BID))
    again = auth.browser_login(auth.BrowserLoginRequest(browser_id=BID.upper()))
    assert first.user.user_id is None and first.user.username is None
    assert list(store.users) == ["alice"]
    for answer in (first, again):
        token = auth_core.decode_token(answer.access_token)
        assert token["bid"] == BID and "sub" not in token
    assert store.touched == [(BID, None), (BID, None)]
    owner = auth_core.get_current_owner(_credentials(first.access_token))
    assert owner == ChatOwner(mode, browser_id=BID)
    assert auth.me(owner).user_id is None


def test_browser_sign_in_rejects_bad_ids_and_blocked_browsers(store, monkeypatch):
    monkeypatch.setenv("CHAT_ACCESS_MODE", "browser_history")
    assert code_of(lambda: auth.browser_login(auth.BrowserLoginRequest(browser_id="nope")))[0] == 400
    store.blocked.add(BID)
    status, code = code_of(lambda: auth.browser_login(auth.BrowserLoginRequest(browser_id=BID)))
    assert (status, code) == (403, "browser_blocked")


def test_tokens_do_not_work_after_the_mode_changes(store, monkeypatch):
    monkeypatch.setenv("CHAT_ACCESS_MODE", "login")
    login = auth.login(auth.LoginRequest(username="alice", browser_id=BID)).access_token
    monkeypatch.setenv("CHAT_ACCESS_MODE", "browser_history")
    browser = auth.browser_login(auth.BrowserLoginRequest(browser_id=BID)).access_token
    assert code_of(lambda: auth_core.get_current_owner(_credentials(login)))[0] == 401
    monkeypatch.setenv("CHAT_ACCESS_MODE", "login")
    assert code_of(lambda: auth_core.get_current_owner(_credentials(browser)))[0] == 401
    assert auth_core.get_current_owner(_credentials(login)).user_id == "u1"
    monkeypatch.setenv("CHAT_ACCESS_MODE", "single_chat")
    assert code_of(lambda: auth_core.get_current_owner(_credentials(browser)))[0] == 401


def test_owner_needs_a_user_or_a_browser():
    alice = UserRecord("u1", "alice", "Alice", "Lee", None, "t")
    for bad in (dict(access_mode="login", browser_id=BID), dict(access_mode="single_chat"),
                dict(access_mode="browser_history", user=alice, browser_id=BID)):
        with pytest.raises(ValueError):
            ChatOwner(**bad)


def test_login_messages(store, monkeypatch):
    monkeypatch.setenv("CHAT_ACCESS_MODE", "login")
    assert code_of(lambda: auth.login(auth.LoginRequest(username="ghost"))) == (401, "user_not_found")
    store.users["alice"].is_enabled = False
    with pytest.raises(HTTPException) as info:
        auth.login(auth.LoginRequest(username="alice"))
    assert info.value.detail["code"] == "user_disabled"
    assert "@alice" in info.value.detail["message"]
    store.users["alice"].is_enabled = True
    store.blocked.add(BID)
    assert code_of(lambda: auth.login(auth.LoginRequest(username="alice", browser_id=BID))) == (
        403, "browser_blocked")


def test_registering_checks_and_remembers_the_browser(store, monkeypatch):
    monkeypatch.setenv("CHAT_ACCESS_MODE", "login")

    def request(username, browser_id=BID):
        return auth.RegisterRequest(first_name="B", last_name="C", username=username,
                                    browser_id=browser_id)

    store.blocked.add(BID)
    assert code_of(lambda: auth.register(request("bob"))) == (403, "browser_blocked")
    assert "bob" not in store.users  # no account is left behind
    store.blocked.clear()
    token = auth.register(request("bob")).access_token
    assert store.touched == [(BID, "u-bob")]
    store.blocked.add(BID)  # blocked after registering
    assert code_of(lambda: auth_core.get_current_owner(_credentials(token))) == (403, "browser_blocked")
    assert auth.register(request("carl", "not-a-uuid")).user.username == "carl"


def _credentials(token):
    return auth_core.HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_every_request_rechecks_user_and_browser(store, monkeypatch):
    monkeypatch.setenv("CHAT_ACCESS_MODE", "login")
    token = auth.login(auth.LoginRequest(username="alice", browser_id=BID)).access_token
    assert auth_core.get_current_owner(_credentials(token)).user.username == "alice"
    store.blocked.add(BID)  # blocked after signing in
    assert code_of(lambda: auth_core.get_current_owner(_credentials(token))) == (403, "browser_blocked")
    store.blocked.clear()
    store.users["alice"].is_enabled = False  # disabled after signing in
    assert code_of(lambda: auth_core.get_current_owner(_credentials(token))) == (403, "user_disabled")


def test_blocking_a_browser_applies_to_its_next_request(store, monkeypatch):
    monkeypatch.setenv("CHAT_ACCESS_MODE", "single_chat")
    token = auth.browser_login(auth.BrowserLoginRequest(browser_id=BID)).access_token
    store.blocked.add(BID)
    assert code_of(lambda: auth_core.get_current_owner(_credentials(token))) == (403, "browser_blocked")


def test_single_chat_never_lists_past_chats(monkeypatch):
    class Store:
        def list_sessions(self, owner):
            raise AssertionError("must not be called")

    monkeypatch.setattr(sessions, "get_session_store", lambda: Store())
    monkeypatch.setenv("CHAT_ACCESS_MODE", "single_chat")
    assert sessions.list_sessions(ChatOwner("single_chat", browser_id=BID)) == []
