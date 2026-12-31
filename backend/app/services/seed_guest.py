"""Seed realistic, multi-turn sample conversations for new guest sessions.

Loads transcripts captured from live GPT-6 Luna (reasoning.effort='none'),
OpenAI text-embedding-3-small (Neon KB), and read-only Alumnx Jobs MCP
(stored in guest_seed_data.json with zero secrets).

Uses batched inserts (4 flushes total instead of ~70) so creating a new
isolated guest workspace over remote Neon PostgreSQL stays fast.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db_models import Conversation, JobRecommendation, Message, Resume, TokenUsageLog, User

_SEED_FILE = Path(__file__).resolve().parent / "guest_seed_data.json"


def _load_seed_conversations() -> list[dict[str, Any]]:
    if not _SEED_FILE.exists():
        return []
    return json.loads(_SEED_FILE.read_text(encoding="utf-8"))


def seed_guest_workspace(session: Session, user: User, settings: Settings | None = None) -> None:
    """Populate a brand-new isolated guest session with 6 multi-turn GPT-6 Luna conversations."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    is_local_ollama = cfg.ai_provider == "ollama"

    seed_convs = _load_seed_conversations()
    if not seed_convs:
        return

    conv_rows: list[Conversation] = []
    resume_rows: list[Resume] = []
    msg_rows: list[Message] = []
    job_rec_rows: list[JobRecommendation] = []
    token_rows: list[TokenUsageLog] = []

    for spec in seed_convs:
        days_ago = float(spec.get("days_ago", 1.0))
        conv_start = now - timedelta(days=days_ago)
        messages = spec.get("messages", [])
        last_offset_mins = max((int(m.get("offset_mins", 0)) for m in messages), default=0)
        conv_end = conv_start + timedelta(minutes=last_offset_mins)

        conv_id = str(uuid.uuid4())
        resume_id: str | None = None
        resume_spec = spec.get("resume")
        if resume_spec:
            resume_id = str(uuid.uuid4())
            resume_rows.append(
                Resume(
                    id=resume_id,
                    conversation_id=conv_id,
                    user_id=user.id,
                    filename=resume_spec["filename"],
                    file_size_bytes=int(resume_spec.get("file_size_bytes", 84210)),
                    file_ext=resume_spec.get("file_ext", ".pdf"),
                    file_sha256="demo-synthetic-resume",
                    storage_path="",
                    raw_text=resume_spec.get("raw_text", ""),
                    structured_json=json.dumps(resume_spec.get("structured_profile", {})),
                    created_at=conv_start,
                )
            )

        conv_rows.append(
            Conversation(
                id=conv_id,
                user_id=user.id,
                title=spec["title"],
                last_message_preview=spec.get("last_message_preview", ""),
                category=spec.get("category", "General Inquiry"),
                human_feedback=spec.get("human_feedback"),
                ai_sentiment=spec.get("ai_sentiment"),
                ai_sentiment_reason=spec.get("ai_sentiment_reason"),
                active_resume_id=None,
                created_at=conv_start,
                updated_at=conv_end,
            )
        )
        # Attach active_resume_id after resumes exist (avoid circular FK on initial insert)
        conv_active_resume_pair = (conv_rows[-1], resume_id) if resume_id else None

        for idx, m in enumerate(messages, start=1):
            msg_ts = conv_start + timedelta(minutes=int(m.get("offset_mins", 0)))
            msg_id = str(uuid.uuid4())
            meta_json = m.get("metadata_json") or "{}"

            if resume_id and m.get("message_type") == "job_recommendations":
                try:
                    meta_obj = json.loads(meta_json)
                    meta_obj["resume_id"] = resume_id
                    meta_json = json.dumps(meta_obj)
                except Exception:
                    pass

            est_cost = float(m.get("estimated_cost_usd", 0.0))
            act_cost = 0.0 if is_local_ollama else float(m.get("actual_cost_usd", est_cost))
            in_tok = int(m.get("input_tokens", 0))
            out_tok = int(m.get("output_tokens", 0))

            msg_rows.append(
                Message(
                    id=msg_id,
                    conversation_id=conv_id,
                    role=m["role"],
                    content=m.get("content", ""),
                    message_type=m.get("message_type", "text"),
                    citations_json=json.dumps(m.get("citations", [])) if m.get("citations") else "[]",
                    metadata_json=meta_json,
                    question_category=m.get("question_category", spec.get("category")),
                    human_feedback=m.get("human_feedback"),
                    ai_sentiment=m.get("ai_sentiment"),
                    ai_sentiment_reason=m.get("ai_sentiment_reason"),
                    input_tokens=in_tok,
                    cached_input_tokens=int(m.get("cached_input_tokens", 0)),
                    cache_write_tokens=int(m.get("cache_write_tokens", 0)),
                    output_tokens=out_tok,
                    total_tokens=in_tok + out_tok,
                    estimated_cost_usd=est_cost,
                    actual_cost_usd=act_cost,
                    seq=idx,
                    created_at=msg_ts,
                )
            )

            if resume_id and m.get("message_type") == "job_recommendations" and spec.get("jobs"):
                job_rec_rows.append(
                    JobRecommendation(
                        id=str(uuid.uuid4()),
                        conversation_id=conv_id,
                        resume_id=resume_id,
                        message_id=msg_id,
                        jobs_json=json.dumps(spec["jobs"]),
                        created_at=msg_ts,
                    )
                )

            for tl in m.get("token_logs", []):
                tl_in = max(0, int(tl.get("input_tokens", 0)))
                tl_cached = min(tl_in, max(0, int(tl.get("cached_input_tokens", 0))))
                tl_write = min(max(0, tl_in - tl_cached), max(0, int(tl.get("cache_write_tokens", 0))))
                tl_uncached = max(0, tl_in - tl_cached - tl_write)
                tl_out = max(0, int(tl.get("output_tokens", 0)))
                tl_est = float(tl.get("estimated_cost_usd", 0.0))
                tl_act = 0.0 if is_local_ollama else float(tl.get("actual_cost_usd", tl_est))
                token_rows.append(
                    TokenUsageLog(
                        conversation_id=conv_id,
                        user_id=user.id,
                        message_id=msg_id,
                        stage=tl.get("stage", "rag_answer"),
                        provider=tl.get("provider", "openai"),
                        model=tl.get("model", "gpt-6-luna"),
                        input_tokens=tl_in,
                        uncached_input_tokens=tl_uncached,
                        cached_input_tokens=tl_cached,
                        cache_write_tokens=tl_write,
                        output_tokens=tl_out,
                        reasoning_tokens=max(0, int(tl.get("reasoning_tokens", 0))),
                        total_tokens=tl_in + tl_out,
                        estimated_cost_usd=tl_est,
                        actual_cost_usd=tl_act,
                        usage_source="provider_reported",
                        duration_ms=int(tl.get("duration_ms", 0)),
                        mcp_calls=int(tl.get("mcp_calls", 0)),
                        created_at=msg_ts,
                    )
                )

        if conv_active_resume_pair:
            conv_active_resume_pair[0].active_resume_id = conv_active_resume_pair[1]

    # Batched FK-ordered flushes (minimal round trips to remote Neon Postgres)
    pending_active = {c.id: c.active_resume_id for c in conv_rows if c.active_resume_id}
    for c in conv_rows:
        c.active_resume_id = None
    session.add_all(conv_rows)
    session.flush()

    if resume_rows:
        session.add_all(resume_rows)
        session.flush()
        for c in conv_rows:
            if c.id in pending_active:
                c.active_resume_id = pending_active[c.id]

    if msg_rows:
        session.add_all(msg_rows)
        session.flush()

    if job_rec_rows:
        session.add_all(job_rec_rows)
    if token_rows:
        session.add_all(token_rows)
    session.flush()
