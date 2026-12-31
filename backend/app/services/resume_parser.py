"""Local resume file extraction (.pdf, .docx, .doc) and Ollama structuring."""

from __future__ import annotations

import re
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document

from ..config import Settings, estimate_cost_usd, get_settings
from ..db import log_token_usage
from .ollama_client import OllamaClient

ALLOWED_RESUME_EXTENSIONS = {".pdf", ".docx", ".doc"}


def extract_text_from_resume_file(file_path: Path) -> str:
    """Extract plain text locally from PDF, DOCX, or DOC resume files."""
    ext = file_path.suffix.lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        raise ValueError(f"Unsupported resume format '{ext}'. Please upload PDF (.pdf) or Word (.docx, .doc).")

    if ext == ".pdf":
        doc = pymupdf.open(str(file_path))
        try:
            pages = [page.get_text("text").strip() for page in doc]
            text = "\n\n".join(p for p in pages if p)
        finally:
            doc.close()
        return text.strip()

    if ext == ".docx":
        doc = Document(str(file_path))
        parts: list[str] = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts).strip()

    # Legacy binary .doc support via macOS textutil (with safe binary string fallback)
    try:
        proc = subprocess.run(
            ["/usr/bin/textutil", "-convert", "txt", "-stdout", str(file_path)],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        if proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass

    raw = file_path.read_bytes()
    ascii_chunks = re.findall(rb"[A-Za-z0-9 ,.;:()/\-+\n]{5,}", raw)
    return "\n".join(chunk.decode("ascii", errors="ignore") for chunk in ascii_chunks).strip()


async def analyze_resume_with_ollama(
    conn: sqlite3.Connection,
    ollama: OllamaClient,
    *,
    conversation_id: str,
    message_id: str,
    resume_text: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Use local Ollama qwen3.5:4b to structure skills, experience, and qualifications."""
    cfg = settings or get_settings()
    clipped = resume_text[:9000]

    prompt = [
        {
            "role": "system",
            "content": (
                "You are an expert technical recruiter extracting structured data from a resume. "
                "Return ONLY valid JSON with these exact keys:\n"
                '{"candidate_name": string, "experience_years": number, '
                '"experience_level": "fresher"|"early_career"|"mid_level"|"senior", '
                '"skills": [string], "target_roles": [string], "education": [string], '
                '"location": string, "summary": string}\n'
                "Rules: list concrete technical skills (max 20), 2-4 concise target job titles in target_roles "
                "(e.g. 'AI Engineer', 'Backend Engineer'), and a crisp 2-sentence summary. Never invent facts not in the resume."
            ),
        },
        {"role": "user", "content": f"RESUME TEXT:\n{clipped}"},
    ]

    res = await ollama.chat(prompt, temperature=0.1, json_format=True)
    cost = estimate_cost_usd(res.input_tokens, res.output_tokens, model=res.model, settings=cfg)
    log_token_usage(
        conn,
        conversation_id=conversation_id,
        message_id=message_id,
        stage="resume_extract",
        model=res.model,
        input_tokens=res.input_tokens,
        output_tokens=res.output_tokens,
        estimated_cost_usd=cost,
        duration_ms=res.duration_ms,
    )

    parsed = OllamaClient.parse_json_content(res.content)
    skills = [str(s).strip() for s in (parsed.get("skills") or []) if str(s).strip()]
    roles = [str(r).strip() for r in (parsed.get("target_roles") or []) if str(r).strip()]
    education = [str(e).strip() for e in (parsed.get("education") or []) if str(e).strip()]

    try:
        exp_years = float(parsed.get("experience_years") or 0)
    except (TypeError, ValueError):
        exp_years = 0.0

    # Deterministic regex fallback if LLM returned 0 despite explicit years in text
    if exp_years == 0.0:
        m_exp = re.search(r"(\d+(?:\.\d+)?)\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:experience|exp)?", resume_text, re.IGNORECASE)
        if m_exp:
            try:
                exp_years = float(m_exp.group(1))
            except ValueError:
                pass

    level = str(parsed.get("experience_level") or "").strip().lower()
    if level not in {"fresher", "early_career", "mid_level", "senior"}:
        if exp_years <= 0.5:
            level = "fresher"
        elif exp_years <= 3:
            level = "early_career"
        elif exp_years <= 7:
            level = "mid_level"
        else:
            level = "senior"

    return {
        "candidate_name": str(parsed.get("candidate_name") or "Candidate").strip(),
        "experience_years": exp_years,
        "experience_level": level,
        "skills": skills[:20],
        "target_roles": roles[:4] or ["AI Engineer"],
        "education": education[:5],
        "location": str(parsed.get("location") or "").strip(),
        "summary": str(parsed.get("summary") or "Candidate resume analyzed locally.").strip(),
        "input_tokens": res.input_tokens,
        "output_tokens": res.output_tokens,
        "estimated_cost_usd": cost,
    }
