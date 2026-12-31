"""Tests for feedback differentiation, sentiment, analytics, Ollama-only failure, and secret safety."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.main import app


def test_analytics_feedback_differentiation_and_no_secret_leak(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test_analytics.db"))
    secret_mcp = get_settings().alumnx_mcp_url

    with TestClient(app) as client:
        # Health check must not leak secret URL
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["mcp_configured"] is bool(secret_mcp)
        if secret_mcp:
            assert secret_mcp not in h.text

        # First chat: left without human feedback -> must count as AI Evaluated
        r1 = client.post("/api/chat", json={"message": "Who is Vijender Pochampally?"})
        assert r1.status_code == 200
        msg1_id = r1.json()["assistant_message"]["id"]

        # Second chat: explicit human feedback -> must count as Human Provided
        r2 = client.post("/api/chat", json={"message": "What projects are covered in Week 4 of the Accelerator?"})
        assert r2.status_code == 200
        msg2_id = r2.json()["assistant_message"]["id"]

        fb = client.post(f"/api/messages/{msg2_id}/feedback", json={"feedback": "happy"})
        assert fb.status_code == 200
        assert fb.json()["message"]["human_feedback"] == "happy"

        an = client.get("/api/analytics")
        assert an.status_code == 200
        payload = an.json()
        assert payload["kpis"]["total_conversations"] == 2
        assert payload["kpis"]["total_queries"] == 2
        assert payload["kpis"]["total_tokens"] > 0
        assert payload["kpis"]["local_actual_cost_usd"] == 0.0
        assert payload["feedback_source"]["human_provided"] == 1
        assert payload["feedback_source"]["ai_evaluated"] == 1
        assert payload["sentiment_distribution"]["human_provided"]["happy"] == 1

        # Verify no secret URL leaked anywhere
        if secret_mcp:
            assert secret_mcp not in an.text
            conv_list = client.get("/api/conversations").text
            assert secret_mcp not in conv_list
            assert msg1_id != msg2_id


def test_ollama_unavailable_returns_clear_503_no_cloud_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test_down.db"))
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:19999")

    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["ollama"]["status"] == "unavailable"

        r = client.post("/api/chat", json={"message": "Hello"})
        assert r.status_code == 503
        assert "ollama" in r.json()["detail"].lower()
