"""OpenAI provider adapter using the official Responses API (GPT-6 Luna ready).

Features:
- Uses `reasoning={"effort": "none"}` by default (configurable via OPENAI_REASONING_EFFORT)
- Preserves exact static prompt prefixes for automatic prompt caching (>=1024 tokens)
- Parses `cached_tokens`, `cache_write_tokens` / `cache_creation_tokens`, and `reasoning_tokens`
  directly from API usage metadata (never assumes cache hit without response confirmation)
- Supports OpenAI embeddings (`text-embedding-3-small`) independently
- Never exposes OPENAI_API_KEY in logs or errors.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from typing import Any

from ...config import Settings, get_settings
from .base import ChatResult, EmbeddingProvider, EmbedResult, LLMProvider, ProviderUnavailableError


def _attr_or_key(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def parse_openai_usage(usage: Any) -> dict[str, Any]:
    """Normalize usage from either Responses API or Chat Completions payloads."""
    in_tok = int(
        _attr_or_key(usage, "input_tokens")
        or _attr_or_key(usage, "prompt_tokens")
        or 0
    )
    out_tok = int(
        _attr_or_key(usage, "output_tokens")
        or _attr_or_key(usage, "completion_tokens")
        or 0
    )
    total_tok = int(_attr_or_key(usage, "total_tokens") or (in_tok + out_tok))

    in_details = (
        _attr_or_key(usage, "input_tokens_details")
        or _attr_or_key(usage, "prompt_tokens_details")
    )
    cached_in = int(_attr_or_key(in_details, "cached_tokens") or 0)
    cache_write = int(
        _attr_or_key(in_details, "cache_write_tokens")
        or _attr_or_key(in_details, "cache_creation_tokens")
        or _attr_or_key(usage, "cache_creation_input_tokens")
        or 0
    )

    out_details = (
        _attr_or_key(usage, "output_tokens_details")
        or _attr_or_key(usage, "completion_tokens_details")
    )
    reasoning_tok = int(_attr_or_key(out_details, "reasoning_tokens") or 0)

    return {
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": total_tok,
        "cached_input_tokens": cached_in,
        "cache_write_tokens": cache_write,
        "reasoning_tokens": reasoning_tok,
    }


def _split_instructions_and_input(
    messages: list[dict[str, str]],
) -> tuple[str | None, list[dict[str, Any]]]:
    """Place stable system/developer instructions into `instructions` for Responses API."""
    instructions_parts: list[str] = []
    input_items: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role in ("system", "developer"):
            if content:
                instructions_parts.append(content)
        else:
            input_items.append({"role": role, "content": content})
    instructions = "\n\n".join(instructions_parts).strip() or None
    return instructions, input_items


def _extract_output_text(response: Any) -> str:
    txt = _attr_or_key(response, "output_text")
    if isinstance(txt, str) and txt.strip():
        return txt.strip()
    parts: list[str] = []
    for item in _attr_or_key(response, "output") or []:
        if _attr_or_key(item, "type") == "message":
            for c in _attr_or_key(item, "content") or []:
                c_txt = _attr_or_key(c, "text")
                if c_txt:
                    parts.append(str(c_txt))
    return "".join(parts).strip()


def _extract_tool_calls(response: Any) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for item in _attr_or_key(response, "output") or []:
        if _attr_or_key(item, "type") == "function_call":
            calls.append(
                {
                    "id": _attr_or_key(item, "call_id") or _attr_or_key(item, "id") or "",
                    "name": _attr_or_key(item, "name") or "",
                    "arguments": _attr_or_key(item, "arguments") or "{}",
                }
            )
    return calls


class OpenAIProvider(LLMProvider, EmbeddingProvider):
    """OpenAI Responses API + Embeddings adapter (mock-testable via client injection)."""

    provider_name = "openai"

    def __init__(self, settings: Settings | None = None, client: Any = None) -> None:
        self.settings = settings or get_settings()
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.settings.openai_api_key:
            raise ProviderUnavailableError(
                "OPENAI_API_KEY is not configured. Set OPENAI_API_KEY in your environment."
            )
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise ProviderUnavailableError("openai SDK is not installed.") from exc

        kwargs: dict[str, Any] = {"api_key": self.settings.openai_api_key}
        if self.settings.openai_base_url:
            kwargs["base_url"] = self.settings.openai_base_url
        self._client = AsyncOpenAI(**kwargs)
        return self._client

    async def health_check(self) -> dict[str, Any]:
        configured = bool(self.settings.openai_api_key or self._client is not None)
        if not configured:
            raise ProviderUnavailableError(
                "OPENAI_API_KEY is not configured for AI_PROVIDER=openai."
            )
        return {
            "status": "ok",
            "provider": "openai",
            "chat_model": self.settings.openai_model,
            "fast_model": self.settings.openai_fast_model,
            "embed_model": self.settings.openai_embed_model,
            "reasoning_effort": self.settings.openai_reasoning_effort,
            "caching_supported": True,
            "cache_mode": "implicit",
            "cache_ttl": self.settings.openai_prompt_cache_ttl,
            "chat_model_available": True,
            "embed_model_available": True,
        }

    def _build_responses_kwargs(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        temperature: float,
        json_format: bool,
        max_output_tokens: int,
        tools: list[dict[str, Any]] | None,
        cache_key: str | None,
    ) -> dict[str, Any]:
        instructions, input_items = _split_instructions_and_input(messages)
        kwargs: dict[str, Any] = {
            "model": model,
            "input": input_items,
            "max_output_tokens": max_output_tokens,
        }
        if instructions:
            kwargs["instructions"] = instructions

        effort = self.settings.openai_reasoning_effort
        if effort in {"none", "low", "medium", "high", "xhigh", "max"}:
            kwargs["reasoning"] = {"effort": effort}

        # Temperature is supported when reasoning effort is 'none' (and on non-reasoning models)
        if effort in ("", "none"):
            kwargs["temperature"] = temperature

        if json_format:
            # OpenAI Responses API requires the word "json" inside input items (not only instructions).
            has_json_word = any(
                "json" in str(item.get("content", "")).lower() for item in input_items
            )
            if not has_json_word:
                if input_items:
                    input_items[-1] = {
                        **input_items[-1],
                        "content": f"{input_items[-1].get('content', '')}\n\nRespond with valid JSON.",
                    }
                else:
                    input_items.append({"role": "user", "content": "Respond with valid JSON."})
            kwargs["text"] = {"format": {"type": "json_object"}}

        if tools:
            kwargs["tools"] = tools

        if cache_key:
            kwargs["prompt_cache_key"] = cache_key

        if self.settings.openai_prompt_cache_ttl in {"30m", "12h", "24h"}:
            kwargs["prompt_cache_options"] = {"ttl": self.settings.openai_prompt_cache_ttl}

        return kwargs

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
        _ = num_ctx
        client = self._get_client()
        chosen_model = model or self.settings.openai_model
        kwargs = self._build_responses_kwargs(
            messages,
            model=chosen_model,
            temperature=temperature,
            json_format=json_format,
            max_output_tokens=max_output_tokens,
            tools=tools,
            cache_key=cache_key,
        )
        t0 = time.perf_counter()
        try:
            response = await client.responses.create(**kwargs)
        except Exception as exc:
            raise ProviderUnavailableError(
                f"OpenAI request failed ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        usage = parse_openai_usage(_attr_or_key(response, "usage"))
        content = _extract_output_text(response)
        tool_calls = _extract_tool_calls(response)
        return ChatResult(
            content=content,
            provider="openai",
            model=str(_attr_or_key(response, "model") or chosen_model),
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            total_tokens=usage["total_tokens"],
            cached_input_tokens=usage["cached_input_tokens"],
            cache_write_tokens=usage["cache_write_tokens"],
            reasoning_tokens=usage["reasoning_tokens"],
            duration_ms=duration_ms,
            ttft_ms=duration_ms,
            usage_source="provider_reported",
            tool_calls=tool_calls,
            raw_usage=usage,
        )

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 900,
        num_ctx: int = 8192,
        cache_key: str | None = None,
    ) -> AsyncIterator[tuple[str, str | ChatResult]]:
        _ = num_ctx
        client = self._get_client()
        chosen_model = model or self.settings.openai_model
        kwargs = self._build_responses_kwargs(
            messages,
            model=chosen_model,
            temperature=temperature,
            json_format=False,
            max_output_tokens=max_output_tokens,
            tools=None,
            cache_key=cache_key,
        )
        kwargs["stream"] = True
        t0 = time.perf_counter()
        ttft_ms: int | None = None
        chunks: list[str] = []
        final_usage: dict[str, Any] = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "cached_input_tokens": 0,
            "cache_write_tokens": 0,
            "reasoning_tokens": 0,
        }
        final_model = chosen_model
        try:
            stream = await client.responses.create(**kwargs)
            async for event in stream:
                ev_type = _attr_or_key(event, "type", "")
                if ev_type == "response.output_text.delta":
                    delta = _attr_or_key(event, "delta", "")
                    if delta:
                        if ttft_ms is None:
                            ttft_ms = int((time.perf_counter() - t0) * 1000)
                        chunks.append(str(delta))
                        yield ("delta", str(delta))
                elif ev_type in ("response.completed", "response.done"):
                    resp_obj = _attr_or_key(event, "response")
                    if resp_obj is not None:
                        final_model = str(_attr_or_key(resp_obj, "model") or final_model)
                        final_usage = parse_openai_usage(_attr_or_key(resp_obj, "usage"))
        except Exception as exc:
            raise ProviderUnavailableError(
                f"OpenAI streaming request failed ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        yield (
            "done",
            ChatResult(
                content="".join(chunks).strip(),
                provider="openai",
                model=final_model,
                input_tokens=final_usage["input_tokens"],
                output_tokens=final_usage["output_tokens"],
                total_tokens=final_usage["total_tokens"],
                cached_input_tokens=final_usage["cached_input_tokens"],
                cache_write_tokens=final_usage["cache_write_tokens"],
                reasoning_tokens=final_usage["reasoning_tokens"],
                duration_ms=duration_ms,
                ttft_ms=ttft_ms or duration_ms,
                usage_source="provider_reported",
                raw_usage=final_usage,
            ),
        )

    async def embed(self, texts: list[str], *, model: str | None = None) -> EmbedResult:
        chosen_model = model or self.settings.openai_embed_model
        if not texts:
            return EmbedResult(
                embeddings=[],
                provider="openai",
                model=chosen_model,
                input_tokens=0,
                duration_ms=0,
            )
        client = self._get_client()
        t0 = time.perf_counter()
        try:
            resp = await client.embeddings.create(model=chosen_model, input=texts)
        except Exception as exc:
            raise ProviderUnavailableError(
                f"OpenAI embeddings request failed ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        data_items = sorted(
            _attr_or_key(resp, "data") or [],
            key=lambda x: _attr_or_key(x, "index", 0),
        )
        embeddings = [list(_attr_or_key(item, "embedding") or []) for item in data_items]
        usage = _attr_or_key(resp, "usage")
        in_tok = int(
            _attr_or_key(usage, "prompt_tokens")
            or _attr_or_key(usage, "total_tokens")
            or 0
        )
        return EmbedResult(
            embeddings=embeddings,
            provider="openai",
            model=str(_attr_or_key(resp, "model") or chosen_model),
            input_tokens=in_tok,
            duration_ms=duration_ms,
            usage_source="provider_reported" if in_tok > 0 else "estimated",
        )
