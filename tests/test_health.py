from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import health


def client():
    app = FastAPI()
    app.include_router(health.router)
    return TestClient(app)


def test_liveness_never_fails_even_when_dependencies_raise(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("database exploded")

    monkeypatch.setattr(health, "connect_direct", boom)
    monkeypatch.setattr(health, "_chroma_ready", lambda: False)
    health._last_check = 0.0
    c = client()
    for _ in range(3):
        response = c.get("/health")
        assert response.status_code == 200
    health._refresh_in_background()  # run the check synchronously for the assertion
    body = c.get("/health").json()
    assert body["status"] == "degraded" and body["database_ready"] is False


def test_readiness_returns_503_when_dependency_down(monkeypatch):
    monkeypatch.setattr(health, "_database_ready", lambda: True)
    monkeypatch.setattr(health, "_chroma_ready", lambda: False)
    response = client().get("/health/ready")
    assert response.status_code == 503
    assert response.json()["chroma_ready"] is False
