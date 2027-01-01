"""Question categorization (deterministic-first), AI sentiment evaluation, and analytics aggregation."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database import record_token_usage
from ..db_models import Conversation, Message, Resume, TokenUsageLog
from .pricing import calculate_billable_cost, serialize_pricing_registry
from .providers.base import LLMProvider, parse_json_content
from .rag import GREETING_PATTERNS

QUESTION_CATEGORIES = [
    "Programs & Courses",
    "Job Opportunities",
    "Admission & Cohorts",
    "Career Guidance",
    "Projects & Success Stories",
    "Others",
]

POSITIVE_HINTS = re.compile(
    r"\b(thank you|thanks|awesome|great|perfect|helpful|amazing|love it|nice|good answer|super)\b",
    re.IGNORECASE,
)
NEGATIVE_HINTS = re.compile(
    r"\b(wrong|bad|terrible|useless|frustrat|confused|not helpful|disappoint|hate|broken|sucks|doesn'?t work)\b",
    re.IGNORECASE,
)


def _deterministic_category_and_intent(user_message: str) -> tuple[str | None, str | None, str]:
    """Deterministic routing rules to avoid unnecessary LLM calls on obvious intents."""
    low = (user_message or "").lower().strip()

    if GREETING_PATTERNS.match(low):
        return "Others", "kb_qa", ""

    if re.search(r"\b(recent|latest|newest)\s+(jobs|roles|openings)\b", low):
        return "Job Opportunities", "job_search_recent", ""
    if re.search(r"\balumni\s+(jobs|roles|openings)\b", low):
        m_col = re.search(r"\bfrom\s+([a-zA-Z0-9\s]{3,40})", user_message, re.IGNORECASE)
        return "Job Opportunities", "job_search_alumni", (m_col.group(1).strip() if m_col else "")
    if re.search(r"\b(match|rank|re-?rank|filter)\b.*\b(my\s+resume|resume|cv)\b", low):
        return "Job Opportunities", "job_match_resume", ""

    m_job = re.search(
        r"\b(?:find|search|show|looking\s+for|get|any)\s+(?:me\s+)?([a-zA-Z0-9+#/\s\-]{2,35}?)\s+(?:jobs|roles|openings|internships)\b",
        low,
    )
    if m_job:
        kw = re.sub(r"\b(relevant|matching|available|open|active|some|the|for)\b", "", m_job.group(1)).strip()
        if kw:
            return "Job Opportunities", "job_search_keyword", kw

    if re.search(r"\b(fee|fees|cost|price|pricing|gst|curriculum|syllabus|week\s+\d|accelerator|mentorship|program|programs|course|courses|saturday|capstone)\b", low):
        return "Programs & Courses", "kb_qa", ""
    if re.search(r"\b(cohort|admission|apply|deadline|eligibility|talent\s+hunt|prize|prizes|submit|batch|start\s+date)\b", low):
        return "Admission & Cohorts", "kb_qa", ""
    if re.search(r"\b(success\s+stor|alumni|deepanshu|sravan|sowjanya|tradl|orchard|capacitor|drone|agrigpt|project|founder|vijender)\b", low):
        return "Projects & Success Stories", "kb_qa", ""
    if re.search(r"\b(career|roadmap|interview|fde\s+role|difference\s+between|skill\s+gaps?|highlight)\b", low):
        return "Career Guidance", "kb_qa", ""
    return None, None, ""


def _split_compound_subtasks(user_message: str) -> list[dict[str, str]]:
    """Deterministically decompose compound queries (e.g. KB + job search) into <=3 sub-tasks."""
    parts = [
        p.strip(" ,;.")
        for p in re.split(
            r"\b(?:and\s+also|and\s+then|;\s*|\band\b(?=\s+(?:find|search|show|get|what|who|when|how|which|match|tell)))",
            user_message,
            flags=re.IGNORECASE,
        )
        if len(p.strip(" ,;.")) >= 4
    ]
    if len(parts) <= 1:
        return []

    sub_tasks: list[dict[str, str]] = []
    for part in parts[:3]:
        _, det_intent, det_kw = _deterministic_category_and_intent(part)
        if det_intent in {"job_search_keyword", "job_search_recent", "job_search_alumni", "job_match_resume"}:
            sub_tasks.append({"intent": det_intent, "query": det_kw or part})
        else:
            sub_tasks.append({"intent": "kb_qa", "query": part})
    return sub_tasks


async def categorize_question(
    session: Session,
    chat_provider: LLMProvider,
    *,
    conversation_id: str,
    user_id: str | None = None,
    message_id: str,
    user_message: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Deterministic-first router; invokes fast LLM only when intent/category is ambiguous."""
    cfg = settings or get_settings()
    det_cat, det_intent, det_kw = _deterministic_category_and_intent(user_message)
    sub_tasks = _split_compound_subtasks(user_message)

    # Skip LLM call completely for deterministic high-confidence matches!
    if det_cat is not None and det_intent is not None:
        if not sub_tasks:
            sub_tasks = [{"intent": det_intent, "query": det_kw or user_message}]
        return {
            "category": det_cat,
            "intent": det_intent,
            "search_keyword": det_kw,
            "sub_tasks": sub_tasks,
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
            "routed_by": "deterministic",
        }

    prompt = [
        {
            "role": "system",
            "content": (
                "Classify the user message for Alumnx AI Labs. Return ONLY JSON:\n"
                '{"category":"Programs & Courses"|"Job Opportunities"|"Admission & Cohorts"|'
                '"Career Guidance"|"Projects & Success Stories"|"Others",'
                '"intent":"kb_qa"|"job_search_keyword"|"job_search_recent"|"job_search_alumni"|"job_match_resume",'
                '"search_keyword":string}'
            ),
        },
        {"role": "user", "content": user_message[:600]},
    ]

    res = await chat_provider.chat(
        prompt,
        model=cfg.active_fast_model,
        temperature=0.0,
        json_format=True,
        max_output_tokens=100,
        cache_key="alumnx:categorize:v1",
    )
    cost = calculate_billable_cost(
        model=res.model,
        provider=res.provider,
        input_tokens=res.input_tokens,
        cached_input_tokens=res.cached_input_tokens,
        cache_write_tokens=res.cache_write_tokens,
        output_tokens=res.output_tokens,
        reasoning_tokens=res.reasoning_tokens,
    )
    record_token_usage(
        session,
        conversation_id=conversation_id,
        user_id=user_id,
        message_id=message_id,
        stage="categorize",
        provider=res.provider,
        model=res.model,
        input_tokens=res.input_tokens,
        cached_input_tokens=res.cached_input_tokens,
        cache_write_tokens=res.cache_write_tokens,
        output_tokens=res.output_tokens,
        reasoning_tokens=res.reasoning_tokens,
        estimated_cost_usd=cost["estimated_cost_usd"],
        actual_cost_usd=cost["actual_cost_usd"],
        usage_source=res.usage_source,
        duration_ms=res.duration_ms,
        ttft_ms=res.ttft_ms,
    )

    parsed = parse_json_content(res.content)
    category = str(parsed.get("category") or "Others").strip()
    if category not in QUESTION_CATEGORIES:
        category = "Others"

    intent = str(parsed.get("intent") or "kb_qa").strip()
    if intent not in {"kb_qa", "job_search_keyword", "job_search_recent", "job_search_alumni", "job_match_resume"}:
        intent = "kb_qa"

    search_keyword = str(parsed.get("search_keyword") or "").strip()
    if not sub_tasks:
        sub_tasks = [{"intent": intent, "query": search_keyword or user_message}]

    return {
        "category": category,
        "intent": intent,
        "search_keyword": search_keyword,
        "sub_tasks": sub_tasks,
        "input_tokens": res.input_tokens,
        "output_tokens": res.output_tokens,
        "estimated_cost_usd": cost["estimated_cost_usd"],
        "routed_by": "llm",
    }


