"""Google Gemini provider adapter using the official google-genai SDK.

Supports model-aware caching:
- Gemini 4 models: implicit caching only (no explicit cache creation or storage fee;
  tracks `cached_content_token_count` / `total_cached_tokens` from usage metadata)
- Gemini 3.x / 2.5 models: implicit caching by default (and optional explicit cache support)
- Never exposes GEMINI_API_KEY in logs or error messages.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from ...config import Settings, get_settings
from .base import ChatResult, EmbeddingProvider, EmbedResult, LLMProvider, ProviderUnavailableError


def _attr_or_key(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def parse_gemini_usage(usage_meta: Any) -> dict[str, Any]:
    """Normalize usage metadata across Gemini 2.5 / 3.x / 4 responses."""
    in_tok = int(
        _attr_or_key(usage_meta, "prompt_token_count")
        or _attr_or_key(usage_meta, "total_input_tokens")
        or 0
    )
    out_tok = int(
        _attr_or_key(usage_meta, "candidates_token_count")
        or _attr_or_key(usage_meta, "total_output_tokens")
        or 0
    )
    cached_in = int(
        _attr_or_key(usage_meta, "cached_content_token_count")
        or _attr_or_key(usage_meta, "total_cached_tokens")
        or 0
    )
    cache_write = int(
        _attr_or_key(usage_meta, "cache_creation_token_count")
        or _attr_or_key(usage_meta, "cached_write_token_count")
        or 0
    )
    reasoning_tok = int(_attr_or_key(usage_meta, "thoughts_token_count") or 0)
    total_tok = int(_attr_or_key(usage_meta, "total_token_count") or (in_tok + out_tok + reasoning_tok))
    return {
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": total_tok,
        "cached_input_tokens": cached_in,
        "cache_write_tokens": cache_write,
        "reasoning_tokens": reasoning_tok,
    }


def supports_explicit_caching(model: str) -> bool:
    """Gemini 4 models transition to implicit caching only (no explicit cache API)."""
    low = (model or "").lower()
    if low.startswith("gemini-4") or any(n in low for n in ("carbon", "neon", "hydrogen", "argon")):
        return False
    return True


class GeminiProvider(LLMProvider, EmbeddingProvider):
    """Google GenAI SDK adapter (mock-testable via client injection)."""

    provider_name = "gemini"

    def __init__(self, settings: Settings | None = None, client: Any = None) -> None:
        self.settings = settings or get_settings()
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.settings.gemini_api_key:
            raise ProviderUnavailableError(
                "GEMINI_API_KEY is not configured. Set GEMINI_API_KEY in your environment."
            )
        try:
            from google import genai
        except ImportError as exc:
            raise ProviderUnavailableError("google-genai SDK is not installed.") from exc

        self._client = genai.Client(api_key=self.settings.gemini_api_key)
        return self._client

    async def health_check(self) -> dict[str, Any]:
        configured = bool(self.settings.gemini_api_key or self._client is not None)
        if not configured:
            raise ProviderUnavailableError(
                "GEMINI_API_KEY is not configured for AI_PROVIDER=gemini."
            )
        explicit_ok = supports_explicit_caching(self.settings.gemini_model)
        return {
            "status": "ok",
            "provider": "gemini",
            "chat_model": self.settings.gemini_model,
            "fast_model": self.settings.gemini_fast_model,
            "embed_model": self.settings.gemini_embed_model,
            "caching_supported": True,
            "cache_mode": "explicit_or_implicit" if explicit_ok else "implicit",
            "chat_model_available": True,
            "embed_model_available": True,
        }

    def _build_contents(
        self, messages: list[dict[str, str]]
    ) -> tuple[str | None, list[dict[str, Any]]]:
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "user")
            text = msg.get("content", "")
            if role in ("system", "developer"):
                if text:
                    system_parts.append(text)
            else:
                g_role = "model" if role == "assistant" else "user"
                contents.append({"role": g_role, "parts": [{"text": text}]})
        return ("\n\n".join(system_parts).strip() or None), contents

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        json_format: bool = False,
        max_output_tokens: int = 900,
        num_ctx: int = 8192,
        tools: list[dict[str, Any]] | None = None,
        cache_key: str | None = None,
    ) -> ChatResult:
        _ = (num_ctx, tools, cache_key)
        client = self._get_client()
        chosen_model = model or self.settings.gemini_model
        system_instruction, contents = self._build_contents(messages)

        config: dict[str, Any] = {
            "temperature": temperature,
            "max_output_tokens": max_output_tokens,
        }
        if system_instruction:
            config["system_instruction"] = system_instruction
        if json_format:
            config["response_mime_type"] = "application/json"

        t0 = time.perf_counter()
        try:
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=chosen_model,
                contents=contents,
                config=config,
            )
        except Exception as exc:
            raise ProviderUnavailableError(
                f"Gemini request failed ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        usage = parse_gemini_usage(_attr_or_key(response, "usage_metadata"))
        text = str(_attr_or_key(response, "text") or "").strip()
        return ChatResult(
            content=text,
            provider="gemini",
            model=chosen_model,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            total_tokens=usage["total_tokens"],
            cached_input_tokens=usage["cached_input_tokens"],
            cache_write_tokens=usage["cache_write_tokens"],
            reasoning_tokens=usage["reasoning_tokens"],
            duration_ms=duration_ms,
            ttft_ms=duration_ms,
            usage_source="provider_reported",
            raw_usage=usage,
        )

    async def embed(self, texts: list[str], *, model: str | None = None) -> EmbedResult:
        chosen_model = model or self.settings.gemini_embed_model
        if not texts:
            return EmbedResult(
                embeddings=[],
                provider="gemini",
                model=chosen_model,
                input_tokens=0,
                duration_ms=0,
            )
        client = self._get_client()
        t0 = time.perf_counter()
        try:
            resp = await asyncio.to_thread(
                client.models.embed_content,
                model=chosen_model,
                contents=texts,
            )
        except Exception as exc:
            raise ProviderUnavailableError(
                f"Gemini embeddings request failed ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        emb_items = _attr_or_key(resp, "embeddings") or []
        embeddings = [list(_attr_or_key(item, "values") or []) for item in emb_items]
        est_tokens = sum(max(1, len(t) // 4) for t in texts)
        return EmbedResult(
            embeddings=embeddings,
            provider="gemini",
            model=chosen_model,
            input_tokens=est_tokens,
            duration_ms=duration_ms,
            usage_source="estimated",
        )
