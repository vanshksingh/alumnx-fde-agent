"""Application configuration loaded from environment variables.

Supports independent chat and embedding providers:
- Local development: AI_PROVIDER=ollama, EMBEDDING_PROVIDER=ollama
- Production: AI_PROVIDER=openai|gemini, EMBEDDING_PROVIDER=openai|gemini|ollama
- Database: DATABASE_URL (pooled Neon Postgres in prod) or local SQLite when unset
- No silent cross-provider fallback under any circumstances.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def _split_csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Central runtime configuration for local and production environments."""

    environment: str
    is_serverless: bool
    project_root: Path
    data_dir: Path
    db_path: Path
    uploads_dir: Path
    kb_pdf_path: Path

    # Database (Neon PostgreSQL in prod, SQLite only for local dev/tests when DATABASE_URL unset)
    database_url: str
    database_url_unpooled: str
    db_pool_size: int
    db_max_overflow: int

    # Chat and embedding providers (independently configurable, no silent fallback)
    ai_provider: str
    embedding_provider: str

    # Ollama (local development)
    ollama_base_url: str
    ollama_chat_model: str
    ollama_fast_model: str
    ollama_embed_model: str

    # OpenAI (production option, defaults to GPT-6 Luna with reasoning effort=none)
    openai_api_key: str
    openai_model: str
    openai_fast_model: str
    openai_embed_model: str
    openai_reasoning_effort: str
    openai_prompt_cache_ttl: str
    openai_base_url: str

    # Google Gemini (production option)
    gemini_api_key: str
    gemini_model: str
    gemini_fast_model: str
    gemini_embed_model: str

    # External MCP dependency (never expose to frontend or logs)
    alumnx_mcp_url: str
    mcp_timeout_seconds: float
    mcp_max_retries: int

    # Security and authentication
    session_cookie_name: str
    session_ttl_hours: int
    guest_session_ttl_hours: int
    secure_cookies: bool
    rate_limit_chat_per_min: int
    rate_limit_guest_per_min: int
    rate_limit_auth_per_min: int
    rate_limit_guest_init_per_hour: int
    rate_limit_chat_ip_per_min: int
    rate_limit_chat_ip_per_day: int
    daily_global_cost_limit_usd: float
    max_user_message_chars: int
    admin_email: str
    admin_password: str
    auto_index_kb_on_startup: bool
    require_mcp_consent: bool

    # Upload and RAG budgets
    max_upload_bytes: int
    rag_min_score: float
    rag_min_vector_score: float
    rag_context_token_budget: int
    history_max_recent_turns: int
    summary_trigger_turns: int

    # CORS
    cors_origins: tuple[str, ...]

    @property
    def active_chat_model(self) -> str:
        if self.ai_provider == "openai":
            return self.openai_model
        if self.ai_provider == "gemini":
            return self.gemini_model
        return self.ollama_chat_model

    @property
    def active_fast_model(self) -> str:
        if self.ai_provider == "openai":
            return self.openai_fast_model or self.openai_model
        if self.ai_provider == "gemini":
            return self.gemini_fast_model or self.gemini_model
        return self.ollama_fast_model or self.ollama_chat_model

    @property
    def active_embed_model(self) -> str:
        if self.embedding_provider == "openai":
            return self.openai_embed_model
        if self.embedding_provider == "gemini":
            return self.gemini_embed_model
        return self.ollama_embed_model

    @property
    def llm_provider(self) -> str:
        """Backwards-compatible alias for ai_provider."""
        return self.ai_provider

    @property
    def effective_database_url(self) -> str:
        if self.database_url:
            return normalize_database_url(self.database_url)
        return f"sqlite:///{self.db_path}"

    @property
    def is_postgres(self) -> bool:
        return self.effective_database_url.startswith("postgresql")