async def evaluate_sentiment(
    session: Session,
    chat_provider: LLMProvider,
    *,
    conversation_id: str,
    user_id: str | None = None,
    message_id: str,
    history: list[dict[str, str]],
    latest_user: str,
    latest_assistant: str,
    grounded: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Infer user sentiment with deterministic fast-paths to save LLM tokens on clear turns."""
    cfg = settings or get_settings()

    if GREETING_PATTERNS.match(latest_user or ""):
        return {
            "sentiment": "neutral",
            "reason": "Standard greeting interaction.",
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
        }

    # Explicit negative signal or clear positive gratitude short-circuits LLM call
    if NEGATIVE_HINTS.search(latest_user or ""):
        return {
            "sentiment": "not_happy",
            "reason": "Detected dissatisfaction phrasing in user message.",
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
        }
    if POSITIVE_HINTS.search(latest_user or "") and grounded:
        return {
            "sentiment": "happy",
            "reason": "Detected positive feedback phrasing in user message.",
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
        }

    # Clear off-topic refusal without frustration phrasing -> neutral (0 tokens)
    if not grounded and "don't have that information" in (latest_assistant or "").lower():
        return {
            "sentiment": "neutral",
            "reason": "Out-of-scope inquiry politely declined.",
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_cost_usd": 0.0,
        }

    excerpt_turns = "\n".join(f"{t['role'].upper()}: {t['content'][:220]}" for t in history[-2:])
    context_text = (
        f"{excerpt_turns}\nUSER: {latest_user[:400]}\nASSISTANT: {latest_assistant[:450]}"
    ).strip()

    prompt = [
        {
            "role": "system",
            "content": (
                "Infer user satisfaction/sentiment. Return ONLY JSON: "
                '{"sentiment":"happy"|"neutral"|"not_happy","reason":string}'
            ),
        },
        {"role": "user", "content": context_text},
    ]

    res = await chat_provider.chat(
        prompt,
        model=cfg.active_fast_model,
        temperature=0.0,
        json_format=True,
        max_output_tokens=80,
        cache_key="alumnx:sentiment:v1",
    )
    cost = calculate_billable_cost(
        model=res.model,
        provider=res.provider,
        input_tokens=res.input_tokens,
        cached_input_tokens=res.cached_input_tokens,
        cache_write_tokens=res.cache_write_tokens,
        output_tokens=res.output_tokens,
        reasoning_tokens=res.reasoning_tokens,
    )
    record_token_usage(
        session,
        conversation_id=conversation_id,
        user_id=user_id,
        message_id=message_id,
        stage="sentiment_eval",
        provider=res.provider,
        model=res.model,
        input_tokens=res.input_tokens,
        cached_input_tokens=res.cached_input_tokens,
        cache_write_tokens=res.cache_write_tokens,
        output_tokens=res.output_tokens,
        reasoning_tokens=res.reasoning_tokens,
        estimated_cost_usd=cost["estimated_cost_usd"],
        actual_cost_usd=cost["actual_cost_usd"],
        usage_source=res.usage_source,
        duration_ms=res.duration_ms,
        ttft_ms=res.ttft_ms,
    )

    parsed = parse_json_content(res.content)
    sentiment = str(parsed.get("sentiment") or "neutral").strip().lower()
    if sentiment not in {"happy", "neutral", "not_happy"}:
        sentiment = "neutral"

    return {
        "sentiment": sentiment,
        "reason": str(parsed.get("reason") or "Evaluated from conversation context.").strip(),
        "input_tokens": res.input_tokens,
        "output_tokens": res.output_tokens,
        "estimated_cost_usd": cost["estimated_cost_usd"],
    }


def get_analytics_summary(
    session: Session,
    days: int | None = None,
    user_id: str | None = None,
) -> dict[str, Any]:
    """Aggregate live DB analytics (scoped to user_id when provided; global for admins)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days) if (days and days > 0) else None

    conv_q = select(Conversation)
    if user_id:
        conv_q = conv_q.where(Conversation.user_id == user_id)
    if cutoff:
        conv_q = conv_q.where(Conversation.created_at >= cutoff)
    convs = session.execute(conv_q.order_by(Conversation.updated_at.desc())).scalars().all()
    conv_ids = [c.id for c in convs]

    # Always load token logs scoped to user_id (or globally for admins) so spend survives chat deletion
    tok_q = select(TokenUsageLog)
    if user_id:
        tok_q = tok_q.where(TokenUsageLog.user_id == user_id)
    if cutoff:
        tok_q = tok_q.where(TokenUsageLog.created_at >= cutoff)
    tok_logs = session.execute(tok_q).scalars().all()

    if user_id and not conv_ids:
        msgs: list[Message] = []
        resumes_count = 0
    else:
        msg_q = select(Message)
        res_q = select(Resume)
        if user_id:
            msg_q = msg_q.where(Message.conversation_id.in_(conv_ids))
            res_q = res_q.where(Resume.user_id == user_id)
        if cutoff:
            msg_q = msg_q.where(Message.created_at >= cutoff)
            res_q = res_q.where(Resume.created_at >= cutoff)

        msgs = session.execute(msg_q).scalars().all()
        resumes_count = len(session.execute(res_q.with_only_columns(Resume.id)).all())

    total_conversations = len(convs)
    deleted_conv_ids = {c.id for c in convs if c.deleted_at is not None}
    deleted_convs = [c for c in convs if c.deleted_at is not None]
    user_msgs = [m for m in msgs if m.role == "user"]
    asst_msgs = [m for m in msgs if m.role == "assistant"]
    total_queries = len(user_msgs) + len(deleted_convs)
    total_responses = len(asst_msgs) + len(deleted_convs)

    total_in = sum(t.input_tokens for t in tok_logs)
    total_cached = sum(t.cached_input_tokens for t in tok_logs)
    total_write = sum(t.cache_write_tokens for t in tok_logs)
    total_uncached = sum(t.uncached_input_tokens for t in tok_logs)
    total_out = sum(t.output_tokens for t in tok_logs)
    total_tok = sum(t.total_tokens for t in tok_logs)
    total_est_cost = round(sum(t.estimated_cost_usd for t in tok_logs), 6)
    total_act_cost = round(sum(t.actual_cost_usd for t in tok_logs), 6)
    total_mcp_calls = sum(t.mcp_calls for t in tok_logs)
    avg_latency_ms = (
        int(round(sum(t.duration_ms for t in tok_logs) / len(tok_logs))) if tok_logs else 0
    )
    cache_hit_pct = round((total_cached / total_in) * 100, 1) if total_in > 0 else 0.0

    # Question categories (include active messages + preserved category from soft-deleted chats)
    cat_map = {c: 0 for c in QUESTION_CATEGORIES}
    for m in user_msgs:
        cat = m.question_category if m.question_category in cat_map else "Others"
        cat_map[cat] += 1
    for c in deleted_convs:
        cat = c.category if c.category in cat_map else "Others"
        cat_map[cat] += 1
    cat_total = sum(cat_map.values())
    question_types = [
        {
            "category": cat,
            "count": count,
            "percentage": round((count / cat_total) * 100, 1) if cat_total else 0.0,
        }
        for cat, count in sorted(cat_map.items(), key=lambda x: x[1], reverse=True)
    ]

    # Sentiment strictly separating Human Provided vs AI Evaluated
    human_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    ai_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    combined_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    human_total = 0
    ai_total = 0
    for m in asst_msgs:
        if m.human_feedback in human_counts:
            human_total += 1
            human_counts[m.human_feedback] += 1
            combined_counts[m.human_feedback] += 1
        else:
            ai_total += 1
            ais = m.ai_sentiment if m.ai_sentiment in ai_counts else "neutral"
            ai_counts[ais] += 1
            combined_counts[ais] += 1
    for c in deleted_convs:
        if c.human_feedback in human_counts:
            human_total += 1
            human_counts[c.human_feedback] += 1
            combined_counts[c.human_feedback] += 1
        else:
            ai_total += 1
            ais = c.ai_sentiment if c.ai_sentiment in ai_counts else "neutral"
            ai_counts[ais] += 1
            combined_counts[ais] += 1

    # Daily trend
    trend_map: dict[str, dict[str, Any]] = {}
    stage_map: dict[str, dict[str, Any]] = {}
    provider_map: dict[tuple[str, str], dict[str, Any]] = {}
    conv_tok_map: dict[str, dict[str, Any]] = {}

    # Track spend preserved from deleted conversations (conversation_id IS NULL)
    deleted_in = 0
    deleted_out = 0
    deleted_tok = 0
    deleted_cost = 0.0
    deleted_calls = 0

    for t in tok_logs:
        day = t.created_at.strftime("%Y-%m-%d") if t.created_at else "unknown"
        d = trend_map.setdefault(
            day,
            {
                "date": day,
                "input_tokens": 0,
                "cached_input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
            },
        )
        d["input_tokens"] += t.input_tokens
        d["cached_input_tokens"] += t.cached_input_tokens
        d["output_tokens"] += t.output_tokens
        d["total_tokens"] += t.total_tokens
        d["estimated_cost_usd"] += t.estimated_cost_usd

        s = stage_map.setdefault(
            t.stage,
            {
                "stage": t.stage,
                "calls": 0,
                "input_tokens": 0,
                "cached_input_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "actual_cost_usd": 0.0,
                "total_ms": 0,
            },
        )
        s["calls"] += 1
        s["input_tokens"] += t.input_tokens
        s["cached_input_tokens"] += t.cached_input_tokens
        s["cache_write_tokens"] += t.cache_write_tokens
        s["output_tokens"] += t.output_tokens
        s["total_tokens"] += t.total_tokens
        s["estimated_cost_usd"] += t.estimated_cost_usd
        s["actual_cost_usd"] += t.actual_cost_usd
        s["total_ms"] += t.duration_ms

        pk = (t.provider, t.model)
        p = provider_map.setdefault(
            pk,
            {
                "provider": t.provider,
                "model": t.model,
                "calls": 0,
                "input_tokens": 0,
                "cached_input_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "actual_cost_usd": 0.0,
            },
        )
        p["calls"] += 1
        p["input_tokens"] += t.input_tokens
        p["cached_input_tokens"] += t.cached_input_tokens
        p["cache_write_tokens"] += t.cache_write_tokens
        p["output_tokens"] += t.output_tokens
        p["total_tokens"] += t.total_tokens
        p["estimated_cost_usd"] += t.estimated_cost_usd
        p["actual_cost_usd"] += t.actual_cost_usd

        if t.conversation_id:
            ct = conv_tok_map.setdefault(
                t.conversation_id,
                {"in": 0, "out": 0, "tot": 0, "cost": 0.0},
            )
            ct["in"] += t.input_tokens
            ct["out"] += t.output_tokens
            ct["tot"] += t.total_tokens
            ct["cost"] += t.estimated_cost_usd
            if t.conversation_id in deleted_conv_ids:
                deleted_calls += 1
                deleted_in += t.input_tokens
                deleted_out += t.output_tokens
                deleted_tok += t.total_tokens
                deleted_cost += t.estimated_cost_usd
        else:
            deleted_calls += 1
            deleted_in += t.input_tokens
            deleted_out += t.output_tokens
            deleted_tok += t.total_tokens
            deleted_cost += t.estimated_cost_usd

    # Build sample question lookup (skipping bare greetings)
    bare_greetings = {"hi", "hello", "hey", "hii", "namaste", "thanks", "thank you"}
    first_q_map: dict[str, str] = {}
    fallback_q_map: dict[str, str] = {}
    for m in sorted(user_msgs, key=lambda x: x.created_at):
        fallback_q_map.setdefault(m.conversation_id, m.content)
        if m.content.strip().lower() not in bare_greetings:
            first_q_map.setdefault(m.conversation_id, m.content)

    recent_conversations = []
    for c in convs[:20]:
        is_del = c.deleted_at is not None
        source = "Human Provided" if c.human_feedback else "AI Evaluated"
        eff_sent = c.human_feedback or c.ai_sentiment or "neutral"
        ct = conv_tok_map.get(c.id, {"in": 0, "out": 0, "tot": 0, "cost": 0.0})
        norm_cat = c.category if c.category in cat_map else "Others"
        recent_conversations.append(
            {
                "conversation_id": c.id,
                "title": "Deleted chat" if is_del else c.title,
                "sample_question": "Deleted chat (content removed)"
                if is_del
                else (first_q_map.get(c.id) or fallback_q_map.get(c.id) or c.title),
                "category": norm_cat,
                "sentiment": eff_sent,
                "feedback_source": source,
                "human_feedback": c.human_feedback,
                "ai_sentiment": c.ai_sentiment or "neutral",
                "input_tokens": int(ct["in"]),
                "output_tokens": int(ct["out"]),
                "total_tokens": int(ct["tot"]),
                "estimated_cost_usd": round(float(ct["cost"]), 6),
                "updated_at": c.updated_at.isoformat() if c.updated_at else "",
                "is_deleted": is_del,
            }
        )

    # Fallback audit row only for legacy orphaned token logs (conversation_id IS NULL)
    orphan_logs = [t for t in tok_logs if t.conversation_id is None]
    if orphan_logs:
        o_in = sum(t.input_tokens for t in orphan_logs)
        o_out = sum(t.output_tokens for t in orphan_logs)
        o_tot = sum(t.total_tokens for t in orphan_logs)
        o_cost = sum(t.estimated_cost_usd for t in orphan_logs)
        recent_conversations.append(
            {
                "conversation_id": "__deleted__",
                "title": "Deleted chats",
                "sample_question": f"Deleted chats ({len(orphan_logs)} logged call{'s' if len(orphan_logs) != 1 else ''}, content removed)",
                "category": "Others",
                "sentiment": "neutral",
                "feedback_source": "AI Evaluated",
                "human_feedback": None,
                "ai_sentiment": "neutral",
                "input_tokens": int(o_in),
                "output_tokens": int(o_out),
                "total_tokens": int(o_tot),
                "estimated_cost_usd": round(float(o_cost), 6),
                "updated_at": "",
                "is_deleted": True,
            }
        )

    return {
        "is_demo": False,
        "data_label": "Live Admin Analytics",
        "kpis": {
            "total_conversations": total_conversations,
            "total_queries": total_queries,
            "total_responses": total_responses,
            "total_tokens": total_tok,
            "total_input_tokens": total_in,
            "total_uncached_input_tokens": total_uncached,
            "total_cached_input_tokens": total_cached,
            "total_cache_write_tokens": total_write,
            "cache_hit_pct": cache_hit_pct,
            "total_output_tokens": total_out,
            "estimated_cost_usd": total_est_cost,
            "actual_cost_usd": total_act_cost,
            "local_actual_cost_usd": 0.0,
            "resumes_analyzed": resumes_count,
            "mcp_calls": total_mcp_calls,
            "avg_latency_ms": avg_latency_ms,
            "deleted_chat_tokens": int(deleted_tok),
            "deleted_chat_cost_usd": round(float(deleted_cost), 6),
            "deleted_chat_calls": int(deleted_calls),
        },
        "question_types": question_types,
        "sentiment_distribution": {
            "combined": {**combined_counts, "total": total_responses},
            "human_provided": {**human_counts, "total": human_total},
            "ai_evaluated": {**ai_counts, "total": ai_total},
        },
        "feedback_source": {
            "human_provided": human_total,
            "ai_evaluated": ai_total,
            "human_pct": round((human_total / total_responses) * 100, 1) if total_responses else 0.0,
            "ai_pct": round((ai_total / total_responses) * 100, 1) if total_responses else 0.0,
        },
        "token_trend": [
            {
                **v,
                "estimated_cost_usd": round(v["estimated_cost_usd"], 6),
            }
            for v in sorted(trend_map.values(), key=lambda x: x["date"])
        ],
        "stage_breakdown": [
            {
                "stage": s["stage"],
                "calls": s["calls"],
                "input_tokens": s["input_tokens"],
                "cached_input_tokens": s["cached_input_tokens"],
                "cache_write_tokens": s["cache_write_tokens"],
                "output_tokens": s["output_tokens"],
                "total_tokens": s["total_tokens"],
                "estimated_cost_usd": round(s["estimated_cost_usd"], 6),
                "actual_cost_usd": round(s["actual_cost_usd"], 6),
                "avg_latency_ms": int(round(s["total_ms"] / s["calls"])) if s["calls"] else 0,
            }
            for s in sorted(stage_map.values(), key=lambda x: x["total_tokens"], reverse=True)
        ],
        "provider_breakdown": [
            {
                **p,
                "estimated_cost_usd": round(p["estimated_cost_usd"], 6),
                "actual_cost_usd": round(p["actual_cost_usd"], 6),
                "cache_hit_pct": round((p["cached_input_tokens"] / p["input_tokens"]) * 100, 1)
                if p["input_tokens"] > 0
                else 0.0,
            }
            for p in sorted(provider_map.values(), key=lambda x: x["total_tokens"], reverse=True)
        ],
        "pricing_registry": serialize_pricing_registry(),
        "recent_conversations": recent_conversations,
    }


