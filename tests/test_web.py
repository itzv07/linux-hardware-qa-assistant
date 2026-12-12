"""Tests for the FastAPI web UI endpoints."""

from fastapi.testclient import TestClient

from hw_assistant.web import app


def test_web_ui_and_api_flow():
    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200
    assert "hw-ask" in home.text

    status = client.get("/api/status").json()
    assert "tools" in status
    assert len(status["tools"]) == 6

    snap = client.get("/api/snapshot").json()
    assert "cpu" in snap and "memory" in snap and "storage" in snap and "gpu" in snap

    ask = client.post("/api/ask", json={"query": "Is my SSD NVMe?"})
    assert ask.status_code == 200
    assert "NVMe" in ask.json()["answer"]

    prov = client.post("/api/provider", json={"provider": "deterministic"})
    assert prov.status_code == 200
    assert prov.json()["provider"] == "deterministic"

    cleared = client.post("/api/clear")
    assert cleared.status_code == 200
