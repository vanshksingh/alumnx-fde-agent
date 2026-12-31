"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    """Central runtime configuration for local-first Ollama execution."""

    project_root: Path
    data_dir: Path
    db_path: Path
    uploads_dir: Path
    kb_pdf_path: Path

    llm_provider: str
    ollama_base_url: str
    ollama_chat_model: str
    ollama_embed_model: str

    # External MCP dependency (never expose to frontend or logs)
    alumnx_mcp_url: str

    # API-equivalent reference pricing (USD per 1M tokens) for cost estimation
    # Local Ollama inference itself has $0.00 direct API spend.
    est_input_cost_per_1m: float
    est_output_cost_per_1m: float
    est_embed_cost_per_1m: float

    max_upload_bytes: int
    cors_origins: tuple[str, ...] = (
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    )


def get_settings() -> Settings:
    """Return validated settings from current env and ensure local directories exist."""
    data_dir = Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data")))
    s = Settings(
        project_root=PROJECT_ROOT,
        data_dir=data_dir,
        db_path=Path(os.getenv("DB_PATH", str(data_dir / "alumnx.db"))),
        uploads_dir=Path(os.getenv("UPLOADS_DIR", str(data_dir / "uploads"))),
        kb_pdf_path=Path(
            os.getenv("KB_PDF_PATH", str(PROJECT_ROOT / "Alumnx-AI-Labs-Overview.pdf"))
        ),
        llm_provider=os.getenv("LLM_PROVIDER", "ollama"),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/"),
        ollama_chat_model=os.getenv("OLLAMA_CHAT_MODEL", "qwen3.5:4b"),
        ollama_embed_model=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text:latest"),
        alumnx_mcp_url=os.getenv("ALUMNX_MCP_URL", "").strip(),
        est_input_cost_per_1m=float(os.getenv("EST_INPUT_COST_PER_1M", "0.15")),
        est_output_cost_per_1m=float(os.getenv("EST_OUTPUT_COST_PER_1M", "0.60")),
        est_embed_cost_per_1m=float(os.getenv("EST_EMBED_COST_PER_1M", "0.02")),
        max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))),
    )
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.uploads_dir.mkdir(parents=True, exist_ok=True)
    s.db_path.parent.mkdir(parents=True, exist_ok=True)
    return s


# Reference API-equivalent pricing table ONLY (USD per 1M tokens).
# Zero cloud LLM SDKs, API calls, or fallbacks exist in this project.
# Local Ollama inference itself has $0.00 direct API spend.
# If switched to an OpenAI-compatible endpoint later, live token counts come from
# response.usage.prompt_tokens / completion_tokens (Chat Completions) or
# response.usage.input_tokens / output_tokens (Responses API).
MODEL_PRICING_PER_1M: dict[str, dict[str, float]] = {
    "qwen3.5:4b": {"input": 0.15, "output": 0.60},
    "nomic-embed-text:latest": {"input": 0.02, "output": 0.0},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
}


def estimate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    is_embedding: bool = False,
    model: str | None = None,
    settings: Settings | None = None,
) -> float:
    """Compute API-equivalent estimated cost in USD for token accounting."""
    cfg = settings or get_settings()
    rates = MODEL_PRICING_PER_1M.get(model or "", {})
    if is_embedding:
        embed_rate = rates.get("input", cfg.est_embed_cost_per_1m)
        return round((input_tokens / 1_000_000.0) * embed_rate, 6)
    in_rate = rates.get("input", cfg.est_input_cost_per_1m)
    out_rate = rates.get("output", cfg.est_output_cost_per_1m)
    in_cost = (input_tokens / 1_000_000.0) * in_rate
    out_cost = (output_tokens / 1_000_000.0) * out_rate
    return round(in_cost + out_cost, 6)
