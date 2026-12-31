"""Question categorization, AI sentiment inference, and local analytics aggregation."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import Settings, estimate_cost_usd, get_settings
from ..db import log_token_usage
from .ollama_client import OllamaClient

QUESTION_CATEGORIES = [
    "Programs & Courses",
    "Job Opportunities",
    "Admission & Cohorts",
    "Career Guidance",
    "Projects & Success Stories",
    "Others",
]


def _deterministic_category_and_intent(user_message: str) -> tuple[str | None, str | None, str]:
    """Apply deterministic rules for clear intents/categories before/after LLM classification."""
    low = user_message.lower().strip()

    # Deterministic job-search intent rules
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

    # Deterministic KB category hints
    if re.search(r"\b(fee|fees|cost|price|gst|curriculum|syllabus|week\s+\d|accelerator|mentorship|program|course)\b", low):
        return "Programs & Courses", None, ""
    if re.search(r"\b(cohort|admission|apply|deadline|eligibility|talent\s+hunt|prize|submit)\b", low):
        return "Admission & Cohorts", None, ""
    if re.search(r"\b(success\s+stor|alumni|deepanshu|sravan|sowjanya|tradl|orchard|capacitor|drone|agrigpt|project)\b", low):
        return "Projects & Success Stories", None, ""
    if re.search(r"\b(career|roadmap|interview|fde\s+role|difference\s+between)\b", low):
        return "Career Guidance", None, ""
    return None, None, ""


def _split_compound_subtasks(user_message: str) -> list[dict[str, str]]:
    """Deterministically decompose compound queries (e.g. KB question + job search) into <=3 sub-tasks."""
    parts = [
        p.strip(" ,;.")
        for p in re.split(r"\b(?:and\s+also|and\s+then|;\s*|\band\b(?=\s+(?:find|search|show|get|what|who|when|how|which|match|tell)))", user_message, flags=re.IGNORECASE)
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


async def categorize_question_with_ollama(
    conn: sqlite3.Connection,
    ollama: OllamaClient,
    *,
    conversation_id: str,
    message_id: str,
    user_message: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Categorize the user's question and detect explicit MCP job-search intent."""
    cfg = settings or get_settings()
    prompt = [
        {
            "role": "system",
            "content": (
                "Classify the user's message for the Alumnx AI Labs assistant. Return ONLY valid JSON:\n"
                '{"category": "Programs & Courses"|"Job Opportunities"|"Admission & Cohorts"|'
                '"Career Guidance"|"Projects & Success Stories"|"Others", '
                '"intent": "kb_qa"|"job_search_keyword"|"job_search_recent"|"job_search_alumni"|"job_match_resume", '
                '"search_keyword": string}\n'
                "Rules:\n"
                "- Use 'job_search_keyword' ONLY when the user explicitly asks to search/find/show open jobs on Alumnx Jobs "
                "(e.g. 'Find React developer jobs', 'Search AI Engineer roles'), setting search_keyword to a short 1-3 word phrase.\n"
                "- Use 'job_search_recent' when they ask for latest/recent job postings.\n"
                "- Use 'job_search_alumni' when they ask for alumni jobs (set search_keyword to college name if named, else \"\").\n"
                "- Use 'job_match_resume' when they ask to match/re-rank jobs for their already-uploaded resume.\n"
                "- Otherwise use 'kb_qa' and search_keyword=\"\"."
            ),
        },
        {"role": "user", "content": user_message[:1200]},
    ]

    res = await ollama.chat(prompt, temperature=0.0, json_format=True)
    cost = estimate_cost_usd(res.input_tokens, res.output_tokens, model=res.model, settings=cfg)
    log_token_usage(
        conn,
        conversation_id=conversation_id,
        message_id=message_id,
        stage="categorize",
        model=res.model,
        input_tokens=res.input_tokens,
        output_tokens=res.output_tokens,
        estimated_cost_usd=cost,
        duration_ms=res.duration_ms,
    )

    parsed = OllamaClient.parse_json_content(res.content)
    category = str(parsed.get("category") or "Others").strip()
    if category not in QUESTION_CATEGORIES:
        category = "Others"

    intent = str(parsed.get("intent") or "kb_qa").strip()
    if intent not in {"kb_qa", "job_search_keyword", "job_search_recent", "job_search_alumni", "job_match_resume"}:
        intent = "kb_qa"

    search_keyword = str(parsed.get("search_keyword") or "").strip()

    # Apply deterministic overrides so obvious intents/categories never depend solely on LLM luck
    det_cat, det_intent, det_kw = _deterministic_category_and_intent(user_message)
    if det_cat and (category == "Others" or det_intent is not None):
        category = det_cat
    if det_intent is not None:
        intent = det_intent
        if det_kw:
            search_keyword = det_kw

    sub_tasks = _split_compound_subtasks(user_message)
    if not sub_tasks:
        sub_tasks = [{"intent": intent, "query": search_keyword or user_message}]

    return {
        "category": category,
        "intent": intent,
        "search_keyword": search_keyword,
        "sub_tasks": sub_tasks,
        "input_tokens": res.input_tokens,
        "output_tokens": res.output_tokens,
        "estimated_cost_usd": cost,
    }


