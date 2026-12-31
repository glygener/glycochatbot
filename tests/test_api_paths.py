"""The addresses of the API: one purpose each, and what stays inside the server."""

import re
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from api.server import app

ROOT = Path(__file__).resolve().parents[1]
REACT = ROOT / "apps/frontend_react"
sys.path.insert(0, str(ROOT / "apps/frontend/src"))
import client as streamlit_client  # noqa: E402

READING = ["/auth/mode", "/auth/me", "/sessions/list", "/sessions/messages/{session_id}"]
CHANGING = ["/auth/login", "/auth/register", "/auth/browser", "/sessions/create", "/chat", "/chat/stream"]


def methods() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path, operations in app.openapi()["paths"].items():
        found[path] = {method.upper() for method in operations}
    return found


def test_each_address_has_one_purpose():
    api = {path: how for path, how in methods().items() if path.startswith("/chatbot_api")}
    expected = {f"/chatbot_api{path}": {"GET", "POST"} for path in READING}
    expected |= {f"/chatbot_api{path}": {"POST"} for path in CHANGING}
    expected["/chatbot_api/sessions/delete/{session_id}"] = {"DELETE", "POST"}
    assert api == expected
    assert set(methods()) - set(api) == {"/", "/health", "/health/ready", "/status"}
    assert not [path for path in api if "}/" in path]  # an id is always the last part


def test_both_methods_give_the_same_answer(monkeypatch):
    monkeypatch.setenv("INTERFACE_TOKEN", "")
    client = TestClient(app)
    first, second = client.get("/chatbot_api/auth/mode"), client.post("/chatbot_api/auth/mode")
    assert first.status_code == second.status_code == 200 and first.json() == second.json()


@pytest.mark.parametrize("path", ["/chatbot_api/status", "/chatbot_api/health"])
def test_internal_addresses_are_not_under_the_path_that_nginx_passes_on(path):
    assert TestClient(app).get(path).status_code == 404


def in_backend(method: str, path: str) -> bool:
    return any(
        method in how and re.fullmatch(re.sub(r"\{\w+\}", "[^/]+", known), path)
        for known, how in methods().items()
    )


def test_streamlit_uses_addresses_that_exist(monkeypatch):
    sent = []

    def call(method, url, **kwargs):
        sent.append((method, url.removeprefix("http://backend")))
        reply = SimpleNamespace(json=dict, iter_lines=lambda **_: [b'{"type": "done"}'])
        return nullcontext(reply) if kwargs.get("stream") else reply

    monkeypatch.setattr(streamlit_client, "_call", call)
    api = streamlit_client.GlygenApiClient("http://backend")
    api.set_token("visitor")
    api.access_mode()
    api.login("ada_l")
    api.register(username="ada_l", first_name="Ada", last_name="Lee")
    api.browser_login("b")
    api.me()
    api.create_session()
    api.list_sessions()
    api.get_messages("x")
    api.delete_session("x")
    api.chat("x", "q")
    api.chat_stream("x", "q", lambda event: None)
    assert len(sent) == len(set(sent)) == 11
    assert [request for request in sent if not in_backend(*request)] == []


def test_react_uses_addresses_that_exist():
    code = (REACT / "src/data/chatbotApi.js").read_text()
    requests = re.findall(r'(?:method: "(\w+)", )?url: ["`](/[^"`]+)["`]', code)
    sent = {((method or "get").upper(), re.sub(r"\$\{\w+\}", "x", path)) for method, path in requests}
    sent |= {("POST", path) for path in re.findall(r'"(/chat(?:/stream)?)"', code)}
    assert len(sent) == 10
    assert [(m, p) for m, p in sent if not in_backend(m, f"/chatbot_api{p}")] == []
    assert "${APP_PATH}chatbot_api`" in (REACT / "src/envVariables.js").read_text()


def test_nginx_passes_on_only_the_api():
    config = (REACT / "nginx/default.conf.template").read_text()
    passed_on = [part.split("{")[0].strip() for part in config.split("location ")[1:] if "proxy_pass" in part]
    assert passed_on == ["^~ /chatbot_api/"]
