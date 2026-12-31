"""Local Knowledge Base ingestion, hybrid vector+lexical retrieval, and grounded RAG."""

from __future__ import annotations

import re
import sqlite3
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf
import numpy as np

from ..config import Settings, estimate_cost_usd, get_settings
from ..db import db_session, log_token_usage, utc_now_iso
from .ollama_client import OllamaClient

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "and", "or",
    "what", "which", "who", "whom", "when", "where", "why", "how", "does",
    "do", "did", "can", "could", "would", "should", "will", "about", "me",
    "tell", "please", "i", "you", "your", "my", "their", "this", "that", "it",
}

GREETING_PATTERNS = re.compile(
    r"^\s*(hi|hello|hey|hii+|good\s+(morning|afternoon|evening)|namaste|thanks|thank\s+you)\b[!.\s]*$",
    re.IGNORECASE,
)


@dataclass
class RetrievedChunk:
    chunk_id: int
    page_number: int
    section_title: str
    chunk_index: int
    content: str
    vector_score: float
    lexical_score: float
    hybrid_score: float


# Bounded LRU cache for query embeddings (key: (embed_model, normalized_query))
_QUERY_EMBED_CACHE: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
_MAX_EMBED_CACHE = 128


def _get_cached_query_embedding(model: str, query: str) -> list[float] | None:
    key = (model, query.strip().lower())
    vec = _QUERY_EMBED_CACHE.get(key)
    if vec is not None:
        _QUERY_EMBED_CACHE.move_to_end(key)
    return vec


def _set_cached_query_embedding(model: str, query: str, vec: list[float]) -> None:
    key = (model, query.strip().lower())
    _QUERY_EMBED_CACHE[key] = vec
    _QUERY_EMBED_CACHE.move_to_end(key)
    while len(_QUERY_EMBED_CACHE) > _MAX_EMBED_CACHE:
        _QUERY_EMBED_CACHE.popitem(last=False)


def _clean_page_text(raw: str) -> str:
    """Normalize PDF page text and remove repeating header/footer boilerplate."""
    lines = []
    for line in raw.splitlines():
        s = re.sub(r"[\u200b\u00a0\s]+", " ", line).strip()
        if not s:
            continue
        if s.lower().startswith("alumnx ai labs company and program overview"):
            continue
        if re.match(r"^alumnx\.com\s*·\s*support@alumnx\.com", s, re.IGNORECASE):
            continue
        lines.append(s)
    return "\n".join(lines)


def _detect_section_title(page_text: str, current_section: str) -> str:
    """Detect numbered section headings such as '3. Our programs and curriculum'."""
    for line in page_text.splitlines()[:10]:
        cleaned = re.sub(r"\s+", " ", line).strip()
        if re.match(r"^(\d+(?:\.\d+)?)\.?\s+[A-Z][A-Za-z0-9 &,\-–/]+$", cleaned) and len(cleaned) < 80:
            return cleaned
    return current_section


def _word_safe_tail(text: str, target_chars: int) -> str:
    """Return a clean word-boundary suffix of up to target_chars."""
    if len(text) <= target_chars:
        return text
    snippet = text[-target_chars:]
    first_space = snippet.find(" ")
    return snippet[first_space + 1 :].strip() if first_space != -1 else snippet.strip()


