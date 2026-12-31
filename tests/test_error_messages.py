"""Input that breaks a rule: the message, shown as it is by both interfaces, names the field."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.server import app

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/frontend/src"))
import client as streamlit_client  # noqa: E402

NAMES = {"first_name": "Ada", "last_name": "Lee"}


@pytest.mark.parametrize("path, sent, message", [
    ("login", {"username": "ab"}, "Username needs to have at least 3 characters."),
    ("login", {"username": "a" * 33}, "Username needs to have at most 32 characters."),
    ("register", {**NAMES, "username": "ab"}, "Username needs to have at least 3 characters."),
    ("register", {**NAMES, "first_name": "", "username": "ada_l"}, "First name needs to have at least 1 character."),
    ("login", {}, "Username is required."),
    ("login", {"username": 5}, "Username needs to be text."),
])
def test_errors_name_the_field(monkeypatch, path, sent, message):
    monkeypatch.delenv("INTERFACE_TOKEN", raising=False)
    monkeypatch.setenv("CHAT_ACCESS_MODE", "login")
    answer = TestClient(app).post(f"/chatbot_api/auth/{path}", json=sent)
    assert answer.status_code == 422
    detail = answer.json()["detail"]
    assert [error["msg"] for error in detail] == [message]
    assert streamlit_client._error(422, detail).message == message


def test_an_error_about_the_whole_request_stays_as_it_is(monkeypatch):
    monkeypatch.delenv("INTERFACE_TOKEN", raising=False)
    answer = TestClient(app).post("/chatbot_api/auth/login", content="{", headers={"Content-Type": "application/json"})
    assert answer.status_code == 422 and answer.json()["detail"][0]["msg"] == "JSON decode error"
