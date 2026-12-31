"""Tests for resume extraction (.pdf/.docx), MCP security guard, ranking, and E2E flow."""

from __future__ import annotations

from pathlib import Path

import docx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services.mcp_jobs import McpJobsClient, compute_heuristic_fit, parse_mcp_jobs_text
from backend.app.services.resume_parser import extract_text_from_resume_file


def _make_sample_pdf(path: Path, text: str) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), text)
    doc.save(str(path))
    doc.close()


def _make_sample_docx(path: Path, lines: list[str]) -> None:
    d = docx.Document()
    for line in lines:
        d.add_paragraph(line)
    d.save(str(path))


def test_local_resume_extraction_pdf_and_docx(tmp_path: Path):
    pdf_path = tmp_path / "synthetic_resume.pdf"
    _make_sample_pdf(
        pdf_path,
        "Aarav Sharma\nAI Engineer with 2 years experience in Python, FastAPI, LangGraph, RAG, and React.",
    )
    pdf_text = extract_text_from_resume_file(pdf_path)
    assert "Aarav Sharma" in pdf_text
    assert "FastAPI" in pdf_text

    docx_path = tmp_path / "synthetic_resume.docx"
    _make_sample_docx(
        docx_path,
        [
            "Priya Nair",
            "Software Engineer | 3 years experience",
            "Skills: Python, TypeScript, React, Docker, Vector Databases, MCP",
        ],
    )
    docx_text = extract_text_from_resume_file(docx_path)
    assert "Priya Nair" in docx_text
    assert "Vector Databases" in docx_text


@pytest.mark.asyncio
async def test_mcp_post_job_is_strictly_blocked():
    client = McpJobsClient()
    with pytest.raises(PermissionError):
        await client.call_tool("post_job", {"jobTitle": "Blocked Test"})


def test_mcp_parser_and_heuristic_ranking():
    sample_output = """Here are jobs matching your resume's skills and experience:

1. **AI Engineer** at Orison InfoSystem
   Experience: 2-5 yrs | Location: India | Skills: Python, Machine Learning, LLM APIs, Rag, Vector Databases
   Apply: https://alumnx.com/jobs/57937cd2

2. **AI Architect / AI Lead**
   Mode: hybrid | Location: Bengaluru, India | Experience: 12+ yrs
   Apply: https://alumnx.com/jobs/19156a00
"""
    parsed = parse_mcp_jobs_text(sample_output, "search_jobs_by_resume")
    assert len(parsed) == 2
    assert parsed[0]["company"] == "Orison InfoSystem"
    assert parsed[0]["apply_url"] == "https://alumnx.com/jobs/57937cd2"

    profile = {
        "experience_years": 2.5,
        "skills": ["Python", "LLM APIs", "RAG", "Vector Databases", "FastAPI"],
        "target_roles": ["AI Engineer"],
        "summary": "2.5 years building Python RAG and LLM applications.",
    }
    fit_1 = compute_heuristic_fit(parsed[0], profile)
    fit_2 = compute_heuristic_fit(parsed[1], profile)
    assert fit_1["heuristic_score"] > fit_2["heuristic_score"]
    assert "Python" in fit_1["matched_skills"]


def test_resume_upload_end_to_end_with_live_mcp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from backend.app.database import dispose_engines

    monkeypatch.setenv("DB_PATH", str(tmp_path / "test_resume.db"))
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SECURE_COOKIES", "false")
    dispose_engines()

    resume_file = tmp_path / "fde_candidate.docx"
    _make_sample_docx(
        resume_file,
        [
            "Rohan Verma - AI & Full Stack Engineer",
            "Experience: 2 years building Python, FastAPI, React, TypeScript, RAG, LangChain, and MCP agents.",
            "Education: B.Tech Computer Science",
            "Location: Hyderabad, India",
            "Projects: Built a WhatsApp RAG chatbot with Ollama and vector search.",
        ],
    )

    with TestClient(app) as client:
        assert client.post("/api/auth/guest").status_code == 200
        c_resp = client.post("/api/conversations", json={"title": "Resume Test"})
        assert c_resp.status_code == 200
        conv_id = c_resp.json()["conversation"]["id"]

        with open(resume_file, "rb") as fh:
            u_resp = client.post(
                f"/api/conversations/{conv_id}/resume",
                files={"file": ("fde_candidate.docx", fh, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
        assert u_resp.status_code == 200, u_resp.text
        data = u_resp.json()
        asst = data["assistant_message"]
        assert asst["message_type"] == "job_recommendations"
        jobs = asst["metadata"]["jobs"]
        assert len(jobs) >= 1
        for j in jobs:
            assert j["apply_url"].startswith("https://alumnx.com/jobs/")
            assert 1 <= j["fit_score"] <= 99
            assert len(j["strengths"]) >= 1
            assert len(j["missing_qualifications"]) >= 1
        assert asst["total_tokens"] > 0
