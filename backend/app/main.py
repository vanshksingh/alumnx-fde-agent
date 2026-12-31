"""FastAPI application for the Alumnx AI Labs FDE Talent Hunt Assistant."""

from __future__ import annotations

import json
import logging
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .config import estimate_cost_usd, get_settings
from .db import (
    db_session,
    get_conversation_token_summary,
    get_message_stage_breakdown,
    init_db,
    log_token_usage,
    parse_json_safe,
    utc_now_iso,
)
from .models import ChatRequest, ConversationCreate, FeedbackRequest
from .services.analytics import (
    categorize_question_with_ollama,
    evaluate_sentiment_with_ollama,
    get_analytics_summary,
)
from .services.mcp_jobs import McpError, McpJobsClient, compute_heuristic_fit, parse_mcp_jobs_text
from .services.ollama_client import OllamaClient, OllamaUnavailableError
from .services.rag import GREETING_PATTERNS, answer_with_rag, ensure_kb_indexed
from .services.resume_parser import (
    ALLOWED_RESUME_EXTENSIONS,
    analyze_resume_with_ollama,
    extract_text_from_resume_file,
)

logger = logging.getLogger("alumnx_fde")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
# Prevent httpx/httpcore from logging external MCP URLs to stdout/stderr
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    init_db(settings.db_path)
    ollama = OllamaClient(settings)
    try:
        count = await ensure_kb_indexed(ollama, settings)
        logger.info("Knowledge Base ready (%d chunks indexed).", count)
    except Exception as exc:
        logger.warning("Startup KB indexing deferred (Ollama unavailable?): %s", exc)
    yield