async def evaluate_sentiment_with_ollama(
    conn: sqlite3.Connection,
    ollama: OllamaClient,
    *,
    conversation_id: str,
    message_id: str,
    history: list[dict[str, str]],
    latest_user: str,
    latest_assistant: str,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Infer user's likely sentiment from conversation context using local Ollama."""
    cfg = settings or get_settings()
    excerpt_turns = "\n".join(
        f"{t['role'].upper()}: {t['content'][:400]}" for t in history[-4:]
    )
    context_text = (
        f"{excerpt_turns}\nUSER: {latest_user[:600]}\nASSISTANT: {latest_assistant[:800]}"
    ).strip()

    prompt = [
        {
            "role": "system",
            "content": (
                "Evaluate the user's likely satisfaction/sentiment in this conversation turn. Return ONLY valid JSON:\n"
                '{"sentiment": "happy"|"neutral"|"not_happy", "reason": string}\n'
                "Guidelines:\n"
                "- 'happy': user seems satisfied, grateful, engaged positively, or got a direct helpful answer/job matches.\n"
                "- 'neutral': standard informational inquiry with no strong positive/negative signal.\n"
                "- 'not_happy': user expresses frustration, confusion, dissatisfaction, or the assistant failed to help with an in-scope request."
            ),
        },
        {"role": "user", "content": context_text},
    ]

    res = await ollama.chat(prompt, temperature=0.0, json_format=True)
    cost = estimate_cost_usd(res.input_tokens, res.output_tokens, model=res.model, settings=cfg)
    log_token_usage(
        conn,
        conversation_id=conversation_id,
        message_id=message_id,
        stage="sentiment_eval",
        model=res.model,
        input_tokens=res.input_tokens,
        output_tokens=res.output_tokens,
        estimated_cost_usd=cost,
        duration_ms=res.duration_ms,
    )

    parsed = OllamaClient.parse_json_content(res.content)
    sentiment = str(parsed.get("sentiment") or "neutral").strip().lower()
    if sentiment not in {"happy", "neutral", "not_happy"}:
        sentiment = "neutral"

    return {
        "sentiment": sentiment,
        "reason": str(parsed.get("reason") or "Evaluated from conversation context.").strip(),
        "input_tokens": res.input_tokens,
        "output_tokens": res.output_tokens,
        "estimated_cost_usd": cost,
    }


def get_analytics_summary(conn: sqlite3.Connection, days: int | None = None) -> dict[str, Any]:
    """Compute complete analytics dashboard metrics differentiating Human Provided vs AI Evaluated."""
    cutoff_iso: str | None = None
    if days is not None and days > 0:
        cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    where_conv = "WHERE created_at >= ?" if cutoff_iso else ""
    where_msg = "WHERE created_at >= ?" if cutoff_iso else ""
    params: tuple[Any, ...] = (cutoff_iso,) if cutoff_iso else ()

    total_conversations = conn.execute(
        f"SELECT COUNT(*) AS c FROM conversations {where_conv}", params
    ).fetchone()["c"]

    total_queries = conn.execute(
        f"SELECT COUNT(*) AS c FROM messages WHERE role = 'user'"
        + (" AND created_at >= ?" if cutoff_iso else ""),
        params,
    ).fetchone()["c"]

    resumes_analyzed = conn.execute(
        f"SELECT COUNT(*) AS c FROM resumes {where_conv}", params
    ).fetchone()["c"]

    # Token & cost aggregates
    tok_row = conn.execute(
        f"""
        SELECT COALESCE(SUM(input_tokens), 0) AS in_tok,
               COALESCE(SUM(output_tokens), 0) AS out_tok,
               COALESCE(SUM(total_tokens), 0) AS tot_tok,
               COALESCE(SUM(estimated_cost_usd), 0.0) AS cost_usd
        FROM token_usage_logs {where_msg}
        """,
        params,
    ).fetchone()

    # Question categories (from user messages)
    cat_rows = conn.execute(
        f"""
        SELECT COALESCE(question_category, 'Others') AS category, COUNT(*) AS cnt
        FROM messages
        WHERE role = 'user'
        """
        + (" AND created_at >= ?" if cutoff_iso else "")
        + " GROUP BY COALESCE(question_category, 'Others') ORDER BY cnt DESC",
        params,
    ).fetchall()

    cat_map = {c: 0 for c in QUESTION_CATEGORIES}
    for r in cat_rows:
        cat = r["category"] if r["category"] in cat_map else "Others"
        cat_map[cat] += int(r["cnt"])

    cat_total = sum(cat_map.values())
    question_types = [
        {
            "category": cat,
            "count": count,
            "percentage": round((count / cat_total) * 100, 1) if cat_total else 0.0,
        }
        for cat, count in sorted(cat_map.items(), key=lambda x: x[1], reverse=True)
    ]

    # Feedback & sentiment (strictly separating Human Provided vs AI Evaluated on assistant responses)
    asst_rows = conn.execute(
        f"""
        SELECT human_feedback, ai_sentiment
        FROM messages
        WHERE role = 'assistant'
        """
        + (" AND created_at >= ?" if cutoff_iso else ""),
        params,
    ).fetchall()

    human_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    ai_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    combined_counts = {"happy": 0, "neutral": 0, "not_happy": 0}
    human_provided_total = 0
    ai_evaluated_total = 0

    for r in asst_rows:
        hf = r["human_feedback"]
        ais = r["ai_sentiment"] or "neutral"
        if hf in human_counts:
            human_provided_total += 1
            human_counts[hf] += 1
            combined_counts[hf] += 1
        else:
            ai_evaluated_total += 1
            if ais in ai_counts:
                ai_counts[ais] += 1
                combined_counts[ais] += 1

    total_responses = len(asst_rows)
    human_pct = round((human_provided_total / total_responses) * 100, 1) if total_responses else 0.0
    ai_pct = round((ai_evaluated_total / total_responses) * 100, 1) if total_responses else 0.0

    # Daily token & cost trend
    trend_rows = conn.execute(
        f"""
        SELECT substr(created_at, 1, 10) AS day,
               SUM(input_tokens) AS input_tokens,
               SUM(output_tokens) AS output_tokens,
               SUM(total_tokens) AS total_tokens,
               SUM(estimated_cost_usd) AS estimated_cost_usd
        FROM token_usage_logs {where_msg}
        GROUP BY substr(created_at, 1, 10)
        ORDER BY day ASC
        """,
        params,
    ).fetchall()

    # Stage-wise token breakdown
    stage_rows = conn.execute(
        f"""
        SELECT stage,
               COUNT(*) AS calls,
               SUM(input_tokens) AS input_tokens,
               SUM(output_tokens) AS output_tokens,
               SUM(total_tokens) AS total_tokens,
               SUM(estimated_cost_usd) AS estimated_cost_usd
        FROM token_usage_logs {where_msg}
        GROUP BY stage
        ORDER BY total_tokens DESC
        """,
        params,
    ).fetchall()

    # Recent conversations with clear Human Provided vs AI Evaluated label
    conv_rows = conn.execute(
        f"""
        SELECT c.id, c.title, c.category, c.human_feedback, c.ai_sentiment, c.updated_at,
               COALESCE(
                   (SELECT content FROM messages m
                    WHERE m.conversation_id = c.id AND m.role = 'user'
                      AND LOWER(TRIM(m.content)) NOT IN ('hi', 'hello', 'hey', 'hii', 'namaste', 'thanks', 'thank you')
                    ORDER BY m.created_at ASC LIMIT 1),
                   (SELECT content FROM messages m
                    WHERE m.conversation_id = c.id AND m.role = 'user'
                    ORDER BY m.created_at ASC LIMIT 1)
               ) AS first_question,
               COALESCE((SELECT SUM(input_tokens) FROM token_usage_logs t WHERE t.conversation_id = c.id), 0) AS in_tok,
               COALESCE((SELECT SUM(output_tokens) FROM token_usage_logs t WHERE t.conversation_id = c.id), 0) AS out_tok,
               COALESCE((SELECT SUM(total_tokens) FROM token_usage_logs t WHERE t.conversation_id = c.id), 0) AS tot_tok,
               COALESCE((SELECT SUM(estimated_cost_usd) FROM token_usage_logs t WHERE t.conversation_id = c.id), 0.0) AS cost_usd
        FROM conversations c
        {where_conv}
        ORDER BY c.updated_at DESC
        LIMIT 20
        """,
        params,
    ).fetchall()

    recent_conversations = []
    for c in conv_rows:
        if c["human_feedback"]:
            effective_sentiment = c["human_feedback"]
            source = "Human Provided"
        else:
            effective_sentiment = c["ai_sentiment"] or "neutral"
            source = "AI Evaluated"
        recent_conversations.append(
            {
                "conversation_id": c["id"],
                "title": c["title"],
                "sample_question": c["first_question"] or c["title"],
                "category": c["category"] or "Others",
                "sentiment": effective_sentiment,
                "feedback_source": source,
                "human_feedback": c["human_feedback"],
                "ai_sentiment": c["ai_sentiment"] or "neutral",
                "input_tokens": int(c["in_tok"]),
                "output_tokens": int(c["out_tok"]),
                "total_tokens": int(c["tot_tok"]),
                "estimated_cost_usd": round(float(c["cost_usd"]), 6),
                "updated_at": c["updated_at"],
            }
        )

    return {
        "kpis": {
            "total_conversations": int(total_conversations),
            "total_queries": int(total_queries),
            "total_responses": int(total_responses),
            "total_tokens": int(tok_row["tot_tok"]),
            "total_input_tokens": int(tok_row["in_tok"]),
            "total_output_tokens": int(tok_row["out_tok"]),
            "estimated_cost_usd": round(float(tok_row["cost_usd"]), 6),
            "local_actual_cost_usd": 0.0,
            "resumes_analyzed": int(resumes_analyzed),
        },
        "question_types": question_types,
        "sentiment_distribution": {
            "combined": {**combined_counts, "total": total_responses},
            "human_provided": {**human_counts, "total": human_provided_total},
            "ai_evaluated": {**ai_counts, "total": ai_evaluated_total},
        },
        "feedback_source": {
            "human_provided": human_provided_total,
            "ai_evaluated": ai_evaluated_total,
            "human_pct": human_pct,
            "ai_pct": ai_pct,
        },
        "token_trend": [
            {
                "date": r["day"],
                "input_tokens": int(r["input_tokens"]),
                "output_tokens": int(r["output_tokens"]),
                "total_tokens": int(r["total_tokens"]),
                "estimated_cost_usd": round(float(r["estimated_cost_usd"]), 6),
            }
            for r in trend_rows
        ],
        "stage_breakdown": [
            {
                "stage": r["stage"],
                "calls": int(r["calls"]),
                "input_tokens": int(r["input_tokens"]),
                "output_tokens": int(r["output_tokens"]),
                "total_tokens": int(r["total_tokens"]),
                "estimated_cost_usd": round(float(r["estimated_cost_usd"]), 6),
            }
            for r in stage_rows
        ],
        "recent_conversations": recent_conversations,
    }
