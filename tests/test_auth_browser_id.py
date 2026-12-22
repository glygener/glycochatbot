from api.routes import auth
from session.users import UserRecord


def test_only_uuid_browser_ids_are_valid():
    assert auth._is_uuid("3f2b8c1e-9d4a-4e6b-8a1f-2c3d4e5f6a7b")
    for bad in ("old-browser-id-123", "", "b-lx2k9-abc", None):
        assert not auth._is_uuid(bad)


def test_login_ignores_a_malformed_browser_id(monkeypatch):
    touched = []

    class FakeStore:
        def get_by_username(self, username):
            return UserRecord(user_id="u1", username=username, first_name="A", last_name="B",
                              email=None, created_at="t")

        def touch_browser(self, browser_id, user_id, browser_info=None):
            touched.append(browser_id)

        def browser_active(self, browser_id):
            return True

    monkeypatch.setattr(auth, "UserStore", FakeStore)
    monkeypatch.setattr(auth, "_auth_response", lambda user, browser_id=None: user)
    auth.login(auth.LoginRequest(username="alice", browser_id="not-a-uuid"))  # used to raise a DB error
    auth.login(auth.LoginRequest(username="alice", browser_id="3f2b8c1e-9d4a-4e6b-8a1f-2c3d4e5f6a7b"))
    assert touched == ["3f2b8c1e-9d4a-4e6b-8a1f-2c3d4e5f6a7b"]
