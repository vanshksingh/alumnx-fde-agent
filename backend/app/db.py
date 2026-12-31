"""SQLite persistence layer for KB chunks, conversations, resumes, jobs, and analytics."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import get_settings


def utc_now_iso() -> str:
    """Return ISO-8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS kb_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    section_title TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    embedding BLOB NOT NULL,
    embedding_dim INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    last_message_preview TEXT DEFAULT '',
    active_resume_id TEXT,
    category TEXT DEFAULT 'Others',
    human_feedback TEXT,
    ai_sentiment TEXT DEFAULT 'neutral',
    ai_sentiment_reason TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    message_type TEXT NOT NULL DEFAULT 'text',
    citations_json TEXT DEFAULT '[]',
    metadata_json TEXT DEFAULT '{}',
    question_category TEXT,
    human_feedback TEXT CHECK(human_feedback IN ('happy', 'neutral', 'not_happy') OR human_feedback IS NULL),
    ai_sentiment TEXT CHECK(ai_sentiment IN ('happy', 'neutral', 'not_happy') OR ai_sentiment IS NULL),
    ai_sentiment_reason TEXT DEFAULT '',
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    estimated_cost_usd REAL DEFAULT 0.0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS token_usage_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    message_id TEXT,
    stage TEXT NOT NULL,
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS resumes (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    file_ext TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    structured_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS job_recommendations (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    resume_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    jobs_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tokens_conv ON token_usage_logs(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tokens_msg ON token_usage_logs(message_id);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a configured SQLite connection."""
    path = db_path or get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager that commits on success and rolls back on error."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Create tables and indexes if they do not exist."""
    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)


def log_token_usage(
    conn: sqlite3.Connection,
    *,
    conversation_id: str,
    message_id: str | None,
    stage: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    estimated_cost_usd: float,
    duration_ms: int = 0,
) -> None:
    """Insert a stage-level token consumption record."""
    total_tokens = int(input_tokens) + int(output_tokens)
    conn.execute(
        """
        INSERT INTO token_usage_logs (
            conversation_id, message_id, stage, model,
            input_tokens, output_tokens, total_tokens,
            estimated_cost_usd, duration_ms, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            conversation_id,
            message_id,
            stage,
            model,
            int(input_tokens),
            int(output_tokens),
            total_tokens,
            float(estimated_cost_usd),
            int(duration_ms),
            utc_now_iso(),
        ),
    )


def get_conversation_token_summary(conn: sqlite3.Connection, conversation_id: str) -> dict[str, Any]:
    """Aggregate stage-wise and total token usage for a conversation."""
    rows = conn.execute(
        """
        SELECT stage, model,
               SUM(input_tokens) AS input_tokens,
               SUM(output_tokens) AS output_tokens,
               SUM(total_tokens) AS total_tokens,
               SUM(estimated_cost_usd) AS estimated_cost_usd,
               COUNT(*) AS calls
        FROM token_usage_logs
        WHERE conversation_id = ?
        GROUP BY stage, model
        ORDER BY stage
        """,
        (conversation_id,),
    ).fetchall()
    stages = [dict(r) for r in rows]
    total_in = sum(s["input_tokens"] or 0 for s in stages)
    total_out = sum(s["output_tokens"] or 0 for s in stages)
    total_tok = sum(s["total_tokens"] or 0 for s in stages)
    total_cost = round(sum(s["estimated_cost_usd"] or 0.0 for s in stages), 6)
    return {
        "input_tokens": total_in,
        "output_tokens": total_out,
        "total_tokens": total_tok,
        "estimated_cost_usd": total_cost,
        "local_actual_cost_usd": 0.0,
        "stages": stages,
    }


def get_message_stage_breakdown(conn: sqlite3.Connection, message_id: str) -> list[dict[str, Any]]:
    """Return stage-wise token breakdown for a single assistant message."""
    rows = conn.execute(
        """
        SELECT stage, model, input_tokens, output_tokens, total_tokens, estimated_cost_usd, duration_ms
        FROM token_usage_logs
        WHERE message_id = ?
        ORDER BY id ASC
        """,
        (message_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def parse_json_safe(raw: str | None, default: Any) -> Any:
    """Safely decode JSON strings stored in SQLite."""
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default
