"""The limits on questions and sign-ins, and which address counts as the visitor's."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api import rate_limit, visitor
from api.auth import get_current_owner
from api.orchestrator import ChatOrchestrator
from api.routes import chat
from api.server import app
from session.owner import ChatOwner

HOME = "198.51.100.7"  # a visitor
CAMPUS = "172.31.0.20"  # a visitor on a private network, like many at a university
DOCKER = "172.30.0.1"  # a web server on the same server, as the containers see it
PROXY = "203.0.113.9"  # a web server on another computer


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(rate_limit, "counter", rate_limit.Counter())
    monkeypatch.setattr(rate_limit, "_warned", False)
    monkeypatch.setattr(visitor, "_gateway", lambda: DOCKER)
    for name in ("RATE_LIMIT_VISITOR", "RATE_LIMIT_ADDRESS", "TRUSTED_PROXIES", "INTERFACE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    return now


@pytest.fixture
def ask(clock, monkeypatch):
    """Asks as a browser from an address; the question is blank, so nothing is answered (400)."""
    client = TestClient(app, client=("172.20.0.5", 1), raise_server_exceptions=False)
    who = {}
    monkeypatch.setitem(
        app.dependency_overrides, get_current_owner, lambda: ChatOwner("single_chat", browser_id=who["id"])
    )

    def send(browser="b1", address=HOME, path="/chatbot_api/chat", question=" "):
        who["id"] = browser
        body = {"session_id": "x", "question": question}
        return client.post(path, json=body, headers={"X-Forwarded-For": address})

    return send


def accepted(answer):
    assert answer.status_code != 401
    return answer.status_code != 429


@pytest.mark.parametrize("path", ["/chatbot_api/chat", "/chatbot_api/chat/stream"])
def test_a_browser_has_ten_questions_a_minute(ask, clock, path):
    for _ in range(10):
        assert accepted(ask(path=path))
        clock[0] += 1
    answer = ask(path=path)
    assert answer.status_code == 429
    assert answer.json()["detail"] == {
        "code": "too_many_requests",
        "message": "You have asked many questions in a short time. Please try again in 50 seconds.",
    }
    assert answer.headers["retry-after"] == "50"
    assert accepted(ask("b2", path=path))  # someone else at the same address
    clock[0] += 49
    assert not accepted(ask(path=path))
    clock[0] += 1  # refused questions did not count
    assert accepted(ask(path=path))


def test_new_browser_ids_do_not_get_around_the_limit_of_the_address(ask):
    assert all(accepted(ask(f"b{n}")) for n in range(60))
    answer = ask("another")
    assert answer.status_code == 429 and "from your network" in answer.json()["detail"]["message"]
    assert accepted(ask("another", "198.51.100.8"))


def test_forged_addresses_do_not_get_around_it(ask):
    assert all(accepted(ask(f"b{n}", f"10.0.0.{n}, {HOME}, {DOCKER}")) for n in range(60))
    assert not accepted(ask("another", f"10.9.9.9, {HOME}, {DOCKER}"))


def test_visitors_on_a_private_network_are_limited_too(ask):
    assert all(accepted(ask(f"b{n}", f"10.0.0.{n}, {CAMPUS}, {DOCKER}")) for n in range(60))
    assert not accepted(ask("another", f"10.9.9.9, {CAMPUS}, {DOCKER}"))
    assert accepted(ask("another", f"172.31.0.21, {DOCKER}"))


def test_the_gateway_is_read_from_dockers_routes(tmp_path):
    routes = tmp_path / "route"
    routes.write_text(
        "Iface\tDestination\tGateway\tFlags\n"
        "eth0\t00001EAC\t00000000\t0001\n"
        "eth0\t00000000\t01001EAC\t0003\n"
    )
    read = visitor._gateway.__wrapped__
    assert read(str(routes), str(tmp_path)) == "172.30.0.1"
    assert read(str(routes), str(tmp_path / "not docker")) == ""
    assert read(str(tmp_path / "missing"), str(tmp_path)) == ""


def test_sign_ins_are_limited_per_address(clock, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ADDRESS", "2")
    token = visitor.visitor_ip.set(HOME)
    try:
        rate_limit.limit_sign_ins()
        rate_limit.limit_sign_ins()
        with pytest.raises(HTTPException) as refused:
            rate_limit.limit_sign_ins()
    finally:
        visitor.visitor_ip.reset(token)
    assert refused.value.status_code == 429 and "sign-ins" in refused.value.detail["message"]


def test_sign_in_routes_are_limited_too(clock, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ADDRESS", "1")
    client = TestClient(app, client=("172.20.0.5", 1))
    for n, path in enumerate(("login", "register", "browser")):
        codes = [client.post(f"/chatbot_api/auth/{path}", json={}, headers={"X-Forwarded-For": f"198.51.100.{n}"}).status_code
                 for _ in range(2)]
        assert codes == [422, 429], path  # {} is not a valid sign-in, so the database is not asked


@pytest.mark.parametrize("path", ["/chatbot_api/chat", "/chatbot_api/chat/stream"])
def test_a_refused_question_stays_in_the_chat(ask, monkeypatch, path):
    monkeypatch.setenv("RATE_LIMIT_VISITOR", "1")
    saved, tokens = [], []

    def add_message(session_id, **message):
        saved.append(message)
        return SimpleNamespace(id=str(len(saved)))

    store = SimpleNamespace(
        get_session=lambda sid, owner: object() if owner.browser_id != "stranger" else None,
        add_message=add_message,
        get_preferences=lambda sid: [],
        set_input_tokens=lambda message_id, count: tokens.append((message_id, count)),
    )
    orchestrator = ChatOrchestrator(store, SimpleNamespace(config=None))
    monkeypatch.setattr(chat, "get_orchestrator", lambda: orchestrator)
    ask(path=path)
    answer = ask(path=path, question=" What is mucin? ")
    assert answer.status_code == 429
    assert saved == [
        {"role": "user", "content": "What is mucin?"},
        {"role": "assistant", "content": answer.json()["detail"]["message"], "failed": True,
         "output_tokens": 0, "total_tokens": 0},
    ]
    assert tokens == [("1", 0)]
    for _ in range(30):  # a program does not fill the database
        assert ask(path=path, question="Again?").status_code == 429
    assert len(saved) == 2 * rate_limit.SAVED_PER_VISITOR
    ask("stranger", path=path)
    assert ask("stranger", path=path, question="Not my chat").status_code == 429
    assert len(saved) == 2 * rate_limit.SAVED_PER_VISITOR


def test_zero_turns_the_limits_off(ask, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_VISITOR", "0")
    monkeypatch.setenv("RATE_LIMIT_ADDRESS", "0")
    assert all(accepted(ask()) for _ in range(70))


def test_visitors_without_a_known_address_do_not_share_one_limit(ask, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ADDRESS", "2")
    assert all(accepted(ask(f"b{n}", DOCKER)) for n in range(5))


def test_old_visitors_are_forgotten(clock):
    counter = rate_limit.Counter()
    for n in range(100):
        counter.wait(("visitor", str(n)), 10)
    clock[0] += 61
    counter.wait(("visitor", "new"), 10)
    assert list(counter._times) == [("visitor", "new")]


@pytest.mark.parametrize("trusted, chain, found", [
    ("", HOME, HOME),
    ("", f"{HOME}, {DOCKER}", HOME),  # web server on the same server
    ("", f"1.2.3.4, {HOME}", HOME),  # the visitor made up the first one
    ("", f"{CAMPUS}, {DOCKER}", CAMPUS),
    ("", f"1.2.3.4, {CAMPUS}, {DOCKER}", CAMPUS),
    ("", CAMPUS, CAMPUS),  # straight to the chatbot's port
    ("", f"{HOME}, {PROXY}", PROXY),  # not known as a web server of ours
    (PROXY, f"{HOME}, {PROXY}", HOME),
    ("203.0.113.0/24, bad", f"1.2.3.4, {HOME}, {PROXY}, {DOCKER}", HOME),
    ("", f"nonsense, {DOCKER}", DOCKER),
    ("", "nonsense", None),
    ("", f"::ffff:{HOME}", HOME),
])
def test_the_visitors_address(monkeypatch, trusted, chain, found):
    monkeypatch.setenv("TRUSTED_PROXIES", trusted)
    monkeypatch.setattr(visitor, "_gateway", lambda: DOCKER)
    assert visitor._visitor(chain) == found


def test_an_ipv6_network_counts_as_one_address():
    token = visitor.visitor_ip.set("2001:db8:1:2:aaaa::1")
    try:
        assert visitor.known_address() == "2001:db8:1:2::/64"
    finally:
        visitor.visitor_ip.reset(token)