app = FastAPI(
    title="Alumnx AI Labs FDE Talent Hunt Agent",
    version="1.0.0",
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _serialize_message(conn, row) -> dict[str, Any]:
    msg_id = row["id"]
    stages = get_message_stage_breakdown(conn, msg_id) if row["role"] == "assistant" else []
    return {
        "id": msg_id,
        "conversation_id": row["conversation_id"],
        "role": row["role"],
        "content": row["content"],
        "message_type": row["message_type"],
        "citations": parse_json_safe(row["citations_json"], []),
        "metadata": parse_json_safe(row["metadata_json"], {}),
        "question_category": row["question_category"],
        "human_feedback": row["human_feedback"],
        "ai_sentiment": row["ai_sentiment"],
        "ai_sentiment_reason": row["ai_sentiment_reason"] or "",
        "input_tokens": int(row["input_tokens"] or 0),
        "output_tokens": int(row["output_tokens"] or 0),
        "total_tokens": int(row["total_tokens"] or 0),
        "estimated_cost_usd": float(row["estimated_cost_usd"] or 0.0),
        "stages": stages,
        "created_at": row["created_at"],
    }


def _plain_preview(text: str, max_len: int = 90) -> str:
    """Strip markdown markers for clean plain-text sidebar previews."""
    cleaned = re.sub(r"[`*_#>]+", "", text)
    cleaned = re.sub(r"(?:^|\s)[•\-]\s+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def _derive_descriptive_title(user_text: str, category: str, intent: str, search_keyword: str) -> str | None:
    """Derive a descriptive, zero-token title once the user sends a substantive message."""
    if GREETING_PATTERNS.match(user_text) or (len(user_text.split()) <= 2 and category == "Others" and intent == "kb_qa"):
        return None
    if intent == "job_search_keyword" and search_keyword:
        return f"Jobs · {search_keyword.title()}"[:58]
    if intent == "job_search_recent":
        return "Jobs · Recent Openings"
    if intent == "job_search_alumni":
        return f"Alumni Jobs · {search_keyword.title()}"[:58] if search_keyword else "Jobs · Alumni Openings"
    if intent == "job_match_resume":
        return "Jobs · Resume Match"

    # Strip common question lead-ins for a crisp topic title (0 extra tokens)
    cleaned = re.sub(
        r"^(what|who|when|where|how|why|can you|could you|tell me|explain|is there|are there|does|do)\s+(is|are|was|were|does|do|can|about|the|a|an)?\s*",
        "",
        user_text.strip(),
        flags=re.IGNORECASE,
    ).strip(" ?!.")
    topic = (cleaned[:36] + "...") if len(cleaned) > 36 else cleaned
    if not topic:
        return category
    return f"{category.split('&')[0].strip()} · {topic}"[:58]


def _create_conversation_row(conn, title: str | None = None) -> dict[str, Any]:
    conv_id = str(uuid.uuid4())
    now = utc_now_iso()
    clean_title = (title or "New Chat").strip()[:100] or "New Chat"
    conn.execute(
        """
        INSERT INTO conversations (
            id, title, last_message_preview, category, ai_sentiment, created_at, updated_at
        ) VALUES (?, ?, '', 'Others', 'neutral', ?, ?)
        """,
        (conv_id, clean_title, now, now),
    )
    return {"id": conv_id, "title": clean_title, "created_at": now, "updated_at": now}


@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    cfg = get_settings()
    ollama = OllamaClient(cfg)
    ollama_status: dict[str, Any]
    try:
        ollama_status = await ollama.health_check()
    except OllamaUnavailableError as exc:
        ollama_status = {"status": "unavailable", "error": str(exc)}

    with db_session(cfg.db_path) as conn:
        kb_count = conn.execute("SELECT COUNT(*) AS c FROM kb_chunks").fetchone()["c"]
        conv_count = conn.execute("SELECT COUNT(*) AS c FROM conversations").fetchone()["c"]

    return {
        "status": "ok" if ollama_status.get("status") == "ok" else "degraded",
        "llm_provider": cfg.llm_provider,
        "ollama": ollama_status,
        "kb_chunks": int(kb_count),
        "conversations": int(conv_count),
        "mcp_configured": bool(cfg.alumnx_mcp_url),
    }


@app.post("/api/kb/reindex")
async def reindex_kb() -> dict[str, Any]:
    cfg = get_settings()
    ollama = OllamaClient(cfg)
    try:
        count = await ensure_kb_indexed(ollama, cfg, force=True)
    except OllamaUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"status": "ok", "chunks_indexed": count}


@app.get("/api/conversations")
def list_conversations(q: str | None = Query(default=None)) -> dict[str, Any]:
    cfg = get_settings()
    with db_session(cfg.db_path) as conn:
        if q and q.strip():
            like = f"%{q.strip()}%"
            rows = conn.execute(
                """
                SELECT * FROM conversations
                WHERE title LIKE ? OR last_message_preview LIKE ?
                ORDER BY updated_at DESC
                """,
                (like, like),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM conversations ORDER BY updated_at DESC").fetchall()

        items = []
        for r in rows:
            tok = get_conversation_token_summary(conn, r["id"])
            items.append(
                {
                    "id": r["id"],
                    "title": r["title"],
                    "last_message_preview": r["last_message_preview"] or "",
                    "active_resume_id": r["active_resume_id"],
                    "category": r["category"] or "Others",
                    "human_feedback": r["human_feedback"],
                    "ai_sentiment": r["ai_sentiment"] or "neutral",
                    "feedback_source": "Human Provided" if r["human_feedback"] else "AI Evaluated",
                    "token_summary": tok,
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
            )
    return {"conversations": items}


@app.post("/api/conversations")
def create_conversation(payload: ConversationCreate | None = None) -> dict[str, Any]:
    cfg = get_settings()
    with db_session(cfg.db_path) as conn:
        conv = _create_conversation_row(conn, payload.title if payload else None)
    return {"conversation": conv}


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str) -> dict[str, Any]:
    cfg = get_settings()
    with db_session(cfg.db_path) as conn:
        conv = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        msg_rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
            (conversation_id,),
        ).fetchall()
        messages = [_serialize_message(conn, r) for r in msg_rows]
        tok_summary = get_conversation_token_summary(conn, conversation_id)

        resume_info = None
        if conv["active_resume_id"]:
            r_row = conn.execute(
                "SELECT id, filename, file_size_bytes, file_ext, structured_json, created_at FROM resumes WHERE id = ?",
                (conv["active_resume_id"],),
            ).fetchone()
            if r_row:
                resume_info = {
                    "id": r_row["id"],
                    "filename": r_row["filename"],
                    "file_size_bytes": r_row["file_size_bytes"],
                    "file_ext": r_row["file_ext"],
                    "profile": parse_json_safe(r_row["structured_json"], {}),
                    "created_at": r_row["created_at"],
                }

    return {
        "conversation": {
            "id": conv["id"],
            "title": conv["title"],
            "category": conv["category"],
            "human_feedback": conv["human_feedback"],
            "ai_sentiment": conv["ai_sentiment"],
            "ai_sentiment_reason": conv["ai_sentiment_reason"] or "",
            "feedback_source": "Human Provided" if conv["human_feedback"] else "AI Evaluated",
            "active_resume": resume_info,
            "token_summary": tok_summary,
            "created_at": conv["created_at"],
            "updated_at": conv["updated_at"],
        },
        "messages": messages,
    }


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str) -> dict[str, Any]:
    cfg = get_settings()
    with db_session(cfg.db_path) as conn:
        resume_paths = conn.execute(
            "SELECT storage_path FROM resumes WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchall()
        cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Conversation not found.")
    # Remove uploaded resume files from disk so deleted conversations leave no PII behind
    for row in resume_paths:
        try:
            p = Path(row["storage_path"])
            if p.exists() and p.resolve().parent == cfg.uploads_dir.resolve():
                p.unlink(missing_ok=True)
        except Exception:
            pass
    return {"deleted": True, "conversation_id": conversation_id}


async def _handle_keyword_job_search(
    conn,
    ollama: OllamaClient,
    mcp: McpJobsClient,
    *,
    conversation_id: str,
    assistant_msg_id: str,
    user_message: str,
    intent: str,
    search_keyword: str,
    resume_profile: dict[str, Any] | None,
    cfg,
) -> dict[str, Any]:
    """Handle in-chat job discovery queries using Alumnx Jobs MCP + Ollama summary."""
    if intent == "job_search_recent":
        raw_text = await mcp.call_tool("get_recent_jobs", {})
        tool_used = "get_recent_jobs"
    elif intent == "job_search_alumni":
        args: dict[str, Any] = {"topN": 6}
        if search_keyword:
            args["collegeName"] = search_keyword
        raw_text = await mcp.call_tool("get_alumni_jobs", args)
        tool_used = f"get_alumni_jobs({search_keyword or 'default'})"
    else:
        kw = search_keyword or "AI Engineer"
        raw_text = await mcp.call_tool("search_jobs_by_keyword", {"keyword": kw, "topN": 6})
        tool_used = f"search_jobs_by_keyword({kw})"
        # If multi-word phrase returns 0 jobs, fall back to primary keyword token
        if not parse_mcp_jobs_text(raw_text, tool_used) and " " in kw.strip():
            fallback_kw = kw.strip().split()[0]
            raw_fb = await mcp.call_tool("search_jobs_by_keyword", {"keyword": fallback_kw, "topN": 6})
            if parse_mcp_jobs_text(raw_fb, f"search_jobs_by_keyword({fallback_kw})"):
                raw_text = raw_fb
                tool_used = f"search_jobs_by_keyword({fallback_kw})"

    jobs = parse_mcp_jobs_text(raw_text, tool_used)
    for j in jobs:
        if resume_profile:
            fit = compute_heuristic_fit(j, resume_profile)
            j["fit_score"] = fit["heuristic_score"]
            j["strengths"] = (
                [f"Matched skills: {', '.join(fit['matched_skills'][:4])}"]
                if fit["matched_skills"]
                else [f"Relevant to {j['title']}"]
            )
            j["missing_qualifications"] = (
                [f"Missing skills: {', '.join(fit['missing_skills'][:3])}"]
                if fit["missing_skills"]
                else ([fit["exp_note"]] if fit["exp_note"] else ["Check detailed portal description"])
            )
        else:
            j["fit_score"] = None
            j["strengths"] = j["skills_required"][:3] if j["skills_required"] else [j["mode"] or "Active opening"]
            j["missing_qualifications"] = []

    if jobs:
        invite_line = (
            "Each role below includes a quick fit check against your uploaded resume."
            if resume_profile
            else "Invite the user to upload their resume (PDF/Word) for personalized skill-gap ranking."
        )
        summary_prompt = [
            {
                "role": "system",
                "content": (
                    "You are the Alumnx AI Labs assistant on WhatsApp. Summarize the retrieved Alumnx Jobs openings "
                    f"in 2 concise sentences. {invite_line}"
                ),
            },
            {
                "role": "user",
                "content": f"User query: {user_message}\nFound {len(jobs)} jobs: {[j['title'] for j in jobs]}",
            },
        ]
        res = await ollama.chat(summary_prompt, temperature=0.2)
        cost = estimate_cost_usd(res.input_tokens, res.output_tokens, model=res.model, settings=cfg)
        log_token_usage(
            conn,
            conversation_id=conversation_id,
            message_id=assistant_msg_id,
            stage="job_rank",
            model=res.model,
            input_tokens=res.input_tokens,
            output_tokens=res.output_tokens,
            estimated_cost_usd=cost,
            duration_ms=res.duration_ms,
        )
        reply_text = res.content
        in_tok, out_tok = res.input_tokens, res.output_tokens
    else:
        reply_text = (
            f"I searched Alumnx Jobs via `{tool_used}`, but didn't find active openings matching that exact query. "
            "Try another role keyword (like 'AI Engineer', 'Data Scientist', 'React') or upload your resume for personalized matching!"
        )
        in_tok, out_tok = 0, 0

    return {
        "answer": reply_text,
        "jobs": jobs,
        "tool_used": tool_used,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
    }


@app.post("/api/chat")
async def chat(payload: ChatRequest) -> dict[str, Any]:
    cfg = get_settings()
    ollama = OllamaClient(cfg)
    mcp = McpJobsClient(cfg)
    user_text = payload.message.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    try:
        # Verify Ollama is reachable early so errors are clean and never silently fall back
        await ollama.health_check()
        await ensure_kb_indexed(ollama, cfg)
    except OllamaUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    with db_session(cfg.db_path) as conn:
        if payload.conversation_id:
            conv = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (payload.conversation_id,)
            ).fetchone()
            if not conv:
                raise HTTPException(status_code=404, detail="Conversation not found.")
            conv_id = conv["id"]
            is_first_message = (
                conn.execute(
                    "SELECT COUNT(*) AS c FROM messages WHERE conversation_id = ?", (conv_id,)
                ).fetchone()["c"]
                == 0
            )
            active_resume_id = conv["active_resume_id"]
            current_title = conv["title"]
        else:
            conv_info = _create_conversation_row(conn, "New Chat")
            conv_id = conv_info["id"]
            is_first_message = True
            active_resume_id = None
            current_title = "New Chat"

        # Fetch prior turns & active resume/jobs context
        prior_rows = conn.execute(
            "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY created_at ASC, rowid ASC",
            (conv_id,),
        ).fetchall()
        history = [{"role": r["role"], "content": r["content"]} for r in prior_rows]

        resume_profile = None
        resume_raw_text = ""
        jobs_context = None
        if active_resume_id:
            r_row = conn.execute(
                "SELECT raw_text, structured_json FROM resumes WHERE id = ?", (active_resume_id,)
            ).fetchone()
            if r_row:
                resume_raw_text = r_row["raw_text"]
                resume_profile = parse_json_safe(r_row["structured_json"], None)
            j_row = conn.execute(
                "SELECT jobs_json FROM job_recommendations WHERE conversation_id = ? ORDER BY created_at DESC LIMIT 1",
                (conv_id,),
            ).fetchone()
            if j_row:
                jobs_context = parse_json_safe(j_row["jobs_json"], None)

        user_msg_id = str(uuid.uuid4())
        asst_msg_id = str(uuid.uuid4())
        user_ts = utc_now_iso()

        # Insert user message first so FK exists
        conn.execute(
            """
            INSERT INTO messages (id, conversation_id, role, content, message_type, created_at)
            VALUES (?, ?, 'user', ?, 'text', ?)
            """,
            (user_msg_id, conv_id, user_text, user_ts),
        )
        # Insert placeholder assistant message so token_usage_logs FK is satisfied
        asst_ts = utc_now_iso()
        conn.execute(
            """
            INSERT INTO messages (id, conversation_id, role, content, message_type, created_at)
            VALUES (?, ?, 'assistant', '', 'kb_answer', ?)
            """,
            (asst_msg_id, conv_id, asst_ts),
        )

        try:
            cat_res = await categorize_question_with_ollama(
                conn,
                ollama,
                conversation_id=conv_id,
                message_id=asst_msg_id,
                user_message=user_text,
                settings=cfg,
            )

            intent = cat_res["intent"]
            sub_tasks = cat_res.get("sub_tasks") or [{"intent": intent, "query": cat_res["search_keyword"] or user_text}]
            citations: list[dict[str, Any]] = []
            metadata: dict[str, Any] = {"category": cat_res["category"]}
            msg_type = "kb_answer"

            if len(sub_tasks) > 1:
                # Compound query decomposition: execute up to 3 sub-tasks and merge results
                answer_sections: list[str] = []
                all_jobs: list[dict[str, Any]] = []
                seen_job_urls: set[str] = set()
                seen_citation_pages: set[int] = set()
                tool_trace: list[str] = []
                all_grounded = True

                for st in sub_tasks[:3]:
                    st_intent = st["intent"]
                    st_query = st["query"]
                    if st_intent in {"job_search_keyword", "job_search_recent", "job_search_alumni"}:
                        try:
                            job_res = await _handle_keyword_job_search(
                                conn,
                                ollama,
                                mcp,
                                conversation_id=conv_id,
                                assistant_msg_id=asst_msg_id,
                                user_message=user_text,
                                intent=st_intent,
                                search_keyword=st_query,
                                resume_profile=resume_profile,
                                cfg=cfg,
                            )
                            tool_trace.append(job_res["tool_used"])
                            answer_sections.append(job_res["answer"])
                            for j in job_res["jobs"]:
                                if j["apply_url"] not in seen_job_urls:
                                    seen_job_urls.add(j["apply_url"])
                                    all_jobs.append(j)
                        except McpError as exc:
                            answer_sections.append(f"Unable to query Alumnx Jobs MCP right now: {exc}")
                    elif st_intent == "job_match_resume":
                        if resume_raw_text and resume_profile:
                            try:
                                ranked = await mcp.discover_and_rank_jobs(
                                    conn,
                                    ollama,
                                    conversation_id=conv_id,
                                    message_id=asst_msg_id,
                                    resume_text=resume_raw_text,
                                    profile=resume_profile,
                                    preference_note=st_query,
                                )
                                tool_trace.append("discover_and_rank_jobs")
                                for j in ranked["jobs"]:
                                    if j["apply_url"] not in seen_job_urls:
                                        seen_job_urls.add(j["apply_url"])
                                        all_jobs.append(j)
                            except McpError as exc:
                                answer_sections.append(f"Unable to query Alumnx Jobs MCP right now: {exc}")
                        else:
                            answer_sections.append(
                                "To match jobs against your resume, attach your PDF or Word resume using the paperclip button."
                            )
                    else:
                        rag_res = await answer_with_rag(
                            conn,
                            ollama,
                            conversation_id=conv_id,
                            message_id=asst_msg_id,
                            user_message=st_query,
                            history=history,
                            resume_context=resume_profile,
                            jobs_context=jobs_context,
                            settings=cfg,
                        )
                        tool_trace.append("search_knowledge_base")
                        answer_sections.append(rag_res["answer"])
                        all_grounded = all_grounded and bool(rag_res["grounded"])
                        for c in rag_res["citations"]:
                            if c["page_number"] not in seen_citation_pages:
                                seen_citation_pages.add(c["page_number"])
                                citations.append(c)

                answer_text = "\n\n".join(s for s in answer_sections if s)
                if all_jobs:
                    msg_type = "job_recommendations"
                    metadata["jobs"] = all_jobs
                metadata["grounded"] = all_grounded
                metadata["tool_trace"] = tool_trace
            elif intent in {"job_search_keyword", "job_search_recent", "job_search_alumni"}:
                try:
                    job_res = await _handle_keyword_job_search(
                        conn,
                        ollama,
                        mcp,
                        conversation_id=conv_id,
                        assistant_msg_id=asst_msg_id,
                        user_message=user_text,
                        intent=intent,
                        search_keyword=cat_res["search_keyword"],
                        resume_profile=resume_profile,
                        cfg=cfg,
                    )
                    answer_text = job_res["answer"]
                    msg_type = "job_recommendations"
                    metadata["jobs"] = job_res["jobs"]
                    metadata["mcp_tool"] = job_res["tool_used"]
                except McpError as exc:
                    answer_text = f"Unable to query Alumnx Jobs MCP right now: {exc}"
            elif intent == "job_match_resume":
                if resume_raw_text and resume_profile:
                    try:
                        ranked = await mcp.discover_and_rank_jobs(
                            conn,
                            ollama,
                            conversation_id=conv_id,
                            message_id=asst_msg_id,
                            resume_text=resume_raw_text,
                            profile=resume_profile,
                            preference_note=user_text,
                        )
                        msg_type = "job_recommendations"
                        metadata["jobs"] = ranked["jobs"]
                        metadata["profile"] = resume_profile
                        answer_text = (
                            f"Here are the top {len(ranked['jobs'])} Alumnx Jobs matched and ranked for your uploaded resume."
                            if ranked["jobs"]
                            else "No matching active jobs were returned for your resume right now."
                        )
                    except McpError as exc:
                        answer_text = f"Unable to query Alumnx Jobs MCP right now: {exc}"
                else:
                    answer_text = (
                        "Please upload your resume in **PDF** or **Word** format using the paperclip button "
                        "(or drag and drop it here), and I will analyze it and rank matching Alumnx Jobs for you!"
                    )
            else:
                rag_res = await answer_with_rag(
                    conn,
                    ollama,
                    conversation_id=conv_id,
                    message_id=asst_msg_id,
                    user_message=user_text,
                    history=history,
                    resume_context=resume_profile,
                    jobs_context=jobs_context,
                    settings=cfg,
                )
                answer_text = rag_res["answer"]
                citations = rag_res["citations"]
                metadata["grounded"] = rag_res["grounded"]

            sent_res = await evaluate_sentiment_with_ollama(
                conn,
                ollama,
                conversation_id=conv_id,
                message_id=asst_msg_id,
                history=history,
                latest_user=user_text,
                latest_assistant=answer_text,
                settings=cfg,
            )

            # Sum all stage tokens logged for this assistant turn
            msg_tok = conn.execute(
                """
                SELECT COALESCE(SUM(input_tokens), 0) AS in_tok,
                       COALESCE(SUM(output_tokens), 0) AS out_tok,
                       COALESCE(SUM(total_tokens), 0) AS tot_tok,
                       COALESCE(SUM(estimated_cost_usd), 0.0) AS cost_usd
                FROM token_usage_logs WHERE message_id = ?
                """,
                (asst_msg_id,),
            ).fetchone()

            conn.execute(
                "UPDATE messages SET question_category = ? WHERE id = ?",
                (cat_res["category"], user_msg_id),
            )
            conn.execute(
                """
                UPDATE messages
                SET content = ?, message_type = ?, citations_json = ?, metadata_json = ?,
                    question_category = ?, ai_sentiment = ?, ai_sentiment_reason = ?,
                    input_tokens = ?, output_tokens = ?, total_tokens = ?, estimated_cost_usd = ?
                WHERE id = ?
                """,
                (
                    answer_text,
                    msg_type,
                    json.dumps(citations),
                    json.dumps(metadata),
                    cat_res["category"],
                    sent_res["sentiment"],
                    sent_res["reason"],
                    int(msg_tok["in_tok"]),
                    int(msg_tok["out_tok"]),
                    int(msg_tok["tot_tok"]),
                    round(float(msg_tok["cost_usd"]), 6),
                    asst_msg_id,
                ),
            )

            if current_title in ("", "New Chat"):
                new_title = _derive_descriptive_title(
                    user_text, cat_res["category"], cat_res["intent"], cat_res["search_keyword"]
                )
            else:
                new_title = None
            preview = _plain_preview(answer_text, 90)
            if new_title:
                conn.execute(
                    """
                    UPDATE conversations
                    SET title = ?, last_message_preview = ?, category = ?,
                        ai_sentiment = ?, ai_sentiment_reason = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_title, preview, cat_res["category"], sent_res["sentiment"], sent_res["reason"], asst_ts, conv_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE conversations
                    SET last_message_preview = ?, category = ?,
                        ai_sentiment = ?, ai_sentiment_reason = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (preview, cat_res["category"], sent_res["sentiment"], sent_res["reason"], asst_ts, conv_id),
                )

            u_row = conn.execute("SELECT * FROM messages WHERE id = ?", (user_msg_id,)).fetchone()
            a_row = conn.execute("SELECT * FROM messages WHERE id = ?", (asst_msg_id,)).fetchone()
            return {
                "conversation_id": conv_id,
                "user_message": _serialize_message(conn, u_row),
                "assistant_message": _serialize_message(conn, a_row),
                "conversation_tokens": get_conversation_token_summary(conn, conv_id),
            }
        except OllamaUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/conversations/{conversation_id}/resume")
async def upload_resume(
    conversation_id: str,
    file: UploadFile = File(...),
    note: str = Form(default=""),
) -> dict[str, Any]:
    cfg = get_settings()
    ollama = OllamaClient(cfg)
    mcp = McpJobsClient(cfg)
    clean_note = note.strip()[:500]

    filename = Path(file.filename or "resume.pdf").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Please upload a PDF (.pdf) or Word (.docx, .doc) resume.",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded resume file is empty.")
    if len(raw_bytes) > cfg.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Resume exceeds the 10 MB size limit.")

    try:
        await ollama.health_check()
    except OllamaUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    resume_id = str(uuid.uuid4())
    safe_storage_path = cfg.uploads_dir / f"{resume_id}{ext}"
    safe_storage_path.write_bytes(raw_bytes)

    try:
        resume_text = extract_text_from_resume_file(safe_storage_path)
    except Exception as exc:
        safe_storage_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"Could not parse resume text: {exc}") from exc

    if len(resume_text.strip()) < 30:
        safe_storage_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail="Very little readable text was found in this file. Please upload a text-based PDF or Word resume.",
        )

    with db_session(cfg.db_path) as conn:
        conv = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if not conv:
            safe_storage_path.unlink(missing_ok=True)
            raise HTTPException(status_code=404, detail="Conversation not found.")

        is_first = (
            conn.execute(
                "SELECT COUNT(*) AS c FROM messages WHERE conversation_id = ?", (conversation_id,)
            ).fetchone()["c"]
            == 0
        )

        user_msg_id = str(uuid.uuid4())
        asst_msg_id = str(uuid.uuid4())
        now_u = utc_now_iso()
        now_a = utc_now_iso()

        user_meta = {
            "filename": filename,
            "file_size_bytes": len(raw_bytes),
            "file_ext": ext,
            "note": clean_note,
        }
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, role, content, message_type, metadata_json, question_category, created_at
            ) VALUES (?, ?, 'user', ?, 'resume_upload', ?, 'Job Opportunities', ?)
            """,
            (
                user_msg_id,
                conversation_id,
                clean_note if clean_note else f"Uploaded resume: {filename}",
                json.dumps(user_meta),
                now_u,
            ),
        )
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, role, content, message_type, question_category, created_at
            ) VALUES (?, ?, 'assistant', '', 'job_recommendations', 'Job Opportunities', ?)
            """,
            (asst_msg_id, conversation_id, now_a),
        )

        try:
            profile = await analyze_resume_with_ollama(
                conn,
                ollama,
                conversation_id=conversation_id,
                message_id=asst_msg_id,
                resume_text=resume_text,
                settings=cfg,
            )
            conn.execute(
                """
                INSERT INTO resumes (
                    id, conversation_id, filename, file_size_bytes, file_ext,
                    storage_path, raw_text, structured_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resume_id,
                    conversation_id,
                    filename,
                    len(raw_bytes),
                    ext,
                    str(safe_storage_path),
                    resume_text,
                    json.dumps(profile),
                    now_u,
                ),
            )

            mcp_error_msg = None
            ranked_jobs: list[dict[str, Any]] = []
            try:
                rank_res = await mcp.discover_and_rank_jobs(
                    conn,
                    ollama,
                    conversation_id=conversation_id,
                    message_id=asst_msg_id,
                    resume_text=resume_text,
                    profile=profile,
                    preference_note=clean_note,
                    top_n=6,
                )
                ranked_jobs = rank_res["jobs"]
            except McpError as exc:
                mcp_error_msg = str(exc)

            if ranked_jobs:
                conn.execute(
                    """
                    INSERT INTO job_recommendations (id, conversation_id, resume_id, message_id, jobs_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (str(uuid.uuid4()), conversation_id, resume_id, asst_msg_id, json.dumps(ranked_jobs), now_a),
                )
                summary_reply = (
                    f"Thanks for sharing **{filename}**! I analyzed your profile "
                    f"({profile.get('experience_years', 0):g} yrs experience, {len(profile.get('skills', []))} key skills) "
                    f"and ranked the top **{len(ranked_jobs)}** matching opportunities from Alumnx Jobs below."
                )
            elif mcp_error_msg:
                summary_reply = (
                    f"I analyzed **{filename}** locally, but could not fetch live openings from Alumnx Jobs: {mcp_error_msg}"
                )
            else:
                summary_reply = (
                    f"I analyzed **{filename}** locally, and queried Alumnx Jobs, but found no active openings matching these skills right now."
                )

            sent_res = await evaluate_sentiment_with_ollama(
                conn,
                ollama,
                conversation_id=conversation_id,
                message_id=asst_msg_id,
                history=[],
                latest_user=f"Uploaded resume {filename}",
                latest_assistant=summary_reply,
                settings=cfg,
            )

            msg_tok = conn.execute(
                """
                SELECT COALESCE(SUM(input_tokens), 0) AS in_tok,
                       COALESCE(SUM(output_tokens), 0) AS out_tok,
                       COALESCE(SUM(total_tokens), 0) AS tot_tok,
                       COALESCE(SUM(estimated_cost_usd), 0.0) AS cost_usd
                FROM token_usage_logs WHERE message_id = ?
                """,
                (asst_msg_id,),
            ).fetchone()

            asst_meta = {
                "resume_id": resume_id,
                "filename": filename,
                "profile": profile,
                "jobs": ranked_jobs,
                "mcp_error": mcp_error_msg,
            }
            conn.execute(
                """
                UPDATE messages
                SET content = ?, metadata_json = ?, ai_sentiment = ?, ai_sentiment_reason = ?,
                    input_tokens = ?, output_tokens = ?, total_tokens = ?, estimated_cost_usd = ?
                WHERE id = ?
                """,
                (
                    summary_reply,
                    json.dumps(asst_meta),
                    sent_res["sentiment"],
                    sent_res["reason"],
                    int(msg_tok["in_tok"]),
                    int(msg_tok["out_tok"]),
                    int(msg_tok["tot_tok"]),
                    round(float(msg_tok["cost_usd"]), 6),
                    asst_msg_id,
                ),
            )

            if is_first or conv["title"] in ("", "New Chat") or conv["title"].startswith("Resume:"):
                cand_name = profile.get("candidate_name") or filename
                top_role = (profile.get("target_roles") or ["Role Match"])[0]
                title_update = f"Resume: {cand_name} · {top_role}"[:60]
            else:
                title_update = conv["title"]
            preview_text = (
                f"Matched {len(ranked_jobs)} jobs for {filename}"
                if not mcp_error_msg
                else f"Analyzed {filename} (MCP unavailable)"
            )
            conn.execute(
                """
                UPDATE conversations
                SET title = ?, active_resume_id = ?, last_message_preview = ?,
                    category = 'Job Opportunities', ai_sentiment = ?, ai_sentiment_reason = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    title_update,
                    resume_id,
                    preview_text,
                    sent_res["sentiment"],
                    sent_res["reason"],
                    now_a,
                    conversation_id,
                ),
            )

            u_row = conn.execute("SELECT * FROM messages WHERE id = ?", (user_msg_id,)).fetchone()
            a_row = conn.execute("SELECT * FROM messages WHERE id = ?", (asst_msg_id,)).fetchone()
            return {
                "conversation_id": conversation_id,
                "user_message": _serialize_message(conn, u_row),
                "assistant_message": _serialize_message(conn, a_row),
                "conversation_tokens": get_conversation_token_summary(conn, conversation_id),
            }
        except OllamaUnavailableError as exc:
            safe_storage_path.unlink(missing_ok=True)
            raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/messages/{message_id}/feedback")
def submit_feedback(message_id: str, payload: FeedbackRequest) -> dict[str, Any]:
    cfg = get_settings()
    with db_session(cfg.db_path) as conn:
        msg = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if not msg:
            raise HTTPException(status_code=404, detail="Message not found.")
        if msg["role"] != "assistant":
            raise HTTPException(status_code=400, detail="Feedback can only be attached to assistant messages.")

        conn.execute(
            "UPDATE messages SET human_feedback = ? WHERE id = ?",
            (payload.feedback, message_id),
        )
        conn.execute(
            "UPDATE conversations SET human_feedback = ?, updated_at = ? WHERE id = ?",
            (payload.feedback, utc_now_iso(), msg["conversation_id"]),
        )
        updated = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        return {"message": _serialize_message(conn, updated)}


@app.get("/api/analytics")
def analytics_dashboard(days: int | None = Query(default=None, ge=1, le=365)) -> dict[str, Any]:
    cfg = get_settings()
    with db_session(cfg.db_path) as conn:
        return get_analytics_summary(conn, days=days)
