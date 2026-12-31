"""INTERFACE_TOKEN: the API answers only the chatbot's own pages, in every access mode."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.server import app

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/frontend/src"))
import client as streamlit_client  # noqa: E402

TOKEN = "page-token-for-the-tests"
MODES = ["login", "browser_history", "single_chat", "widget"]
PERSON = {"username": "ada_l", "first_name": "Ada", "last_name": "Lee"}
BEFORE_SIGN_IN = [
    ("GET", "/chatbot_api/auth/mode", None),
    ("POST", "/chatbot_api/auth/login", {"username": "ada_l"}),
    ("POST", "/chatbot_api/auth/register", PERSON),
    ("POST", "/chatbot_api/auth/browser", {"browser_id": "3f2b8c1e-9d4a-4e6b-8a1f-2c3d4e5f6a7b"}),
]
AFTER_SIGN_IN = [
    ("GET", "/chatbot_api/auth/me"),
    ("GET", "/chatbot_api/sessions/list"),
    ("POST", "/chatbot_api/sessions/create"),
    ("GET", "/chatbot_api/sessions/x/messages"),
    ("DELETE", "/chatbot_api/sessions/x/delete"),
    ("POST", "/chatbot_api/chat"),
    ("POST", "/chatbot_api/chat/stream"),
]


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("INTERFACE_TOKEN", TOKEN)
    return TestClient(app)  # without "with": no startup, so no database


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("method, path, body", BEFORE_SIGN_IN)
def test_requests_before_sign_in_need_the_token(api, monkeypatch, mode, method, path, body):
    monkeypatch.setenv("CHAT_ACCESS_MODE", mode)
    for headers in ({}, bearer("wrong"), {"Authorization": f"Basic {TOKEN}"}):
        answer = api.request(method, path, json=body, headers=headers)
        assert answer.status_code == 403
        assert answer.json()["detail"]["code"] == "page_outdated"


@pytest.mark.parametrize("mode", MODES)
def test_the_page_gets_an_answer(api, monkeypatch, mode):
    monkeypatch.setenv("CHAT_ACCESS_MODE", mode)
    answer = api.get("/chatbot_api/auth/mode", headers=bearer(TOKEN))
    assert answer.status_code == 200 and answer.json()["widget"] == (mode == "widget")


@pytest.mark.parametrize("method, path", AFTER_SIGN_IN)
def test_the_token_of_the_page_does_not_replace_signing_in(api, method, path):
    body = {"session_id": "x", "question": "What is a lectin?"} if "chat" in path else None
    for headers in ({}, bearer(TOKEN)):
        assert api.request(method, path, json=body, headers=headers).status_code == 401


def test_health_needs_no_token(api):
    assert api.get("/health").status_code == 200


def test_without_a_setting_nothing_is_asked_for(monkeypatch):
    monkeypatch.setenv("INTERFACE_TOKEN", " ")
    assert TestClient(app).get("/chatbot_api/auth/mode").status_code == 200


def test_streamlit_sends_it_until_the_visitor_has_a_token(monkeypatch):
    client = streamlit_client.GlygenApiClient(forwarded_for="192.0.2.1")
    monkeypatch.delenv("INTERFACE_TOKEN", raising=False)
    assert client._headers() == {"X-Forwarded-For": "192.0.2.1"}
    monkeypatch.setenv("INTERFACE_TOKEN", TOKEN)
    assert client._headers() == {"X-Forwarded-For": "192.0.2.1"} | bearer(TOKEN)
    client.set_token("visitor")
    assert client._headers(auth=True)["Authorization"] == "Bearer visitor"
    assert client._headers()["Authorization"] == f"Bearer {TOKEN}"
