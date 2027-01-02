"""FastAPI application for the Alumnx AI Labs FDE Talent Hunt Assistant.

Supports:
- Local dev: AI_PROVIDER=ollama, EMBEDDING_PROVIDER=ollama, SQLite
- Production: AI_PROVIDER=openai|gemini, EMBEDDING_PROVIDER=openai|gemini, Neon PostgreSQL (pgvector)
- Auth: Argon2id login/register + frictionless guest sessions + HttpOnly cookies
- Admin-only live analytics + clearly labeled synthetic demo analytics for evaluators
- Both JSON (/api/chat) and SSE streaming (/api/chat/stream) chat endpoints
- Strictly read-only Alumnx Jobs MCP (post_job hard-blocked)
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, or_, select

from .config import get_settings
from .database import (
    get_conversation_token_summary,
    get_conversations_token_summaries,
    get_message_stage_breakdown,
    init_schema,
    orm_session,
    parse_json_safe,
    record_token_usage,
    serialize_stage_rows,
    summarize_token_logs,
    utc_now,
)
from .db_models import (
    AuthSession,
    Conversation,
    ConversationSummary,
    JobRecommendation,
    KBChunk,
    Message,
    Resume,
    TokenUsageLog,
    User,
)
from .models import ChatRequest, ConversationCreate, FeedbackRequest, LoginRequest, RegisterRequest
from .services.analytics import (
    categorize_question,
    evaluate_sentiment,
    get_analytics_summary,
    get_demo_analytics_summary,
)
from .services.auth import (
    check_rate_limit,
    clear_session_cookie,
    create_auth_session,
    create_guest_user,
    create_user,
    ensure_seeded_admin,
    get_current_user_optional,
    require_admin,
    require_user,
    serialize_user,
    set_session_cookie,
    verify_csrf_origin,
    verify_password,
)
from .services.mcp_jobs import McpError, McpJobsClient, compute_heuristic_fit, parse_mcp_jobs_text
from .services.pricing import calculate_billable_cost, serialize_pricing_registry
from .services.providers import (
    ProviderUnavailableError,
    create_chat_provider,
    create_embedding_provider,
)
from .services.rag import (
    GREETING_PATTERNS,
    answer_with_rag,
    ensure_kb_indexed,
    stream_answer_with_rag,
)
from .services.seed_guest import seed_guest_workspace
from .services.resume_parser import (
    analyze_resume_with_provider,
    extract_text_from_resume_bytes,
    validate_resume_bytes,
)

logger = logging.getLogger("alumnx_fde")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cfg = get_settings()
    # Never run schema auto-migrations on serverless cold starts (prod uses Alembic)
    if not cfg.is_serverless:
        init_schema(cfg)
        with orm_session(cfg) as session:
            ensure_seeded_admin(session, cfg)
    if cfg.auto_index_kb_on_startup:
        try:
            embedder = create_embedding_provider(cfg)
            count = await ensure_kb_indexed(embedder, cfg)
            logger.info("Knowledge Base ready (%d chunks indexed).", count)
        except Exception as exc:
            logger.warning("Startup KB indexing deferred: %s", type(exc).__name__)
    yield


app = FastAPI(
    title="Alumnx AI Labs FDE Talent Hunt Agent",
    version="2.0.0",
    lifespan=lifespan,
)

_boot_cfg = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(_boot_cfg.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _serialize_message(
    session, row: Message, preloaded_stages: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    if preloaded_stages is not None:
        stages = preloaded_stages if row.role == "assistant" else []
    else:
        stages = get_message_stage_breakdown(session, row.id) if row.role == "assistant" else []
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "role": row.role,
        "content": row.content,
        "message_type": row.message_type,
        "citations": parse_json_safe(row.citations_json, []),
        "metadata": parse_json_safe(row.metadata_json, {}),
        "question_category": row.question_category,
        "human_feedback": row.human_feedback,
        "ai_sentiment": row.ai_sentiment,
        "ai_sentiment_reason": row.ai_sentiment_reason or "",
        "input_tokens": int(row.input_tokens or 0),
        "cached_input_tokens": int(row.cached_input_tokens or 0),
        "cache_write_tokens": int(row.cache_write_tokens or 0),
        "output_tokens": int(row.output_tokens or 0),
        "reasoning_tokens": int(row.reasoning_tokens or 0),
        "total_tokens": int(row.total_tokens or 0),
        "estimated_cost_usd": float(row.estimated_cost_usd or 0.0),
        "actual_cost_usd": float(row.actual_cost_usd or 0.0),
        "stages": stages,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def _plain_preview(text: str, max_len: int = 90) -> str:
    cleaned = re.sub(r"[`*_#>]+", "", text)
    cleaned = re.sub(r"(?:^|\s)[•\-]\s+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def _derive_descriptive_title(user_text: str, category: str, intent: str, search_keyword: str) -> str | None:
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


def _create_conversation_row(session, user_id: str, title: str | None = None) -> Conversation:
    now = utc_now()
    clean_title = (title or "New Chat").strip()[:100] or "New Chat"
    conv = Conversation(
        id=str(uuid.uuid4()),
        user_id=user_id,
        title=clean_title,
        last_message_preview="",
        category="Others",
        ai_sentiment="neutral",
        created_at=now,
        updated_at=now,
    )
    session.add(conv)
    session.flush()
    return conv


def _get_owned_conversation(session, conversation_id: str, user: User) -> Conversation:
    conv = session.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
            Conversation.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conv


# ---------------------------------------------------------------------------
# Health, Readiness, and Pricing
# ---------------------------------------------------------------------------

@app.get("/api/health")
async def health_check() -> dict[str, Any]:
    cfg = get_settings()
    try:
        chat_provider = create_chat_provider(cfg)
        provider_status = await chat_provider.health_check()
    except ProviderUnavailableError as exc:
        provider_status = {"status": "unavailable", "provider": cfg.ai_provider, "error": str(exc)}

    kb_count = 0
    conv_count = 0
    try:
        with orm_session(cfg) as session:
            kb_count = int(session.execute(select(func.count(KBChunk.id))).scalar() or 0)
            conv_count = int(session.execute(select(func.count(Conversation.id))).scalar() or 0)
    except Exception:
        pass

    return {
        "status": "ok" if provider_status.get("status") == "ok" else "degraded",
        "llm_provider": cfg.ai_provider,
        "ai_provider": cfg.ai_provider,
        "embedding_provider": cfg.embedding_provider,
        "chat_model": cfg.active_chat_model,
        "embed_model": cfg.active_embed_model,
        "database_backend": "postgresql" if cfg.is_postgres else "sqlite",
        "ollama": provider_status,  # kept for backwards compatibility with existing UI badges
        "provider": provider_status,
        "kb_chunks": kb_count,
        "conversations": conv_count,
        "mcp_configured": bool(cfg.alumnx_mcp_url),
        "require_mcp_consent": cfg.require_mcp_consent,
    }


@app.get("/api/ready")
async def readiness_check() -> dict[str, Any]:
    cfg = get_settings()
    db_ok = False
    try:
        with orm_session(cfg) as session:
            session.execute(select(1))
            db_ok = True
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable ({type(exc).__name__}).") from exc

    return {
        "ready": db_ok,
        "environment": cfg.environment,
        "database": "postgresql" if cfg.is_postgres else "sqlite",
        "ai_provider": cfg.ai_provider,
        "embedding_provider": cfg.embedding_provider,
        "mcp_configured": bool(cfg.alumnx_mcp_url),
    }


@app.get("/api/pricing")
def get_pricing() -> dict[str, Any]:
    return {"models": serialize_pricing_registry()}


@app.post("/api/kb/reindex")
async def reindex_kb(request: Request) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        require_admin(request, session, cfg)
    try:
        embedder = create_embedding_provider(cfg)
        count = await ensure_kb_indexed(embedder, cfg, force=True)
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"status": "ok", "chunks_indexed": count, "embed_model": cfg.active_embed_model}


# ---------------------------------------------------------------------------
# Authentication Routes (Argon2id + HttpOnly Sessions + Guest Access)
# ---------------------------------------------------------------------------

@app.get("/api/auth/me")
def auth_me(request: Request) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        user, auth_sess = get_current_user_optional(request, session, cfg)
        if user is None:
            return {"authenticated": False, "user": None}
        return {"authenticated": True, "user": serialize_user(user, auth_sess)}


@app.post("/api/auth/register")
def auth_register(payload: RegisterRequest, request: Request, response: Response) -> dict[str, Any]:
    cfg = get_settings()
    verify_csrf_origin(request, cfg)
    with orm_session(cfg) as session:
        check_rate_limit(
            session,
            bucket_key=f"auth:{_client_ip(request)}",
            limit_per_minute=cfg.rate_limit_auth_per_min,
        )
        user = create_user(
            session,
            email=payload.email,
            display_name=payload.display_name,
            password=payload.password,
        )
        raw_token, auth_sess = create_auth_session(session, user, cfg)
        set_session_cookie(response, raw_token, auth_sess, cfg)
        return {"user": serialize_user(user, auth_sess)}


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    cfg = get_settings()
    verify_csrf_origin(request, cfg)
    clean_email = payload.email.strip().lower()
    with orm_session(cfg) as session:
        check_rate_limit(
            session,
            bucket_key=f"auth:{_client_ip(request)}",
            limit_per_minute=cfg.rate_limit_auth_per_min,
        )
        # Allow dedicated evaluator login: Guest / Guest -> isolated seeded guest workspace
        if clean_email == "guest" and payload.password.strip() == "Guest":
            check_rate_limit(
                session,
                bucket_key=f"guest_init_hr:{_client_ip(request)}",
                limit_per_minute=cfg.rate_limit_guest_init_per_hour,
                window_seconds=3600,
                detail="Too many guest sessions created from this network. Please wait and try again.",
            )
            user = create_guest_user(session, cfg)
            seed_guest_workspace(session, user, cfg)
            raw_token, auth_sess = create_auth_session(session, user, cfg)
            set_session_cookie(response, raw_token, auth_sess, cfg)
            return {"user": serialize_user(user, auth_sess)}

        user = session.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
        if user is None or user.is_guest or not verify_password(payload.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        raw_token, auth_sess = create_auth_session(session, user, cfg)
        set_session_cookie(response, raw_token, auth_sess, cfg)
        return {"user": serialize_user(user, auth_sess)}


@app.post("/api/auth/guest")
def auth_guest(request: Request, response: Response) -> dict[str, Any]:
    cfg = get_settings()
    verify_csrf_origin(request, cfg)
    with orm_session(cfg) as session:
        client_ip = _client_ip(request)
        check_rate_limit(
            session,
            bucket_key=f"guest_init:{client_ip}",
            limit_per_minute=cfg.rate_limit_auth_per_min,
        )
        check_rate_limit(
            session,
            bucket_key=f"guest_init_hr:{client_ip}",
            limit_per_minute=cfg.rate_limit_guest_init_per_hour,
            window_seconds=3600,
            detail="Too many guest sessions created from this network. Please wait and try again.",
        )
        user = create_guest_user(session, cfg)
        seed_guest_workspace(session, user, cfg)
        raw_token, auth_sess = create_auth_session(session, user, cfg)
        set_session_cookie(response, raw_token, auth_sess, cfg)
        return {"user": serialize_user(user, auth_sess)}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict[str, Any]:
    cfg = get_settings()
    verify_csrf_origin(request, cfg)
    with orm_session(cfg) as session:
        _, auth_sess = get_current_user_optional(request, session, cfg)
        if auth_sess is not None:
            auth_sess.revoked_at = utc_now()
    clear_session_cookie(response, cfg)
    return {"logged_out": True}


# ---------------------------------------------------------------------------
# Conversation CRUD (strictly user-scoped)
# ---------------------------------------------------------------------------

@app.get("/api/conversations")
def list_conversations(request: Request, q: str | None = Query(default=None)) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        stmt = select(Conversation).where(
            Conversation.user_id == user.id,
            Conversation.deleted_at.is_(None),
        )
        if q and q.strip():
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Conversation.title.ilike(like),
                    Conversation.last_message_preview.ilike(like),
                )
            )
        rows = session.execute(stmt.order_by(Conversation.updated_at.desc())).scalars().all()
        tok_by_conv = get_conversations_token_summaries(session, [r.id for r in rows])
        items = []
        for r in rows:
            tok = tok_by_conv.get(r.id) or summarize_token_logs([])
            items.append(
                {
                    "id": r.id,
                    "title": r.title,
                    "last_message_preview": r.last_message_preview or "",
                    "active_resume_id": r.active_resume_id,
                    "category": r.category or "Others",
                    "human_feedback": r.human_feedback,
                    "ai_sentiment": r.ai_sentiment or "neutral",
                    "feedback_source": "Human Provided" if r.human_feedback else "AI Evaluated",
                    "token_summary": tok,
                    "created_at": r.created_at.isoformat() if r.created_at else "",
                    "updated_at": r.updated_at.isoformat() if r.updated_at else "",
                }
            )
    return {"conversations": items}


@app.post("/api/conversations")
def create_conversation(request: Request, payload: ConversationCreate | None = None) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        conv = _create_conversation_row(session, user.id, payload.title if payload else None)
        return {
            "conversation": {
                "id": conv.id,
                "title": conv.title,
                "created_at": conv.created_at.isoformat(),
                "updated_at": conv.updated_at.isoformat(),
            }
        }


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str, request: Request) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        conv = _get_owned_conversation(session, conversation_id, user)
        msg_rows = session.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.seq.asc(), Message.created_at.asc())
        ).scalars().all()
        # Single batched query for all token logs in this conversation (eliminates N+1 queries)
        conv_tok_rows = list(
            session.execute(
                select(TokenUsageLog)
                .where(TokenUsageLog.conversation_id == conv.id)
                .order_by(TokenUsageLog.id.asc())
            ).scalars().all()
        )
        stages_by_msg: dict[str, list[TokenUsageLog]] = {}
        for tr in conv_tok_rows:
            if tr.message_id:
                stages_by_msg.setdefault(tr.message_id, []).append(tr)
        messages = [
            _serialize_message(session, r, serialize_stage_rows(stages_by_msg.get(r.id, [])))
            for r in msg_rows
        ]
        tok_summary = summarize_token_logs(conv_tok_rows)

        resume_info = None
        if conv.active_resume_id:
            r_row = session.execute(
                select(Resume).where(Resume.id == conv.active_resume_id, Resume.user_id == user.id)
            ).scalar_one_or_none()
            if r_row:
                resume_info = {
                    "id": r_row.id,
                    "filename": r_row.filename,
                    "file_size_bytes": r_row.file_size_bytes,
                    "file_ext": r_row.file_ext,
                    "profile": parse_json_safe(r_row.structured_json, {}),
                    "created_at": r_row.created_at.isoformat() if r_row.created_at else "",
                }

        return {
            "conversation": {
                "id": conv.id,
                "title": conv.title,
                "category": conv.category,
                "human_feedback": conv.human_feedback,
                "ai_sentiment": conv.ai_sentiment,
                "ai_sentiment_reason": conv.ai_sentiment_reason or "",
                "feedback_source": "Human Provided" if conv.human_feedback else "AI Evaluated",
                "active_resume": resume_info,
                "token_summary": tok_summary,
                "created_at": conv.created_at.isoformat() if conv.created_at else "",
                "updated_at": conv.updated_at.isoformat() if conv.updated_at else "",
            },
            "messages": messages,
        }


@app.delete("/api/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, request: Request) -> dict[str, Any]:
    cfg = get_settings()
    resume_paths: list[str] = []
    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        conv = _get_owned_conversation(session, conversation_id, user)
        rows = session.execute(select(Resume.storage_path).where(Resume.conversation_id == conv.id)).all()
        resume_paths = [r[0] for r in rows if r[0]]
        # Hard-delete all chat content, resumes, job recommendations, and summaries for privacy,
        # while keeping conversation metadata (category, sentiment, feedback) and token_usage_logs for analytics.
        session.execute(delete(Message).where(Message.conversation_id == conv.id))
        session.execute(delete(Resume).where(Resume.conversation_id == conv.id))
        session.execute(delete(JobRecommendation).where(JobRecommendation.conversation_id == conv.id))
        session.execute(delete(ConversationSummary).where(ConversationSummary.conversation_id == conv.id))
        conv.title = "Deleted chat"
        conv.last_message_preview = ""
        conv.active_resume_id = None
        conv.deleted_at = utc_now()
        conv.updated_at = utc_now()

    for raw_path in resume_paths:
        try:
            p = Path(raw_path)
            if p.exists() and p.resolve().parent == cfg.uploads_dir.resolve():
                p.unlink(missing_ok=True)
        except Exception:
            pass
    return {"deleted": True, "conversation_id": conversation_id}


# ---------------------------------------------------------------------------
# Chat Execution (shared logic for JSON + SSE streaming)
# ---------------------------------------------------------------------------

async def _handle_keyword_job_search(
    session,
    chat_provider,
    mcp: McpJobsClient,
    *,
    conversation_id: str,
    user_id: str,
    assistant_msg_id: str,
    user_message: str,
    intent: str,
    search_keyword: str,
    resume_profile: dict[str, Any] | None,
    cfg,
) -> dict[str, Any]:
    mcp_calls = 0
    if intent == "job_search_recent":
        raw_text = await mcp.call_tool("get_recent_jobs", {})
        mcp_calls += 1
        tool_used = "get_recent_jobs"
    elif intent == "job_search_alumni":
        args: dict[str, Any] = {"topN": 6}
        if search_keyword:
            args["collegeName"] = search_keyword
        raw_text = await mcp.call_tool("get_alumni_jobs", args)
        mcp_calls += 1
        tool_used = f"get_alumni_jobs({search_keyword or 'default'})"
    else:
        kw = search_keyword or "AI Engineer"
        raw_text = await mcp.call_tool("search_jobs_by_keyword", {"keyword": kw, "topN": 6})
        mcp_calls += 1
        tool_used = f"search_jobs_by_keyword({kw})"
        if not parse_mcp_jobs_text(raw_text, tool_used) and " " in kw.strip():
            fallback_kw = kw.strip().split()[0]
            raw_fb = await mcp.call_tool("search_jobs_by_keyword", {"keyword": fallback_kw, "topN": 6})
            mcp_calls += 1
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

    # Zero-extra-LLM summary for crisp keyword job listings (saves latency & tokens!)
    if jobs:
        suffix = (
            " Each card includes a quick fit score against your uploaded resume."
            if resume_profile
            else " Attach your PDF, Word, or TXT resume for personalized skill-gap ranking."
        )
        reply_text = f"Found **{len(jobs)}** active opening(s) on Alumnx Jobs matching your search.{suffix}"
    else:
        reply_text = (
            f"I searched Alumnx Jobs via `{tool_used}`, but found no active openings matching that exact query. "
            "Try another role keyword (like 'AI Engineer', 'Data Scientist', 'React') or upload your resume for personalized matching!"
        )

    # Record MCP call telemetry without inflating LLM tokens
    record_token_usage(
        session,
        conversation_id=conversation_id,
        user_id=user_id,
        message_id=assistant_msg_id,
        stage="mcp_search",
        provider="mcp",
        model=tool_used.split("(")[0],
        input_tokens=0,
        output_tokens=0,
        estimated_cost_usd=0.0,
        actual_cost_usd=0.0,
        usage_source="provider_reported",
        mcp_calls=mcp_calls,
    )
    return {"answer": reply_text, "jobs": jobs, "tool_used": tool_used, "mcp_calls": mcp_calls}


def _aggregate_message_tokens(session, message_id: str) -> dict[str, Any]:
    rows = session.execute(
        select(TokenUsageLog).where(TokenUsageLog.message_id == message_id)
    ).scalars().all()
    return {
        "in_tok": sum(r.input_tokens for r in rows),
        "cached_tok": sum(r.cached_input_tokens for r in rows),
        "write_tok": sum(r.cache_write_tokens for r in rows),
        "out_tok": sum(r.output_tokens for r in rows),
        "reason_tok": sum(r.reasoning_tokens for r in rows),
        "tot_tok": sum(r.total_tokens for r in rows),
        "est_cost": round(sum(r.estimated_cost_usd for r in rows), 6),
        "act_cost": round(sum(r.actual_cost_usd for r in rows), 6),
    }


def _enforce_llm_guardrails(session, user: User, client_ip: str, bucket_prefix: str, cfg) -> None:
    """Apply per-user, per-IP, and global daily spend circuit breakers (admins exempt from global cap)."""
    user_limit = cfg.rate_limit_guest_per_min if user.is_guest else cfg.rate_limit_chat_per_min
    check_rate_limit(session, bucket_key=f"{bucket_prefix}:{user.id}", limit_per_minute=user_limit)

    if user.role != "admin":
        check_rate_limit(
            session,
            bucket_key=f"llm_ip_min:{client_ip}",
            limit_per_minute=cfg.rate_limit_chat_ip_per_min,
            window_seconds=60,
            detail="Too many requests from this network. Please wait a moment and try again.",
        )
        check_rate_limit(
            session,
            bucket_key=f"llm_ip_day:{client_ip}",
            limit_per_minute=cfg.rate_limit_chat_ip_per_day,
            window_seconds=86400,
            detail="Daily request limit reached for this network. Please try again tomorrow.",
        )
        if cfg.daily_global_cost_limit_usd > 0:
            day_start = utc_now().replace(hour=0, minute=0, second=0, microsecond=0)
            est_today, act_today = session.execute(
                select(
                    func.coalesce(func.sum(TokenUsageLog.estimated_cost_usd), 0.0),
                    func.coalesce(func.sum(TokenUsageLog.actual_cost_usd), 0.0),
                ).where(TokenUsageLog.created_at >= day_start)
            ).one()
            spent_today = float(act_today) if float(act_today) > 0 else float(est_today)
            if spent_today >= cfg.daily_global_cost_limit_usd:
                raise HTTPException(
                    status_code=429,
                    detail="Daily usage budget reached. Please try again tomorrow.",
                )


def _prepare_chat_turn(session, user: User, payload: ChatRequest, cfg, client_ip: str = "local"):
    _enforce_llm_guardrails(session, user, client_ip, "chat", cfg)

    user_text = payload.message.strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    if cfg.max_user_message_chars > 0 and len(user_text) > cfg.max_user_message_chars:
        raise HTTPException(
            status_code=400,
            detail=f"Message is too long (max {cfg.max_user_message_chars:,} characters).",
        )

    if payload.conversation_id:
        conv = _get_owned_conversation(session, payload.conversation_id, user)
    else:
        conv = _create_conversation_row(session, user.id, "New Chat")

    prior_rows = session.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.seq.asc(), Message.created_at.asc())
    ).scalars().all()
    history = [{"role": r.role, "content": r.content} for r in prior_rows]
    next_seq = (prior_rows[-1].seq + 1) if prior_rows else 1

    resume_profile = None
    resume_raw_text = ""
    jobs_context = None
    if conv.active_resume_id:
        r_row = session.execute(
            select(Resume).where(Resume.id == conv.active_resume_id, Resume.user_id == user.id)
        ).scalar_one_or_none()
        if r_row:
            resume_raw_text = r_row.raw_text
            resume_profile = parse_json_safe(r_row.structured_json, None)
        j_row = session.execute(
            select(JobRecommendation)
            .where(JobRecommendation.conversation_id == conv.id)
            .order_by(JobRecommendation.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if j_row:
            jobs_context = parse_json_safe(j_row.jobs_json, None)

    now_u = utc_now()
    user_msg = Message(
        id=str(uuid.uuid4()),
        conversation_id=conv.id,
        role="user",
        content=user_text,
        message_type="text",
        seq=next_seq,
        created_at=now_u,
    )
    asst_msg = Message(
        id=str(uuid.uuid4()),
        conversation_id=conv.id,
        role="assistant",
        content="",
        message_type="kb_answer",
        seq=next_seq + 1,
        created_at=utc_now(),
    )
    session.add(user_msg)
    session.add(asst_msg)
    session.flush()
    return conv, user_msg, asst_msg, history, resume_raw_text, resume_profile, jobs_context


def _finalize_chat_turn(
    session,
    *,
    conv: Conversation,
    user_msg: Message,
    asst_msg: Message,
    cat_res: dict[str, Any],
    sent_res: dict[str, Any],
    answer_text: str,
    msg_type: str,
    citations: list[dict[str, Any]],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    msg_tok = _aggregate_message_tokens(session, asst_msg.id)
    user_msg.question_category = cat_res["category"]
    asst_msg.content = answer_text
    asst_msg.message_type = msg_type
    asst_msg.citations_json = json.dumps(citations)
    asst_msg.metadata_json = json.dumps(metadata)
    asst_msg.question_category = cat_res["category"]
    asst_msg.ai_sentiment = sent_res["sentiment"]
    asst_msg.ai_sentiment_reason = sent_res["reason"]
    asst_msg.input_tokens = msg_tok["in_tok"]
    asst_msg.cached_input_tokens = msg_tok["cached_tok"]
    asst_msg.cache_write_tokens = msg_tok["write_tok"]
    asst_msg.output_tokens = msg_tok["out_tok"]
    asst_msg.reasoning_tokens = msg_tok["reason_tok"]
    asst_msg.total_tokens = msg_tok["tot_tok"]
    asst_msg.estimated_cost_usd = msg_tok["est_cost"]
    asst_msg.actual_cost_usd = msg_tok["act_cost"]

    if conv.title in ("", "New Chat"):
        new_title = _derive_descriptive_title(
            user_msg.content, cat_res["category"], cat_res["intent"], cat_res["search_keyword"]
        )
        if new_title:
            conv.title = new_title
    conv.last_message_preview = _plain_preview(answer_text, 90)
    conv.category = cat_res["category"]
    conv.ai_sentiment = sent_res["sentiment"]
    conv.ai_sentiment_reason = sent_res["reason"]
    conv.updated_at = utc_now()
    session.flush()

    return {
        "conversation_id": conv.id,
        "user_message": _serialize_message(session, user_msg),
        "assistant_message": _serialize_message(session, asst_msg),
        "conversation_tokens": get_conversation_token_summary(session, conv.id),
    }


@app.post("/api/chat")
async def chat(payload: ChatRequest, request: Request) -> dict[str, Any]:
    cfg = get_settings()
    chat_provider = create_chat_provider(cfg)
    embedder = create_embedding_provider(cfg)
    mcp = McpJobsClient(cfg)

    try:
        await chat_provider.health_check()
        if cfg.auto_index_kb_on_startup:
            await ensure_kb_indexed(embedder, cfg)
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        conv, user_msg, asst_msg, history, resume_raw_text, resume_profile, jobs_context = (
            _prepare_chat_turn(session, user, payload, cfg, _client_ip(request))
        )
        try:
            cat_res = await categorize_question(
                session,
                chat_provider,
                conversation_id=conv.id,
                user_id=user.id,
                message_id=asst_msg.id,
                user_message=user_msg.content,
                settings=cfg,
            )
            intent = cat_res["intent"]
            sub_tasks = cat_res.get("sub_tasks") or [{"intent": intent, "query": cat_res["search_keyword"] or user_msg.content}]
            citations: list[dict[str, Any]] = []
            metadata: dict[str, Any] = {"category": cat_res["category"], "routed_by": cat_res.get("routed_by", "deterministic")}
            msg_type = "kb_answer"
            all_grounded = True

            if len(sub_tasks) > 1:
                answer_sections: list[str] = []
                all_jobs: list[dict[str, Any]] = []
                seen_urls: set[str] = set()
                seen_pages: set[int] = set()
                tool_trace: list[str] = []
                for st in sub_tasks[:3]:
                    st_intent, st_query = st["intent"], st["query"]
                    if st_intent in {"job_search_keyword", "job_search_recent", "job_search_alumni"}:
                        try:
                            j_res = await _handle_keyword_job_search(
                                session, chat_provider, mcp,
                                conversation_id=conv.id, user_id=user.id,
                                assistant_msg_id=asst_msg.id, user_message=user_msg.content,
                                intent=st_intent, search_keyword=st_query,
                                resume_profile=resume_profile, cfg=cfg,
                            )
                            tool_trace.append(j_res["tool_used"])
                            answer_sections.append(j_res["answer"])
                            for j in j_res["jobs"]:
                                if j["apply_url"] not in seen_urls:
                                    seen_urls.add(j["apply_url"])
                                    all_jobs.append(j)
                        except McpError as exc:
                            answer_sections.append(f"Unable to query Alumnx Jobs MCP right now: {exc}")
                    elif st_intent == "job_match_resume":
                        if resume_raw_text and resume_profile:
                            try:
                                ranked = await mcp.discover_and_rank_jobs(
                                    session, chat_provider,
                                    conversation_id=conv.id, user_id=user.id,
                                    message_id=asst_msg.id, resume_text=resume_raw_text,
                                    profile=resume_profile, preference_note=st_query,
                                )
                                tool_trace.append("discover_and_rank_jobs")
                                for j in ranked["jobs"]:
                                    if j["apply_url"] not in seen_urls:
                                        seen_urls.add(j["apply_url"])
                                        all_jobs.append(j)
                            except McpError as exc:
                                answer_sections.append(f"Unable to query Alumnx Jobs MCP right now: {exc}")
                        else:
                            answer_sections.append("Attach your PDF or Word resume using the paperclip button to match jobs.")
                    else:
                        rag_res = await answer_with_rag(
                            session, chat_provider, embedder,
                            conversation_id=conv.id, user_id=user.id,
                            message_id=asst_msg.id, user_message=st_query,
                            history=history, resume_context=resume_profile,
                            jobs_context=jobs_context, settings=cfg,
                        )
                        tool_trace.append("search_knowledge_base")
                        answer_sections.append(rag_res["answer"])
                        all_grounded = all_grounded and bool(rag_res["grounded"])
                        for c in rag_res["citations"]:
                            if c["page_number"] not in seen_pages:
                                seen_pages.add(c["page_number"])
                                citations.append(c)

                answer_text = "\n\n".join(s for s in answer_sections if s)
                if all_jobs:
                    msg_type = "job_recommendations"
                    metadata["jobs"] = all_jobs
                metadata["grounded"] = all_grounded
                metadata["tool_trace"] = tool_trace
            elif intent in {"job_search_keyword", "job_search_recent", "job_search_alumni"}:
                try:
                    j_res = await _handle_keyword_job_search(
                        session, chat_provider, mcp,
                        conversation_id=conv.id, user_id=user.id,
                        assistant_msg_id=asst_msg.id, user_message=user_msg.content,
                        intent=intent, search_keyword=cat_res["search_keyword"],
                        resume_profile=resume_profile, cfg=cfg,
                    )
                    answer_text = j_res["answer"]
                    msg_type = "job_recommendations"
                    metadata["jobs"] = j_res["jobs"]
                    metadata["mcp_tool"] = j_res["tool_used"]
                except McpError as exc:
                    answer_text = f"Unable to query Alumnx Jobs MCP right now: {exc}"
            elif intent == "job_match_resume":
                if resume_raw_text and resume_profile:
                    try:
                        ranked = await mcp.discover_and_rank_jobs(
                            session, chat_provider,
                            conversation_id=conv.id, user_id=user.id,
                            message_id=asst_msg.id, resume_text=resume_raw_text,
                            profile=resume_profile, preference_note=user_msg.content,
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
                    session, chat_provider, embedder,
                    conversation_id=conv.id, user_id=user.id,
                    message_id=asst_msg.id, user_message=user_msg.content,
                    history=history, resume_context=resume_profile,
                    jobs_context=jobs_context, settings=cfg,
                )
                answer_text = rag_res["answer"]
                citations = rag_res["citations"]
                all_grounded = bool(rag_res["grounded"])
                metadata["grounded"] = all_grounded

            sent_res = await evaluate_sentiment(
                session, chat_provider,
                conversation_id=conv.id, user_id=user.id,
                message_id=asst_msg.id, history=history,
                latest_user=user_msg.content, latest_assistant=answer_text,
                grounded=all_grounded, settings=cfg,
            )
            return _finalize_chat_turn(
                session, conv=conv, user_msg=user_msg, asst_msg=asst_msg,
                cat_res=cat_res, sent_res=sent_res, answer_text=answer_text,
                msg_type=msg_type, citations=citations, metadata=metadata,
            )
        except ProviderUnavailableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/chat/stream")
async def chat_stream(payload: ChatRequest, request: Request) -> StreamingResponse:
    """Server-Sent Events endpoint streaming assistant deltas + final persisted turn metadata."""
    cfg = get_settings()
    chat_provider = create_chat_provider(cfg)
    embedder = create_embedding_provider(cfg)
    mcp = McpJobsClient(cfg)

    try:
        await chat_provider.health_check()
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    async def event_gen() -> AsyncIterator[str]:
        def _sse(event: str, data: dict[str, Any]) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        try:
            with orm_session(cfg) as session:
                user = require_user(request, session, cfg)
                conv, user_msg, asst_msg, history, resume_raw_text, resume_profile, jobs_context = (
                    _prepare_chat_turn(session, user, payload, cfg)
                )
                yield _sse("start", {"conversation_id": conv.id, "user_message": _serialize_message(session, user_msg)})

                cat_res = await categorize_question(
                    session, chat_provider,
                    conversation_id=conv.id, user_id=user.id,
                    message_id=asst_msg.id, user_message=user_msg.content, settings=cfg,
                )
                intent = cat_res["intent"]
                sub_tasks = cat_res.get("sub_tasks") or [{"intent": intent, "query": cat_res["search_keyword"] or user_msg.content}]
                citations: list[dict[str, Any]] = []
                metadata: dict[str, Any] = {"category": cat_res["category"], "routed_by": cat_res.get("routed_by", "deterministic")}
                msg_type = "kb_answer"
                all_grounded = True
                answer_text = ""

                if len(sub_tasks) == 1 and intent == "kb_qa":
                    async for kind, item in stream_answer_with_rag(
                        session, chat_provider, embedder,
                        conversation_id=conv.id, user_id=user.id,
                        message_id=asst_msg.id, user_message=user_msg.content,
                        history=history, resume_context=resume_profile,
                        jobs_context=jobs_context, settings=cfg,
                    ):
                        if kind == "delta":
                            yield _sse("delta", {"text": str(item)})
                        elif kind == "final":
                            answer_text = item["answer"]
                            citations = item["citations"]
                            all_grounded = bool(item["grounded"])
                            metadata["grounded"] = all_grounded
                else:
                    # Run structured job/compound workflow then emit text as a single delta
                    if len(sub_tasks) > 1:
                        sections: list[str] = []
                        all_jobs: list[dict[str, Any]] = []
                        seen_urls: set[str] = set()
                        seen_pages: set[int] = set()
                        tool_trace: list[str] = []
                        for st in sub_tasks[:3]:
                            st_intent, st_query = st["intent"], st["query"]
                            if st_intent in {"job_search_keyword", "job_search_recent", "job_search_alumni"}:
                                try:
                                    j_res = await _handle_keyword_job_search(
                                        session, chat_provider, mcp,
                                        conversation_id=conv.id, user_id=user.id,
                                        assistant_msg_id=asst_msg.id, user_message=user_msg.content,
                                        intent=st_intent, search_keyword=st_query,
                                        resume_profile=resume_profile, cfg=cfg,
                                    )
                                    tool_trace.append(j_res["tool_used"])
                                    sections.append(j_res["answer"])
                                    for j in j_res["jobs"]:
                                        if j["apply_url"] not in seen_urls:
                                            seen_urls.add(j["apply_url"])
                                            all_jobs.append(j)
                                except McpError as exc:
                                    sections.append(f"Unable to query Alumnx Jobs MCP right now: {exc}")
                            elif st_intent == "job_match_resume":
                                if resume_raw_text and resume_profile:
                                    try:
                                        ranked = await mcp.discover_and_rank_jobs(
                                            session, chat_provider,
                                            conversation_id=conv.id, user_id=user.id,
                                            message_id=asst_msg.id, resume_text=resume_raw_text,
                                            profile=resume_profile, preference_note=st_query,
                                        )
                                        tool_trace.append("discover_and_rank_jobs")
                                        for j in ranked["jobs"]:
                                            if j["apply_url"] not in seen_urls:
                                                seen_urls.add(j["apply_url"])
                                                all_jobs.append(j)
                                    except McpError as exc:
                                        sections.append(f"Unable to query Alumnx Jobs MCP right now: {exc}")
                                else:
                                    sections.append("Attach your PDF, Word, or TXT resume using the paperclip button to match jobs.")
                            else:
                                rag_res = await answer_with_rag(
                                    session, chat_provider, embedder,
                                    conversation_id=conv.id, user_id=user.id,
                                    message_id=asst_msg.id, user_message=st_query,
                                    history=history, resume_context=resume_profile,
                                    jobs_context=jobs_context, settings=cfg,
                                )
                                tool_trace.append("search_knowledge_base")
                                sections.append(rag_res["answer"])
                                all_grounded = all_grounded and bool(rag_res["grounded"])
                                for c in rag_res["citations"]:
                                    if c["page_number"] not in seen_pages:
                                        seen_pages.add(c["page_number"])
                                        citations.append(c)
                        answer_text = "\n\n".join(s for s in sections if s)
                        if all_jobs:
                            msg_type = "job_recommendations"
                            metadata["jobs"] = all_jobs
                        metadata["grounded"] = all_grounded
                        metadata["tool_trace"] = tool_trace
                    elif intent in {"job_search_keyword", "job_search_recent", "job_search_alumni"}:
                        try:
                            j_res = await _handle_keyword_job_search(
                                session, chat_provider, mcp,
                                conversation_id=conv.id, user_id=user.id,
                                assistant_msg_id=asst_msg.id, user_message=user_msg.content,
                                intent=intent, search_keyword=cat_res["search_keyword"],
                                resume_profile=resume_profile, cfg=cfg,
                            )
                            answer_text = j_res["answer"]
                            msg_type = "job_recommendations"
                            metadata["jobs"] = j_res["jobs"]
                            metadata["mcp_tool"] = j_res["tool_used"]
                        except McpError as exc:
                            answer_text = f"Unable to query Alumnx Jobs MCP right now: {exc}"
                    elif intent == "job_match_resume":
                        if resume_raw_text and resume_profile:
                            try:
                                ranked = await mcp.discover_and_rank_jobs(
                                    session, chat_provider,
                                    conversation_id=conv.id, user_id=user.id,
                                    message_id=asst_msg.id, resume_text=resume_raw_text,
                                    profile=resume_profile, preference_note=user_msg.content,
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
                    yield _sse("delta", {"text": answer_text})

                sent_res = await evaluate_sentiment(
                    session, chat_provider,
                    conversation_id=conv.id, user_id=user.id,
                    message_id=asst_msg.id, history=history,
                    latest_user=user_msg.content, latest_assistant=answer_text,
                    grounded=all_grounded, settings=cfg,
                )
                done_payload = _finalize_chat_turn(
                    session, conv=conv, user_msg=user_msg, asst_msg=asst_msg,
                    cat_res=cat_res, sent_res=sent_res, answer_text=answer_text,
                    msg_type=msg_type, citations=citations, metadata=metadata,
                )
                yield _sse("done", done_payload)
        except HTTPException as exc:
            yield _sse("error", {"detail": str(exc.detail)})
        except ProviderUnavailableError as exc:
            yield _sse("error", {"detail": str(exc)})
        except Exception:
            yield _sse("error", {"detail": "An unexpected error occurred while generating the response."})

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# Resume Analysis & Job Matching (in-memory, signature-validated, PDF-aligned)
# ---------------------------------------------------------------------------

@app.post("/api/conversations/{conversation_id}/resume")
async def upload_resume(
    conversation_id: str,
    request: Request,
    file: UploadFile = File(...),
    note: str = Form(default=""),
) -> dict[str, Any]:
    cfg = get_settings()
    chat_provider = create_chat_provider(cfg)
    mcp = McpJobsClient(cfg)
    clean_note = note.strip()[:500]

    filename = Path(file.filename or "resume.pdf").name
    raw_bytes = await file.read()
    try:
        ext = validate_resume_bytes(filename, raw_bytes, cfg.max_upload_bytes)
    except ValueError as exc:
        code = 413 if "size limit" in str(exc).lower() else 400
        raise HTTPException(status_code=code, detail=str(exc)) from exc

    try:
        await chat_provider.health_check()
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        resume_text = extract_text_from_resume_bytes(raw_bytes, ext)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse resume text ({type(exc).__name__}).") from exc

    if len(resume_text.strip()) < 30:
        detail = (
            "Flattened or scanned image-only PDFs are not supported. "
            "Please upload a text-based PDF, Word (.docx, .doc), or Text (.txt) resume."
            if ext == ".pdf"
            else "Very little readable text was found in this file. Please upload a text-based PDF, Word (.docx, .doc), or Text (.txt) resume."
        )
        raise HTTPException(status_code=400, detail=detail)

    file_sha = hashlib.sha256(raw_bytes).hexdigest()
    resume_id = str(uuid.uuid4())
    storage_path = ""
    if not cfg.is_serverless:
        safe_path = cfg.uploads_dir / f"{resume_id}{ext}"
        safe_path.write_bytes(raw_bytes)
        storage_path = str(safe_path)

    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        _enforce_llm_guardrails(session, user, _client_ip(request), "resume", cfg)
        conv = _get_owned_conversation(session, conversation_id, user)

        last_seq = session.execute(
            select(func.max(Message.seq)).where(Message.conversation_id == conv.id)
        ).scalar() or 0
        is_first = last_seq == 0

        now_u = utc_now()
        now_a = utc_now()
        user_meta = {
            "filename": filename,
            "file_size_bytes": len(raw_bytes),
            "file_ext": ext,
            "note": clean_note,
        }
        user_msg = Message(
            id=str(uuid.uuid4()),
            conversation_id=conv.id,
            role="user",
            content=clean_note if clean_note else f"Uploaded resume: {filename}",
            message_type="resume_upload",
            metadata_json=json.dumps(user_meta),
            question_category="Job Opportunities",
            seq=last_seq + 1,
            created_at=now_u,
        )
        asst_msg = Message(
            id=str(uuid.uuid4()),
            conversation_id=conv.id,
            role="assistant",
            content="",
            message_type="job_recommendations",
            question_category="Job Opportunities",
            seq=last_seq + 2,
            created_at=now_a,
        )
        session.add(user_msg)
        session.add(asst_msg)
        session.flush()

        try:
            # Reuse cached structured profile when the same user uploads the exact same file (sha256 match)
            cached_resume = session.execute(
                select(Resume)
                .where(Resume.user_id == user.id, Resume.file_sha256 == file_sha)
                .order_by(Resume.created_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            cached_profile = parse_json_safe(cached_resume.structured_json, None) if cached_resume else None

            if isinstance(cached_profile, dict) and cached_profile.get("skills"):
                profile = cached_profile
            else:
                profile = await analyze_resume_with_provider(
                    session,
                    chat_provider,
                    conversation_id=conv.id,
                    user_id=user.id,
                    message_id=asst_msg.id,
                    resume_text=resume_text,
                    settings=cfg,
                )
            resume_row = Resume(
                id=resume_id,
                conversation_id=conv.id,
                user_id=user.id,
                filename=filename,
                file_size_bytes=len(raw_bytes),
                file_ext=ext,
                file_sha256=file_sha,
                storage_path=storage_path,
                raw_text=resume_text,
                structured_json=json.dumps(profile),
                created_at=now_u,
            )
            session.add(resume_row)
            session.flush()

            mcp_error_msg = None
            ranked_jobs: list[dict[str, Any]] = []
            try:
                rank_res = await mcp.discover_and_rank_jobs(
                    session,
                    chat_provider,
                    conversation_id=conv.id,
                    user_id=user.id,
                    message_id=asst_msg.id,
                    resume_text=resume_text,
                    profile=profile,
                    preference_note=clean_note,
                    top_n=6,
                )
                ranked_jobs = rank_res["jobs"]
            except McpError as exc:
                mcp_error_msg = str(exc)

            if ranked_jobs:
                session.add(
                    JobRecommendation(
                        id=str(uuid.uuid4()),
                        conversation_id=conv.id,
                        resume_id=resume_id,
                        message_id=asst_msg.id,
                        jobs_json=json.dumps(ranked_jobs),
                        created_at=now_a,
                    )
                )
                ft_yrs = profile.get('full_time_experience_years', profile.get('experience_years', 0))
                intern_mo = profile.get('internship_months') or 0
                exp_summary = (
                    f"{ft_yrs:g} yrs full-time, {intern_mo:g} mo internship"
                    if intern_mo > 0
                    else f"{ft_yrs:g} yrs full-time experience"
                )
                summary_reply = (
                    f"Thanks for sharing **{filename}**! I analyzed your profile "
                    f"({exp_summary}, {len(profile.get('skills', []))} key skills) "
                    f"and ranked the top **{len(ranked_jobs)}** matching opportunities from Alumnx Jobs below."
                )
            elif mcp_error_msg:
                summary_reply = (
                    f"I analyzed **{filename}**, but could not fetch live openings from Alumnx Jobs: {mcp_error_msg}"
                )
            else:
                summary_reply = (
                    f"I analyzed **{filename}** and queried Alumnx Jobs, but found no active openings matching these skills right now."
                )

            sent_res = await evaluate_sentiment(
                session, chat_provider,
                conversation_id=conv.id, user_id=user.id,
                message_id=asst_msg.id, history=[],
                latest_user=f"Uploaded resume {filename}", latest_assistant=summary_reply,
                grounded=bool(ranked_jobs or not mcp_error_msg), settings=cfg,
            )

            msg_tok = _aggregate_message_tokens(session, asst_msg.id)
            asst_msg.content = summary_reply
            asst_msg.metadata_json = json.dumps(
                {
                    "resume_id": resume_id,
                    "filename": filename,
                    "profile": profile,
                    "jobs": ranked_jobs,
                    "mcp_error": mcp_error_msg,
                }
            )
            asst_msg.ai_sentiment = sent_res["sentiment"]
            asst_msg.ai_sentiment_reason = sent_res["reason"]
            asst_msg.input_tokens = msg_tok["in_tok"]
            asst_msg.cached_input_tokens = msg_tok["cached_tok"]
            asst_msg.cache_write_tokens = msg_tok["write_tok"]
            asst_msg.output_tokens = msg_tok["out_tok"]
            asst_msg.reasoning_tokens = msg_tok["reason_tok"]
            asst_msg.total_tokens = msg_tok["tot_tok"]
            asst_msg.estimated_cost_usd = msg_tok["est_cost"]
            asst_msg.actual_cost_usd = msg_tok["act_cost"]

            if is_first or conv.title in ("", "New Chat") or conv.title.startswith("Resume:"):
                cand_name = profile.get("candidate_name") or filename
                top_role = (profile.get("target_roles") or ["Role Match"])[0]
                conv.title = f"Resume: {cand_name} · {top_role}"[:60]
            conv.active_resume_id = resume_id
            conv.last_message_preview = (
                f"Matched {len(ranked_jobs)} jobs for {filename}"
                if not mcp_error_msg
                else f"Analyzed {filename} (MCP unavailable)"
            )
            conv.category = "Job Opportunities"
            conv.ai_sentiment = sent_res["sentiment"]
            conv.ai_sentiment_reason = sent_res["reason"]
            conv.updated_at = now_a
            session.flush()

            return {
                "conversation_id": conv.id,
                "user_message": _serialize_message(session, user_msg),
                "assistant_message": _serialize_message(session, asst_msg),
                "conversation_tokens": get_conversation_token_summary(session, conv.id),
            }
        except ProviderUnavailableError as exc:
            if storage_path:
                Path(storage_path).unlink(missing_ok=True)
            raise HTTPException(status_code=503, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Feedback & Analytics
# ---------------------------------------------------------------------------

@app.post("/api/messages/{message_id}/feedback")
def submit_feedback(message_id: str, payload: FeedbackRequest, request: Request) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        msg = session.execute(select(Message).where(Message.id == message_id)).scalar_one_or_none()
        if msg is None:
            raise HTTPException(status_code=404, detail="Message not found.")
        conv = _get_owned_conversation(session, msg.conversation_id, user)
        if msg.role != "assistant":
            raise HTTPException(status_code=400, detail="Feedback can only be attached to assistant messages.")

        msg.human_feedback = payload.feedback
        conv.human_feedback = payload.feedback
        conv.updated_at = utc_now()
        session.flush()
        return {"message": _serialize_message(session, msg)}


@app.get("/api/analytics")
def analytics_dashboard(
    request: Request,
    days: int | None = Query(default=None, ge=1, le=365),
) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        user = require_user(request, session, cfg)
        # Admins view global analytics; guests & regular users view LIVE analytics scoped to their own workspace
        scope_user_id = None if user.role == "admin" else user.id
        summary = get_analytics_summary(session, days=days, user_id=scope_user_id)
        if user.is_guest:
            summary["data_label"] = "Live Guest Workspace Analytics (seeded sample + your chats)"
        return summary


@app.get("/api/analytics/demo")
def analytics_demo(request: Request) -> dict[str, Any]:
    cfg = get_settings()
    with orm_session(cfg) as session:
        require_user(request, session, cfg)
    return get_demo_analytics_summary()
