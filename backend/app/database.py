"""SQLAlchemy engine and session management for Neon PostgreSQL and local SQLite."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Engine, create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings, get_settings
from .db_models import Base, TokenUsageLog

_ENGINES: dict[str, Engine] = {}
_SESSIONMAKERS: dict[str, sessionmaker[Session]] = {}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def get_engine(settings: Settings | None = None) -> Engine:
    """Return a cached SQLAlchemy engine for the configured DATABASE_URL or SQLite path."""
    cfg = settings or get_settings()
    url = cfg.effective_database_url
    key = f"{url}|serverless={cfg.is_serverless}"
    if key in _ENGINES:
        return _ENGINES[key]

    if url.startswith("postgresql"):
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        if cfg.is_serverless:
            # Small warm pool against Neon's pooled endpoint avoids paying TLS handshake cost on every click
            kwargs["pool_size"] = 2
            kwargs["max_overflow"] = 2
            kwargs["pool_recycle"] = 300
        else:
            kwargs["pool_size"] = cfg.db_pool_size
            kwargs["max_overflow"] = cfg.db_max_overflow
        engine = create_engine(url, **kwargs)
    else:
        cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _conn_record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.close()

    _ENGINES[key] = engine
    _SESSIONMAKERS[key] = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine


def get_sessionmaker(settings: Settings | None = None) -> sessionmaker[Session]:
    cfg = settings or get_settings()
    url = cfg.effective_database_url
    key = f"{url}|serverless={cfg.is_serverless}"
    if key not in _SESSIONMAKERS:
        get_engine(cfg)
    return _SESSIONMAKERS[key]


@contextmanager
def orm_session(settings: Settings | None = None) -> Iterator[Session]:
    """Yield a transactional SQLAlchemy Session."""
    SessionLocal = get_sessionmaker(settings)
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def dispose_engines() -> None:
    """Dispose cached engines (useful for test cleanup)."""
    for eng in _ENGINES.values():
        eng.dispose()
    _ENGINES.clear()
    _SESSIONMAKERS.clear()


def init_schema(settings: Settings | None = None) -> None:
    """Create tables if missing (used for local dev/tests; prod uses Alembic migrations)."""
    cfg = settings or get_settings()
    engine = get_engine(cfg)
    Base.metadata.create_all(bind=engine)
    if cfg.is_postgres:
        # Enable pgvector extension and optional vector column if not already created by Alembic
        with engine.begin() as conn:
            try:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
            except Exception:
                pass


def record_token_usage(
    session: Session,
    *,
    conversation_id: str | None,
    user_id: str | None,
    message_id: str | None,
    stage: str,
    provider: str,
    model: str,
    input_tokens: int,
    uncached_input_tokens: int | None = None,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
    output_tokens: int = 0,
    reasoning_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    actual_cost_usd: float = 0.0,
    usage_source: str = "provider_reported",
    duration_ms: int = 0,
    ttft_ms: int | None = None,
    mcp_calls: int = 0,
    created_at: Any | None = None,
) -> TokenUsageLog:
    total_in = max(0, int(input_tokens))
    cached = min(total_in, max(0, int(cached_input_tokens)))
    write = min(max(0, total_in - cached), max(0, int(cache_write_tokens)))
    uncached = (
        max(0, int(uncached_input_tokens))
        if uncached_input_tokens is not None
        else max(0, total_in - cached - write)
    )
    out = max(0, int(output_tokens))
    row = TokenUsageLog(
        conversation_id=conversation_id,
        user_id=user_id,
        message_id=message_id,
        stage=stage,
        provider=provider,
        model=model,
        input_tokens=total_in,
        uncached_input_tokens=uncached,
        cached_input_tokens=cached,
        cache_write_tokens=write,
        output_tokens=out,
        reasoning_tokens=max(0, int(reasoning_tokens)),
        total_tokens=total_in + out,
        estimated_cost_usd=float(estimated_cost_usd),
        actual_cost_usd=float(actual_cost_usd),
        usage_source=usage_source,
        duration_ms=int(duration_ms),
        ttft_ms=int(ttft_ms) if ttft_ms is not None else None,
        mcp_calls=int(mcp_calls),
        created_at=created_at or utc_now(),
    )
    session.add(row)
    session.flush()
    return row


def summarize_token_logs(rows: list[TokenUsageLog]) -> dict[str, Any]:
    """Compute conversation token & stage summary from pre-loaded TokenUsageLog rows."""
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in rows:
        key = (r.stage, r.provider, r.model)
        if key not in grouped:
            grouped[key] = {
                "stage": r.stage,
                "provider": r.provider,
                "model": r.model,
                "input_tokens": 0,
                "uncached_input_tokens": 0,
                "cached_input_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
                "estimated_cost_usd": 0.0,
                "actual_cost_usd": 0.0,
                "calls": 0,
            }
        g = grouped[key]
        g["input_tokens"] += r.input_tokens
        g["uncached_input_tokens"] += r.uncached_input_tokens
        g["cached_input_tokens"] += r.cached_input_tokens
        g["cache_write_tokens"] += r.cache_write_tokens
        g["output_tokens"] += r.output_tokens
        g["reasoning_tokens"] += r.reasoning_tokens
        g["total_tokens"] += r.total_tokens
        g["estimated_cost_usd"] += r.estimated_cost_usd
        g["actual_cost_usd"] += r.actual_cost_usd
        g["calls"] += 1

    stages = sorted(
        [
            {
                **g,
                "estimated_cost_usd": round(g["estimated_cost_usd"], 6),
                "actual_cost_usd": round(g["actual_cost_usd"], 6),
            }
            for g in grouped.values()
        ],
        key=lambda x: x["stage"],
    )
    total_in = sum(s["input_tokens"] for s in stages)
    total_cached = sum(s["cached_input_tokens"] for s in stages)
    total_write = sum(s["cache_write_tokens"] for s in stages)
    total_out = sum(s["output_tokens"] for s in stages)
    total_tok = sum(s["total_tokens"] for s in stages)
    est_cost = round(sum(s["estimated_cost_usd"] for s in stages), 6)
    act_cost = round(sum(s["actual_cost_usd"] for s in stages), 6)
    cache_hit_pct = round((total_cached / total_in) * 100, 1) if total_in > 0 else 0.0
    return {
        "input_tokens": total_in,
        "cached_input_tokens": total_cached,
        "cache_write_tokens": total_write,
        "uncached_input_tokens": max(0, total_in - total_cached - total_write),
        "cache_hit_pct": cache_hit_pct,
        "output_tokens": total_out,
        "total_tokens": total_tok,
        "estimated_cost_usd": est_cost,
        "actual_cost_usd": act_cost,
        "local_actual_cost_usd": 0.0,
        "stages": stages,
    }


def get_conversation_token_summary(session: Session, conversation_id: str) -> dict[str, Any]:
    rows = session.execute(
        select(TokenUsageLog)
        .where(TokenUsageLog.conversation_id == conversation_id)
        .order_by(TokenUsageLog.id.asc())
    ).scalars().all()
    return summarize_token_logs(list(rows))


def get_conversations_token_summaries(
    session: Session, conversation_ids: list[str]
) -> dict[str, dict[str, Any]]:
    """Batch-load token summaries for multiple conversations in a single SQL query."""
    if not conversation_ids:
        return {}
    rows = session.execute(
        select(TokenUsageLog)
        .where(TokenUsageLog.conversation_id.in_(conversation_ids))
        .order_by(TokenUsageLog.id.asc())
    ).scalars().all()
    by_conv: dict[str, list[TokenUsageLog]] = {cid: [] for cid in conversation_ids}
    for r in rows:
        if r.conversation_id in by_conv:
            by_conv[r.conversation_id].append(r)
    return {cid: summarize_token_logs(c_rows) for cid, c_rows in by_conv.items()}


def serialize_stage_rows(rows: list[TokenUsageLog]) -> list[dict[str, Any]]:
    return [
        {
            "stage": r.stage,
            "provider": r.provider,
            "model": r.model,
            "input_tokens": r.input_tokens,
            "uncached_input_tokens": r.uncached_input_tokens,
            "cached_input_tokens": r.cached_input_tokens,
            "cache_write_tokens": r.cache_write_tokens,
            "output_tokens": r.output_tokens,
            "reasoning_tokens": r.reasoning_tokens,
            "total_tokens": r.total_tokens,
            "estimated_cost_usd": round(r.estimated_cost_usd, 6),
            "actual_cost_usd": round(r.actual_cost_usd, 6),
            "duration_ms": r.duration_ms,
            "ttft_ms": r.ttft_ms,
        }
        for r in rows
    ]


def get_message_stage_breakdown(session: Session, message_id: str) -> list[dict[str, Any]]:
    rows = session.execute(
        select(TokenUsageLog)
        .where(TokenUsageLog.message_id == message_id)
        .order_by(TokenUsageLog.id.asc())
    ).scalars().all()
    return serialize_stage_rows(list(rows))


def parse_json_safe(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default
