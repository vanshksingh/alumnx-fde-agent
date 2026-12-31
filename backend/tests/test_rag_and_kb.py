"""Tests for local KB ingestion, hybrid RAG, citations, and grounded refusal."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import get_settings
from backend.app.main import app
from backend.app.services.rag import extract_kb_chunks


def test_kb_pdf_extraction_has_pages_and_sections():
    cfg = get_settings()
    chunks = extract_kb_chunks(cfg.kb_pdf_path)
    assert len(chunks) >= 30
    pages = {c["page_number"] for c in chunks}
    assert 1 in pages and 5 in pages and 16 in pages
    sections = {c["section_title"] for c in chunks}
    assert any("programs and curriculum" in s.lower() for s in sections)
    assert any("fde talent hunt" in s.lower() for s in sections)


def test_rag_grounded_answer_and_out_of_kb_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from backend.app.database import dispose_engines

    monkeypatch.setenv("DB_PATH", str(tmp_path / "test_rag.db"))
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SECURE_COOKIES", "false")
    dispose_engines()
    with TestClient(app) as client:
        assert client.post("/api/auth/guest").status_code == 200
        # 1. Grounded KB question
        r1 = client.post(
            "/api/chat",
            json={"message": "What is the fee for the AI FDE Accelerator Standard plan and Placement Support plan?"},
        )
        assert r1.status_code == 200, r1.text
        d1 = r1.json()
        conv_id = d1["conversation_id"]
        ans1 = d1["assistant_message"]["content"]
        assert "20,060" in ans1 or "20060" in ans1
        assert "25,000" in ans1 or "25000" in ans1
        assert len(d1["assistant_message"]["citations"]) >= 1
        assert any(c["page_number"] in (5, 7) for c in d1["assistant_message"]["citations"])
        assert d1["assistant_message"]["total_tokens"] > 0
        # Deterministic routing skips the redundant categorize LLM call
        assert len(d1["assistant_message"]["stages"]) >= 2

        # 2. Multi-turn follow-up using conversation memory
        r2 = client.post(
            "/api/chat",
            json={"conversation_id": conv_id, "message": "When does that 6-week cohort start and end?"},
        )
        assert r2.status_code == 200, r2.text
        ans2 = r2.json()["assistant_message"]["content"]
        assert "18 Jan" in ans2 or "Jan 18" in ans2 or "2027" in ans2

        # 3. Out-of-KB question must refuse rather than hallucinate
        r3 = client.post(
            "/api/chat",
            json={
                "conversation_id": conv_id,
                "message": "Does Alumnx AI Labs offer a 4-year Bachelor degree in Marine Biology in Paris?",
            },
        )
        assert r3.status_code == 200, r3.text
        ans3 = r3.json()["assistant_message"]["content"].lower()
        assert (
            "don't have that information" in ans3
            or "not in the alumnx" in ans3
            or "does not" in ans3
            or "no information" in ans3
        )

        # 4. Compound query decomposition (KB + MCP job search in one turn)
        r4 = client.post(
            "/api/chat",
            json={"message": "What is the fee for the AI FDE Accelerator Standard plan, and also find React jobs?"},
        )
        assert r4.status_code == 200, r4.text
        asst4 = r4.json()["assistant_message"]
        assert "20,060" in asst4["content"] or "20060" in asst4["content"]
        assert len(asst4["citations"]) >= 1
        assert len(asst4["metadata"].get("jobs", [])) >= 1
        assert len(asst4["metadata"].get("tool_trace", [])) >= 2