def get_demo_analytics_summary() -> dict[str, Any]:
    """Clearly labeled synthetic demo analytics for non-admin evaluators and guests."""
    return {
        "is_demo": True,
        "data_label": "Synthetic Demo Data (Admin sign-in required for live user analytics)",
        "kpis": {
            "total_conversations": 42,
            "total_queries": 138,
            "total_responses": 138,
            "total_tokens": 184620,
            "total_input_tokens": 149200,
            "total_uncached_input_tokens": 58400,
            "total_cached_input_tokens": 82600,
            "total_cache_write_tokens": 8200,
            "cache_hit_pct": 55.4,
            "total_output_tokens": 35420,
            "estimated_cost_usd": 0.025401,
            "actual_cost_usd": 0.025401,
            "local_actual_cost_usd": 0.0,
            "resumes_analyzed": 19,
            "mcp_calls": 64,
            "avg_latency_ms": 620,
        },
        "question_types": [
            {"category": "Programs & Courses", "count": 48, "percentage": 34.8},
            {"category": "Job Opportunities", "count": 39, "percentage": 28.3},
            {"category": "Admission & Cohorts", "count": 21, "percentage": 15.2},
            {"category": "Projects & Success Stories", "count": 14, "percentage": 10.1},
            {"category": "Career Guidance", "count": 11, "percentage": 8.0},
            {"category": "Others", "count": 5, "percentage": 3.6},
        ],
        "sentiment_distribution": {
            "combined": {"happy": 84, "neutral": 43, "not_happy": 11, "total": 138},
            "human_provided": {"happy": 34, "neutral": 11, "not_happy": 4, "total": 49},
            "ai_evaluated": {"happy": 50, "neutral": 32, "not_happy": 7, "total": 89},
        },
        "feedback_source": {
            "human_provided": 49,
            "ai_evaluated": 89,
            "human_pct": 35.5,
            "ai_pct": 64.5,
        },
        "token_trend": [
            {"date": "2026-12-26", "input_tokens": 18200, "cached_input_tokens": 8200, "output_tokens": 4100, "total_tokens": 22300, "estimated_cost_usd": 0.00321},
            {"date": "2026-12-27", "input_tokens": 22100, "cached_input_tokens": 12400, "output_tokens": 5200, "total_tokens": 27300, "estimated_cost_usd": 0.00376},
            {"date": "2026-12-28", "input_tokens": 28400, "cached_input_tokens": 16800, "output_tokens": 6800, "total_tokens": 35200, "estimated_cost_usd": 0.00478},
            {"date": "2026-12-29", "input_tokens": 39500, "cached_input_tokens": 22100, "output_tokens": 9420, "total_tokens": 48920, "estimated_cost_usd": 0.00673},
            {"date": "2026-12-30", "input_tokens": 41000, "cached_input_tokens": 23100, "output_tokens": 9900, "total_tokens": 50900, "estimated_cost_usd": 0.006921},
        ],
        "stage_breakdown": [
            {"stage": "rag_answer", "calls": 96, "input_tokens": 94200, "cached_input_tokens": 60400, "cache_write_tokens": 5800, "output_tokens": 21200, "total_tokens": 115400, "estimated_cost_usd": 0.015109, "actual_cost_usd": 0.015109, "avg_latency_ms": 680},
            {"stage": "resume_extract", "calls": 19, "input_tokens": 26600, "cached_input_tokens": 8900, "cache_write_tokens": 1200, "output_tokens": 5800, "total_tokens": 32400, "estimated_cost_usd": 0.004839, "actual_cost_usd": 0.004839, "avg_latency_ms": 740},
            {"stage": "job_rank", "calls": 19, "input_tokens": 21200, "cached_input_tokens": 11400, "cache_write_tokens": 1200, "output_tokens": 6120, "total_tokens": 27320, "estimated_cost_usd": 0.004184, "actual_cost_usd": 0.004184, "avg_latency_ms": 810},
            {"stage": "sentiment_eval", "calls": 44, "input_tokens": 5100, "cached_input_tokens": 1900, "cache_write_tokens": 0, "output_tokens": 1700, "total_tokens": 6800, "estimated_cost_usd": 0.001189, "actual_cost_usd": 0.001189, "avg_latency_ms": 290},
            {"stage": "rag_embed", "calls": 89, "input_tokens": 2100, "cached_input_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "total_tokens": 2100, "estimated_cost_usd": 0.000042, "actual_cost_usd": 0.000042, "avg_latency_ms": 120},
        ],
        "provider_breakdown": [
            {"provider": "openai", "model": "gpt-6-luna", "calls": 178, "input_tokens": 147100, "cached_input_tokens": 82600, "cache_write_tokens": 8200, "output_tokens": 35420, "total_tokens": 182520, "estimated_cost_usd": 0.025359, "actual_cost_usd": 0.025359, "cache_hit_pct": 56.2},
            {"provider": "openai", "model": "text-embedding-3-small", "calls": 89, "input_tokens": 2100, "cached_input_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0, "total_tokens": 2100, "estimated_cost_usd": 0.000042, "actual_cost_usd": 0.000042, "cache_hit_pct": 0.0},
        ],
        "pricing_registry": serialize_pricing_registry(),
        "recent_conversations": [
            {
                "conversation_id": "demo-1",
                "title": "Demo · Accelerator Fees",
                "sample_question": "What are the AI FDE Accelerator plans and fees?",
                "category": "Programs & Courses",
                "sentiment": "happy",
                "feedback_source": "Human Provided",
                "human_feedback": "happy",
                "ai_sentiment": "happy",
                "input_tokens": 3120,
                "output_tokens": 410,
                "total_tokens": 3530,
                "estimated_cost_usd": 0.000382,
                "updated_at": "2026-12-30T14:22:00+00:00",
            },
            {
                "conversation_id": "demo-2",
                "title": "Demo · Resume Match",
                "sample_question": "Match my resume for AI Engineer openings",
                "category": "Job Opportunities",
                "sentiment": "happy",
                "feedback_source": "AI Evaluated",
                "human_feedback": None,
                "ai_sentiment": "happy",
                "input_tokens": 5840,
                "output_tokens": 920,
                "total_tokens": 6760,
                "estimated_cost_usd": 0.000834,
                "updated_at": "2026-12-30T11:05:00+00:00",
            },
            {
                "conversation_id": "demo-3",
                "title": "Demo · Cohort Dates",
                "sample_question": "When does the next cohort start?",
                "category": "Admission & Cohorts",
                "sentiment": "neutral",
                "feedback_source": "AI Evaluated",
                "human_feedback": None,
                "ai_sentiment": "neutral",
                "input_tokens": 2480,
                "output_tokens": 290,
                "total_tokens": 2770,
                "estimated_cost_usd": 0.000296,
                "updated_at": "2026-12-29T18:40:00+00:00",
            },
        ],
    }
