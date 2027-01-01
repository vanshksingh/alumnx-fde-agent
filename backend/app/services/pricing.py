"""Dated provider/model pricing registry and billable cost calculation.

Separates:
- Direct local spend ($0.00 for local Ollama inference)
- API-equivalent / billable USD cost including uncached input, cached input read,
  cache writes, output tokens, reasoning tokens, and embeddings.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelPricing:
    provider: str
    model: str
    input_per_1m: float
    cached_input_per_1m: float
    cache_write_per_1m: float
    output_per_1m: float
    reasoning_per_1m: float
    currency: str
    effective_date: str
    cache_min_tokens: int
    cache_mode: str  # "none" | "implicit" | "explicit_or_implicit"
    notes: str = ""
    is_local: bool = False


# Verified against official docs as of December 2026.
PRICING_REGISTRY: dict[str, ModelPricing] = {
    # Local Ollama models ($0.00 actual spend; API-equivalent uses GPT-6 Luna as reference)
    "qwen3.5:4b": ModelPricing(
        provider="ollama",
        model="qwen3.5:4b",
        input_per_1m=0.10,
        cached_input_per_1m=0.01,
        cache_write_per_1m=0.125,
        output_per_1m=0.50,
        reasoning_per_1m=0.50,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=0,
        cache_mode="none",
        is_local=True,
        notes="Actual local spend is $0.00. API-equivalent uses gpt-6-luna reference rates.",
    ),
    "nomic-embed-text:latest": ModelPricing(
        provider="ollama",
        model="nomic-embed-text:latest",
        input_per_1m=0.02,
        cached_input_per_1m=0.02,
        cache_write_per_1m=0.0,
        output_per_1m=0.0,
        reasoning_per_1m=0.0,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=0,
        cache_mode="none",
        is_local=True,
        notes="Actual local spend is $0.00. API-equivalent uses text-embedding-3-small rate.",
    ),
    "nomic-embed-text": ModelPricing(
        provider="ollama",
        model="nomic-embed-text",
        input_per_1m=0.02,
        cached_input_per_1m=0.02,
        cache_write_per_1m=0.0,
        output_per_1m=0.0,
        reasoning_per_1m=0.0,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=0,
        cache_mode="none",
        is_local=True,
        notes="Actual local spend is $0.00. API-equivalent uses text-embedding-3-small rate.",
    ),
    # OpenAI models (standard tier <=272K context)
    "gpt-6-luna": ModelPricing(
        provider="openai",
        model="gpt-6-luna",
        input_per_1m=0.10,
        cached_input_per_1m=0.01,
        cache_write_per_1m=0.125,
        output_per_1m=0.50,
        reasoning_per_1m=0.50,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=1024,
        cache_mode="implicit",
        notes="Standard tier <=272K prompt tokens. Supports reasoning.effort='none'.",
    ),
    "gpt-5.6-luna": ModelPricing(
        provider="openai",
        model="gpt-5.6-luna",
        input_per_1m=0.20,
        cached_input_per_1m=0.02,
        cache_write_per_1m=0.25,
        output_per_1m=1.20,
        reasoning_per_1m=1.20,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=1024,
        cache_mode="implicit",
        notes="Previous Luna tier kept for comparison.",
    ),
    "gpt-4o-mini": ModelPricing(
        provider="openai",
        model="gpt-4o-mini",
        input_per_1m=0.15,
        cached_input_per_1m=0.075,
        cache_write_per_1m=0.15,
        output_per_1m=0.60,
        reasoning_per_1m=0.60,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=1024,
        cache_mode="implicit",
        notes="Legacy comparison model.",
    ),
    "text-embedding-3-small": ModelPricing(
        provider="openai",
        model="text-embedding-3-small",
        input_per_1m=0.02,
        cached_input_per_1m=0.02,
        cache_write_per_1m=0.0,
        output_per_1m=0.0,
        reasoning_per_1m=0.0,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=0,
        cache_mode="none",
        notes="OpenAI text embeddings (1536 dims default).",
    ),
    # Google Gemini models
    "gemini-3.1-flash-lite": ModelPricing(
        provider="gemini",
        model="gemini-3.1-flash-lite",
        input_per_1m=0.25,
        cached_input_per_1m=0.025,
        cache_write_per_1m=0.25,
        output_per_1m=1.50,
        reasoning_per_1m=1.50,
        currency="USD",
        effective_date="2027-01-01",
        cache_min_tokens=4096,
        cache_mode="explicit_or_implicit",
        notes="Official Google AI Studio / Cloud paid-tier rates ($0.25 in / $0.025 cached / $1.50 out per 1M). Gemini 3 context caching minimum is 4,096 tokens.",
    ),
    "gemini-embedding-001": ModelPricing(
        provider="gemini",
        model="gemini-embedding-001",
        input_per_1m=0.15,
        cached_input_per_1m=0.15,
        cache_write_per_1m=0.0,
        output_per_1m=0.0,
        reasoning_per_1m=0.0,
        currency="USD",
        effective_date="2027-01-01",
        cache_min_tokens=0,
        cache_mode="none",
        notes="Google Gemini standard text embeddings.",
    ),
    "gemini-3.8-flash": ModelPricing(
        provider="gemini",
        model="gemini-3.8-flash",
        input_per_1m=0.75,
        cached_input_per_1m=0.15,
        cache_write_per_1m=0.75,
        output_per_1m=3.00,
        reasoning_per_1m=3.00,
        currency="USD",
        effective_date="2027-01-01",
        cache_min_tokens=1024,
        cache_mode="explicit_or_implicit",
        notes="Cached read reflects Jan 1 2027 rate ($0.15/1M; $0.075/1M through Dec 31 2026).",
    ),
    "gemini-4-hydrogen": ModelPricing(
        provider="gemini",
        model="gemini-4-hydrogen",
        input_per_1m=0.50,
        cached_input_per_1m=0.025,
        cache_write_per_1m=0.625,
        output_per_1m=2.50,
        reasoning_per_1m=2.50,
        currency="USD",
        effective_date="2027-01-12",
        cache_min_tokens=2048,
        cache_mode="implicit",
        notes="Gemini 4 implicit caching only (no storage fee). 1.25x cache write applies Jan 12 2027.",
    ),
    "gemini-2.5-flash": ModelPricing(
        provider="gemini",
        model="gemini-2.5-flash",
        input_per_1m=0.30,
        cached_input_per_1m=0.075,
        cache_write_per_1m=0.30,
        output_per_1m=2.50,
        reasoning_per_1m=2.50,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=1024,
        cache_mode="explicit_or_implicit",
        notes="Legacy comparison model.",
    ),
    "gemini-embedding-2": ModelPricing(
        provider="gemini",
        model="gemini-embedding-2",
        input_per_1m=0.20,
        cached_input_per_1m=0.20,
        cache_write_per_1m=0.0,
        output_per_1m=0.0,
        reasoning_per_1m=0.0,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=0,
        cache_mode="none",
        notes="Gemini multimodal text embedding rate.",
    ),
}

# Backwards-compatible simplified lookup
MODEL_PRICING_PER_1M: dict[str, dict[str, float]] = {
    name: {
        "input": p.input_per_1m,
        "cached_input": p.cached_input_per_1m,
        "cache_write": p.cache_write_per_1m,
        "output": p.output_per_1m,
    }
    for name, p in PRICING_REGISTRY.items()
}


def get_model_pricing(model: str | None, provider: str | None = None) -> ModelPricing:
    """Resolve pricing entry for a model name (with exact then prefix fallback)."""
    key = (model or "").strip().lower()
    if key in PRICING_REGISTRY:
        return PRICING_REGISTRY[key]
    for known, entry in PRICING_REGISTRY.items():
        if key and (key.startswith(known) or known.startswith(key)):
            return entry
    # Env-configurable default fallback (uses GPT-6 Luna reference rates)
    default_in = float(os.getenv("EST_INPUT_COST_PER_1M", "0.10"))
    default_out = float(os.getenv("EST_OUTPUT_COST_PER_1M", "0.50"))
    return ModelPricing(
        provider=provider or "unknown",
        model=model or "unknown",
        input_per_1m=default_in,
        cached_input_per_1m=round(default_in * 0.10, 4),
        cache_write_per_1m=round(default_in * 1.25, 4),
        output_per_1m=default_out,
        reasoning_per_1m=default_out,
        currency="USD",
        effective_date="2026-12-31",
        cache_min_tokens=1024,
        cache_mode="implicit",
        notes="Fallback reference rate.",
        is_local=(provider == "ollama"),
    )


def calculate_billable_cost(
    *,
    model: str | None,
    provider: str | None = None,
    input_tokens: int = 0,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
    output_tokens: int = 0,
    reasoning_tokens: int = 0,
    is_embedding: bool = False,
) -> dict[str, Any]:
    """Calculate billable and API-equivalent cost breakdown in USD.

    Note: `input_tokens` represents TOTAL prompt input tokens reported by the API,
    so `uncached_input_tokens = max(0, input_tokens - cached_input_tokens - cache_write_tokens)`.
    Cached input tokens are NEVER treated as eliminated tokens; they are billed at the
    discounted cache read rate.
    """
    pricing = get_model_pricing(model, provider=provider)
    total_in = max(0, int(input_tokens))
    cached_in = min(total_in, max(0, int(cached_input_tokens)))
    write_in = min(max(0, total_in - cached_in), max(0, int(cache_write_tokens)))
    uncached_in = max(0, total_in - cached_in - write_in)
    out_tok = max(0, int(output_tokens))
    reason_tok = max(0, int(reasoning_tokens))

    if is_embedding:
        embed_cost = (total_in / 1_000_000.0) * pricing.input_per_1m
        actual_cost = 0.0 if (provider == "ollama" or pricing.is_local) else embed_cost
        return {
            "uncached_input_tokens": total_in,
            "cached_input_tokens": 0,
            "cache_write_tokens": 0,
            "estimated_cost_usd": round(embed_cost, 6),
            "actual_cost_usd": round(actual_cost, 6),
            "effective_date": pricing.effective_date,
            "currency": pricing.currency,
        }

    # Avoid double-counting reasoning tokens when providers already include them in output_tokens.
    # For OpenAI Responses API & Gemini usage_metadata, we store reasoning_tokens separately for reporting
    # and only bill extra if output_tokens < reasoning_tokens (defensive).
    billable_out = max(out_tok, reason_tok)

    uncached_cost = (uncached_in / 1_000_000.0) * pricing.input_per_1m
    cached_cost = (cached_in / 1_000_000.0) * pricing.cached_input_per_1m
    write_cost = (write_in / 1_000_000.0) * pricing.cache_write_per_1m
    output_cost = (billable_out / 1_000_000.0) * pricing.output_per_1m

    total_equiv_cost = uncached_cost + cached_cost + write_cost + output_cost
    actual_cost = 0.0 if (provider == "ollama" or pricing.is_local) else total_equiv_cost

    return {
        "uncached_input_tokens": uncached_in,
        "cached_input_tokens": cached_in,
        "cache_write_tokens": write_in,
        "estimated_cost_usd": round(total_equiv_cost, 6),
        "actual_cost_usd": round(actual_cost, 6),
        "effective_date": pricing.effective_date,
        "currency": pricing.currency,
    }


def estimate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    is_embedding: bool = False,
    model: str | None = None,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
    reasoning_tokens: int = 0,
    provider: str | None = None,
    settings: Any = None,
) -> float:
    """Backwards-compatible helper returning API-equivalent USD cost."""
    _ = settings
    return float(
        calculate_billable_cost(
            model=model,
            provider=provider,
            input_tokens=input_tokens,
            cached_input_tokens=cached_input_tokens,
            cache_write_tokens=cache_write_tokens,
            output_tokens=output_tokens,
            reasoning_tokens=reasoning_tokens,
            is_embedding=is_embedding,
        )["estimated_cost_usd"]
    )


def serialize_pricing_registry() -> list[dict[str, Any]]:
    """Expose sanitized pricing metadata for analytics dashboard display."""
    seen: set[tuple[str, str]] = set()
    rows: list[dict[str, Any]] = []
    for entry in PRICING_REGISTRY.values():
        key = (entry.provider, entry.model)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "provider": entry.provider,
                "model": entry.model,
                "input_per_1m": entry.input_per_1m,
                "cached_input_per_1m": entry.cached_input_per_1m,
                "cache_write_per_1m": entry.cache_write_per_1m,
                "output_per_1m": entry.output_per_1m,
                "currency": entry.currency,
                "effective_date": entry.effective_date,
                "cache_min_tokens": entry.cache_min_tokens,
                "cache_mode": entry.cache_mode,
                "is_local": entry.is_local,
                "notes": entry.notes,
            }
        )
    return rows