def _chunk_text(text: str, max_chars: int = 800, overlap_chars: int = 120) -> list[str]:
    """Split page text into overlapping semantic chunks at word boundaries."""
    if len(text) <= max_chars:
        return [text] if text.strip() else []

    paragraphs = [p.strip() for p in re.split(r"\n{1,2}", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        if len(buf) + len(para) + 1 <= max_chars:
            buf = f"{buf}\n{para}".strip() if buf else para
        else:
            if buf:
                chunks.append(buf)
                tail = _word_safe_tail(buf, overlap_chars)
                buf = f"{tail}\n{para}".strip() if len(para) + len(tail) + 1 <= max_chars else para
            else:
                words = para.split()
                cur = ""
                for w in words:
                    if len(cur) + len(w) + 1 <= max_chars:
                        cur = f"{cur} {w}".strip()
                    else:
                        if cur:
                            chunks.append(cur)
                        cur = f"{_word_safe_tail(cur, overlap_chars)} {w}".strip()
                buf = cur
    if buf:
        chunks.append(buf)
    return chunks


def extract_kb_chunks(pdf_path: Path) -> list[dict[str, Any]]:
    """Extract page-annotated chunks from the Alumnx AI Labs Overview PDF."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Knowledge base PDF not found: {pdf_path}")

    doc = pymupdf.open(str(pdf_path))
    records: list[dict[str, Any]] = []
    current_section = "Overview"

    try:
        for page_idx in range(len(doc)):
            page_num = page_idx + 1
            raw_text = doc[page_idx].get_text("text")
            cleaned = _clean_page_text(raw_text)
            if not cleaned:
                continue
            current_section = _detect_section_title(cleaned, current_section)
            for c_idx, chunk in enumerate(_chunk_text(cleaned)):
                records.append(
                    {
                        "source_file": pdf_path.name,
                        "page_number": page_num,
                        "section_title": current_section,
                        "chunk_index": c_idx,
                        "content": chunk,
                    }
                )
    finally:
        doc.close()

    return records


async def ensure_kb_indexed(
    ollama: OllamaClient,
    settings: Settings | None = None,
    force: bool = False,
) -> int:
    """Ensure the Knowledge Base PDF is chunked, embedded locally, and stored in SQLite."""
    cfg = settings or get_settings()
    with db_session(cfg.db_path) as conn:
        existing = conn.execute("SELECT COUNT(*) AS c FROM kb_chunks").fetchone()["c"]
        if existing > 0 and not force:
            return int(existing)

    chunks = extract_kb_chunks(cfg.kb_pdf_path)
    if not chunks:
        return 0

    # Embed in small batches so context limits are respected cleanly
    texts = [f"Page {c['page_number']} | {c['section_title']}\n{c['content']}" for c in chunks]
    all_embeddings: list[list[float]] = []
    batch_size = 16
    for i in range(0, len(texts), batch_size):
        res = await ollama.embed(texts[i : i + batch_size])
        all_embeddings.extend(res.embeddings)

    now = utc_now_iso()
    with db_session(cfg.db_path) as conn:
        if force:
            conn.execute("DELETE FROM kb_chunks")
        for chunk, emb in zip(chunks, all_embeddings):
            arr = np.asarray(emb, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            if norm > 0:
                arr = arr / norm
            conn.execute(
                """
                INSERT INTO kb_chunks (
                    source_file, page_number, section_title, chunk_index,
                    content, embedding, embedding_dim, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk["source_file"],
                    chunk["page_number"],
                    chunk["section_title"],
                    chunk["chunk_index"],
                    chunk["content"],
                    arr.tobytes(),
                    len(arr),
                    now,
                ),
            )
    return len(chunks)


def _tokenize_keywords(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9₹]+", text.lower())
    return {t for t in tokens if len(t) > 1 and t not in STOPWORDS}


async def retrieve_kb_chunks(
    conn: sqlite3.Connection,
    ollama: OllamaClient,
    query: str,
    *,
    conversation_id: str,
    message_id: str | None = None,
    top_k: int = 5,
    settings: Settings | None = None,
) -> tuple[list[RetrievedChunk], int, float, int]:
    """Retrieve top-k relevant KB chunks using hybrid vector cosine + lexical overlap."""
    cfg = settings or get_settings()
    rows = conn.execute(
        "SELECT id, page_number, section_title, chunk_index, content, embedding, embedding_dim FROM kb_chunks"
    ).fetchall()
    if not rows:
        return [], 0, 0.0, 0

    cached_vec = _get_cached_query_embedding(cfg.ollama_embed_model, query)
    if cached_vec is not None:
        q_vec = np.asarray(cached_vec, dtype=np.float32)
        embed_in_tokens = 0
        embed_cost = 0.0
        embed_dur = 0
    else:
        embed_res = await ollama.embed([query])
        q_vec = np.asarray(embed_res.embeddings[0], dtype=np.float32)
        _set_cached_query_embedding(cfg.ollama_embed_model, query, embed_res.embeddings[0])
        embed_in_tokens = embed_res.input_tokens
        embed_cost = estimate_cost_usd(
            embed_res.input_tokens, 0, is_embedding=True, model=embed_res.model, settings=cfg
        )
        embed_dur = embed_res.duration_ms
        log_token_usage(
            conn,
            conversation_id=conversation_id,
            message_id=message_id,
            stage="rag_embed",
            model=embed_res.model,
            input_tokens=embed_res.input_tokens,
            output_tokens=0,
            estimated_cost_usd=embed_cost,
            duration_ms=embed_dur,
        )

    q_norm = float(np.linalg.norm(q_vec))
    if q_norm > 0:
        q_vec = q_vec / q_norm

    q_terms = _tokenize_keywords(query)
    scored: list[RetrievedChunk] = []

    for r in rows:
        vec = np.frombuffer(r["embedding"], dtype=np.float32)
        if len(vec) != len(q_vec):
            continue
        vec_score = float(np.dot(q_vec, vec))
        doc_terms = _tokenize_keywords(f"{r['section_title']} {r['content']}")
        if q_terms:
            overlap = len(q_terms & doc_terms)
            lex_score = min(1.0, overlap / max(1, min(len(q_terms), 5)))
        else:
            lex_score = 0.0
        hybrid = 0.72 * max(0.0, vec_score) + 0.28 * lex_score
        scored.append(
            RetrievedChunk(
                chunk_id=r["id"],
                page_number=r["page_number"],
                section_title=r["section_title"],
                chunk_index=r["chunk_index"],
                content=r["content"],
                vector_score=round(vec_score, 4),
                lexical_score=round(lex_score, 4),
                hybrid_score=round(hybrid, 4),
            )
        )

    scored.sort(key=lambda c: c.hybrid_score, reverse=True)
    return scored[:top_k], embed_in_tokens, embed_cost, embed_dur


KB_DOMAIN_TERMS = {
    "alumnx", "vijender", "pochampally", "fde", "accelerator", "mentorship",
    "cohort", "talent", "hunt", "orchard", "agrigpt", "tradl", "epams", "epam",
    "fee", "fees", "gst", "curriculum", "syllabus", "program", "programs",
    "course", "courses", "placement", "referral", "workshop", "kondapur",
    "hyderabad", "langchain", "langgraph", "rag", "mcp", "capacitor", "drone",
    "vet", "pet", "algorithmic", "trading", "deepanshu", "sravan", "sowjanya",
    "vamsi", "vishal", "ramu", "saathvik", "certificate", "internship",
}


def _has_kb_domain_signal(text: str) -> bool:
    tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
    return bool(tokens & KB_DOMAIN_TERMS)


def _build_retrieval_query(user_message: str, history: list[dict[str, str]]) -> str:
    """Enrich short follow-ups and domain synonyms for higher-recall retrieval."""
    q = user_message.strip()
    low = q.lower()
    expansions: list[str] = []
    if "cohort" in low or "start" in low or "batch" in low:
        expansions.append("6-week program 18 Jan 26 Feb 2027 schedule")
    if "saturday" in low or "weekend" in low or "capstone" in low:
        expansions.append("Saturday AI Orchard Agent hands-on project Demo day")
    if "fee" in low or "cost" in low or "price" in low or "plan" in low:
        expansions.append("Standard Placement Support Mentorship GST 20,060 25,000 1,25,000")

    words = q.split()
    if len(words) <= 7 and history:
        recent_user = [m["content"] for m in history[-4:] if m["role"] == "user"]
        if recent_user:
            q = f"{recent_user[-1]} | Follow-up: {q}"

    if expansions:
        q = f"{q} | {' '.join(expansions)}"
    return q


async def answer_with_rag(
    conn: sqlite3.Connection,
    ollama: OllamaClient,
    *,
    conversation_id: str,
    message_id: str,
    user_message: str,
    history: list[dict[str, str]],
    resume_context: dict[str, Any] | None = None,
    jobs_context: list[dict[str, Any]] | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Generate a grounded, citation-backed answer using local KB + conversation memory."""
    cfg = settings or get_settings()

    if GREETING_PATTERNS.match(user_message):
        reply_prompt = [
            {
                "role": "system",
                "content": (
                    "You are the Alumnx AI Labs Assistant on WhatsApp. Reply briefly and warmly in 2-3 sentences. "
                    "Mention you can answer questions about Alumnx AI Labs programs, fees, curriculum, founder Vijender Pochampally, "
                    "success stories, or FDE Talent Hunt, AND analyze uploaded resumes (PDF/Word) to recommend matching Alumnx jobs."
                ),
            },
            {"role": "user", "content": user_message},
        ]
        chat_res = await ollama.chat(reply_prompt, temperature=0.3)
        gen_cost = estimate_cost_usd(
            chat_res.input_tokens, chat_res.output_tokens, model=chat_res.model, settings=cfg
        )
        log_token_usage(
            conn,
            conversation_id=conversation_id,
            message_id=message_id,
            stage="rag_answer",
            model=chat_res.model,
            input_tokens=chat_res.input_tokens,
            output_tokens=chat_res.output_tokens,
            estimated_cost_usd=gen_cost,
            duration_ms=chat_res.duration_ms,
        )
        return {
            "answer": chat_res.content,
            "citations": [],
            "grounded": True,
            "input_tokens": chat_res.input_tokens,
            "output_tokens": chat_res.output_tokens,
            "estimated_cost_usd": gen_cost,
        }

    retrieval_query = _build_retrieval_query(user_message, history)
    chunks, embed_in_tok, embed_cost, _ = await retrieve_kb_chunks(
        conn,
        ollama,
        retrieval_query,
        conversation_id=conversation_id,
        message_id=message_id,
        top_k=7,
        settings=cfg,
    )

    max_score = max((c.hybrid_score for c in chunks), default=0.0)
    has_domain_signal = _has_kb_domain_signal(retrieval_query) or bool(resume_context)
    if (not chunks or max_score < 0.28) and not has_domain_signal:
        return {
            "answer": (
                "I don't have that information right now. "
                "I can help with Alumnx AI Labs programs, fees, curriculum, founder Vijender Pochampally, "
                "alumni success stories, the FDE Talent Hunt, or analyzing your resume for Alumnx Jobs."
            ),
            "citations": [],
            "grounded": False,
            "input_tokens": embed_in_tok,
            "output_tokens": 0,
            "estimated_cost_usd": round(embed_cost, 6),
        }

    # Order selected chunks deterministically by document position for stable prompt prefixes
    ordered_chunks = sorted(chunks, key=lambda c: (c.page_number, c.chunk_index))
    context_blocks = []
    for idx, ch in enumerate(ordered_chunks, start=1):
        context_blocks.append(
            f"[Source {idx} | Page {ch.page_number} | {ch.section_title} | score={ch.hybrid_score}]\n{ch.content}"
        )
    kb_context = "\n\n---\n\n".join(context_blocks) if context_blocks else "(No Knowledge Base chunks found.)"

    extra_context_parts = []
    if resume_context:
        extra_context_parts.append(
            "CANDIDATE RESUME PROFILE (uploaded earlier in this chat):\n"
            f"- Skills: {', '.join(resume_context.get('skills', []))}\n"
            f"- Experience Years: {resume_context.get('experience_years', 'Unknown')}\n"
            f"- Roles/Titles: {', '.join(resume_context.get('target_roles', []))}\n"
            f"- Summary: {resume_context.get('summary', '')}"
        )
    if jobs_context:
        job_lines = [
            f"- {j.get('title')} ({j.get('company') or 'Alumnx Portal'}) | Score {j.get('fit_score')}% | "
            f"Strengths: {', '.join(j.get('strengths', [])[:3])} | Gaps: {', '.join(j.get('missing_qualifications', [])[:3])} | Link: {j.get('apply_url')}"
            for j in jobs_context[:5]
        ]
        extra_context_parts.append("RECOMMENDED ALUMNX JOBS IN THIS SESSION:\n" + "\n".join(job_lines))

    extra_context = "\n\n".join(extra_context_parts)

    system_prompt = (
        "You are the official Alumnx AI Labs WhatsApp Assistant.\n"
        "TONE & GROUNDING RULES:\n"
        "1. Speak naturally and directly as Alumnx AI Labs ('we', 'our programs'). NEVER use meta-phrases like "
        "'the knowledge base', 'Based on our knowledge base', 'According to the knowledge base', 'In the provided excerpts', or 'From the document'.\n"
        "2. Answer ONLY using the Alumnx AI Labs reference facts below (and the candidate's uploaded resume/job context in this conversation if relevant).\n"
        "3. NEVER invent fees, dates, people, courses, links, or facts not present in the reference facts.\n"
        "4. If the answer is NOT in the reference facts (or resume/job context), explicitly say: "
        "\"I don't have that information right now.\" and briefly mention what Alumnx topics you can help with.\n"
        "5. Keep formatting clean and conversational for WhatsApp chat (short paragraphs and bullet points where helpful)."
    )

    messages_payload: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    # Include recent conversation turns for multi-turn memory
    for turn in history[-6:]:
        if turn["role"] in ("user", "assistant"):
            messages_payload.append({"role": turn["role"], "content": turn["content"][:1500]})

    user_augmented = (
        f"KNOWLEDGE BASE EXCERPTS:\n{kb_context}\n\n"
        + (f"{extra_context}\n\n" if extra_context else "")
        + f"USER QUESTION:\n{user_message}"
    )
    messages_payload.append({"role": "user", "content": user_augmented})

    chat_res = await ollama.chat(messages_payload, temperature=0.15)
    gen_cost = estimate_cost_usd(
        chat_res.input_tokens, chat_res.output_tokens, model=chat_res.model, settings=cfg
    )
    log_token_usage(
        conn,
        conversation_id=conversation_id,
        message_id=message_id,
        stage="rag_answer",
        model=chat_res.model,
        input_tokens=chat_res.input_tokens,
        output_tokens=chat_res.output_tokens,
        estimated_cost_usd=gen_cost,
        duration_ms=chat_res.duration_ms,
    )

    answer_text = chat_res.content
    ans_lower = answer_text.lower()
    refused = any(
        phrase in ans_lower
        for phrase in (
            "don't have that information",
            "do not have that information",
            "don't have details on that",
            "not in the alumnx ai labs knowledge base",
            "does not contain",
            "does not mention",
            "not mentioned in the",
            "no information about",
        )
    )

    citations = []
    if not refused:
        seen_pages: set[int] = set()
        for ch in chunks:
            if ch.hybrid_score < 0.25 and seen_pages:
                continue
            if ch.page_number in seen_pages:
                continue
            seen_pages.add(ch.page_number)
            citations.append(
                {
                    "page_number": ch.page_number,
                    "section_title": ch.section_title,
                    "score": ch.hybrid_score,
                    "excerpt": ch.content[:240] + ("..." if len(ch.content) > 240 else ""),
                }
            )
            if len(citations) >= 3:
                break

    return {
        "answer": answer_text,
        "citations": citations,
        "grounded": not refused,
        "input_tokens": embed_in_tok + chat_res.input_tokens,
        "output_tokens": chat_res.output_tokens,
        "estimated_cost_usd": round(embed_cost + gen_cost, 6),
    }