def normalize_database_url(url: str) -> str:
    """Normalize Postgres URLs to use psycopg v3 driver."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


def get_settings() -> Settings:
    """Return validated runtime settings from environment variables."""
    is_serverless = _as_bool(os.getenv("VERCEL"), False) or _as_bool(os.getenv("SERVERLESS"), False)
    env = os.getenv("APP_ENV", "production" if is_serverless else "development").strip().lower()
    default_data_dir = "/tmp/alumnx_data" if is_serverless else str(PROJECT_ROOT / "data")
    data_dir = Path(os.getenv("DATA_DIR", default_data_dir))
    db_path = Path(os.getenv("DB_PATH", str(data_dir / "alumnx.db")))
    uploads_dir = Path(os.getenv("UPLOADS_DIR", str(data_dir / "uploads")))

    ai_provider = (os.getenv("AI_PROVIDER") or os.getenv("LLM_PROVIDER") or "ollama").strip().lower()
    embed_provider = (os.getenv("EMBEDDING_PROVIDER") or ai_provider).strip().lower()
    embed_override = os.getenv("EMBEDDING_MODEL", "").strip()

    default_cors = (
        "http://127.0.0.1:5173,"
        "http://localhost:5173,"
        "http://127.0.0.1:4173,"
        "http://localhost:4173"
    )
    cors_raw = os.getenv("CORS_ORIGINS", default_cors)
    cors_list = list(_split_csv(cors_raw))
    vercel_url = os.getenv("VERCEL_URL", "").strip()
    if vercel_url:
        origin = vercel_url if vercel_url.startswith("http") else f"https://{vercel_url}"
        if origin not in cors_list:
            cors_list.append(origin)

    openai_model = os.getenv("OPENAI_MODEL", "gpt-6-luna").strip() or "gpt-6-luna"
    openai_fast = os.getenv("OPENAI_FAST_MODEL", openai_model).strip() or openai_model
    openai_embed = embed_override if (embed_provider == "openai" and embed_override) else (
        os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small").strip() or "text-embedding-3-small"
    )

    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip() or "gemini-3.1-flash-lite"
    gemini_fast = os.getenv("GEMINI_FAST_MODEL", gemini_model).strip() or gemini_model
    gemini_embed = embed_override if (embed_provider == "gemini" and embed_override) else (
        os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001").strip() or "gemini-embedding-001"
    )

    ollama_chat = os.getenv("OLLAMA_CHAT_MODEL", "qwen3.5:4b").strip() or "qwen3.5:4b"
    ollama_fast = os.getenv("OLLAMA_FAST_MODEL", ollama_chat).strip() or ollama_chat
    ollama_embed = embed_override if (embed_provider == "ollama" and embed_override) else (
        os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text:latest").strip() or "nomic-embed-text:latest"
    )

    s = Settings(
        environment=env,
        is_serverless=is_serverless,
        project_root=PROJECT_ROOT,
        data_dir=data_dir,
        db_path=db_path,
        uploads_dir=uploads_dir,
        kb_pdf_path=Path(
            os.getenv("KB_PDF_PATH", str(PROJECT_ROOT / "Alumnx-AI-Labs-Overview.pdf"))
        ),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        database_url_unpooled=(
            os.getenv("DATABASE_URL_UNPOOLED", "").strip()
            or os.getenv("DATABASE_URL", "").strip()
        ),
        db_pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        db_max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
        ai_provider=ai_provider,
        embedding_provider=embed_provider,
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"),
        ollama_chat_model=ollama_chat,
        ollama_fast_model=ollama_fast,
        ollama_embed_model=ollama_embed,
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=openai_model,
        openai_fast_model=openai_fast,
        openai_embed_model=openai_embed,
        openai_reasoning_effort=os.getenv("OPENAI_REASONING_EFFORT", "none").strip().lower(),
        openai_prompt_cache_ttl=os.getenv("OPENAI_PROMPT_CACHE_TTL", "default").strip().lower(),
        openai_base_url=os.getenv("OPENAI_BASE_URL", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=gemini_model,
        gemini_fast_model=gemini_fast,
        gemini_embed_model=gemini_embed,
        alumnx_mcp_url=os.getenv("ALUMNX_MCP_URL", "").strip(),
        mcp_timeout_seconds=float(os.getenv("MCP_TIMEOUT_SECONDS", "25")),
        mcp_max_retries=int(os.getenv("MCP_MAX_RETRIES", "2")),
        session_cookie_name=os.getenv("SESSION_COOKIE_NAME", "alumnx_session").strip(),
        session_ttl_hours=int(os.getenv("SESSION_TTL_HOURS", str(24 * 7))),
        guest_session_ttl_hours=int(os.getenv("GUEST_SESSION_TTL_HOURS", "24")),
        secure_cookies=_as_bool(os.getenv("SECURE_COOKIES"), env == "production"),
        rate_limit_chat_per_min=int(os.getenv("RATE_LIMIT_CHAT_PER_MIN", "20")),
        rate_limit_guest_per_min=int(os.getenv("RATE_LIMIT_GUEST_PER_MIN", "10")),
        rate_limit_auth_per_min=int(os.getenv("RATE_LIMIT_AUTH_PER_MIN", "12")),
        rate_limit_guest_init_per_hour=int(os.getenv("RATE_LIMIT_GUEST_INIT_PER_HOUR", "15")),
        rate_limit_chat_ip_per_min=int(os.getenv("RATE_LIMIT_CHAT_IP_PER_MIN", "25")),
        rate_limit_chat_ip_per_day=int(os.getenv("RATE_LIMIT_CHAT_IP_PER_DAY", "120")),
        daily_global_cost_limit_usd=float(os.getenv("DAILY_GLOBAL_COST_LIMIT_USD", "2.0")),
        max_user_message_chars=int(os.getenv("MAX_USER_MESSAGE_CHARS", "2500")),
        admin_email=os.getenv("ADMIN_EMAIL", "").strip().lower(),
        admin_password=os.getenv("ADMIN_PASSWORD", ""),
        auto_index_kb_on_startup=_as_bool(
            os.getenv("AUTO_INDEX_KB_ON_STARTUP"),
            not is_serverless,
        ),
        require_mcp_consent=_as_bool(os.getenv("REQUIRE_MCP_CONSENT"), False),
        max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))),
        rag_min_score=float(os.getenv("RAG_MIN_SCORE", "0.34")),
        rag_min_vector_score=float(os.getenv("RAG_MIN_VECTOR_SCORE", "0.44")),
        rag_context_token_budget=int(os.getenv("RAG_CONTEXT_TOKEN_BUDGET", "1300")),
        history_max_recent_turns=int(os.getenv("HISTORY_MAX_RECENT_TURNS", "4")),
        summary_trigger_turns=int(os.getenv("SUMMARY_TRIGGER_TURNS", "8")),
        cors_origins=tuple(cors_list),
    )

    if not is_serverless:
        s.data_dir.mkdir(parents=True, exist_ok=True)
        s.uploads_dir.mkdir(parents=True, exist_ok=True)
        if not s.is_postgres:
            s.db_path.parent.mkdir(parents=True, exist_ok=True)
    return s


# Backwards-compatible re-export for existing callers and tests
from .services.pricing import PRICING_REGISTRY, estimate_cost_usd  # noqa: E402,F401
