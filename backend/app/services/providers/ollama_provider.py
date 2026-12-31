"""Local-only Ollama provider for chat and embeddings. No cloud fallbacks."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ...config import Settings, get_settings
from .base import ChatResult, EmbeddingProvider, EmbedResult, LLMProvider, ProviderUnavailableError


class OllamaProvider(LLMProvider, EmbeddingProvider):
    """Async client strictly targeting local Ollama (default http://127.0.0.1:11434)."""

    provider_name = "ollama"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def health_check(self) -> dict[str, Any]:
        url = f"{self.settings.ollama_base_url}/api/tags"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise ProviderUnavailableError(
                f"Local Ollama is unavailable at {self.settings.ollama_base_url}. "
                f"Start Ollama locally and ensure '{self.settings.ollama_chat_model}' is pulled. ({type(exc).__name__})"
            ) from exc

        installed = [m.get("name", "") for m in data.get("models", [])]
        chat_ok = self.settings.ollama_chat_model in installed or any(
            name == f"{self.settings.ollama_chat_model}:latest" for name in installed
        )
        embed_base = self.settings.ollama_embed_model.split(":")[0]
        embed_ok = self.settings.ollama_embed_model in installed or any(
            name.startswith(embed_base) for name in installed
        )
        return {
            "status": "ok" if (chat_ok and embed_ok) else "degraded",
            "provider": "ollama",
            "base_url": self.settings.ollama_base_url,
            "chat_model": self.settings.ollama_chat_model,
            "chat_model_available": chat_ok,
            "embed_model": self.settings.ollama_embed_model,
            "embed_model_available": embed_ok,
            "installed_models": installed,
            "caching_supported": False,
        }

    async def embed(self, texts: list[str], *, model: str | None = None) -> EmbedResult:
        chosen_model = model or self.settings.ollama_embed_model
        if not texts:
            return EmbedResult(
                embeddings=[],
                provider="ollama",
                model=chosen_model,
                input_tokens=0,
                duration_ms=0,
            )
        url = f"{self.settings.ollama_base_url}/api/embed"
        payload = {"model": chosen_model, "input": texts}
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Ollama embedding request failed at {self.settings.ollama_base_url} ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        embeddings = data.get("embeddings") or []
        prompt_tokens = data.get("prompt_eval_count")
        usage_source = "provider_reported"
        if prompt_tokens is None:
            prompt_tokens = sum(max(1, len(t) // 4) for t in texts)
            usage_source = "estimated"
        return EmbedResult(
            embeddings=embeddings,
            provider="ollama",
            model=data.get("model", chosen_model),
            input_tokens=int(prompt_tokens),
            duration_ms=duration_ms,
            usage_source=usage_source,
        )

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
        _ = (tools, cache_key)
        chosen_model = model or self.settings.ollama_chat_model
        url = f"{self.settings.ollama_base_url}/api/chat"
        payload: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": temperature,
                "num_ctx": num_ctx,
                "num_predict": max_output_tokens,
            },
        }
        if json_format:
            payload["format"] = "json"

        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Ollama chat request failed at {self.settings.ollama_base_url} ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        msg = data.get("message") or {}
        content = (msg.get("content") or "").strip()
        in_tok = int(data.get("prompt_eval_count") or 0)
        out_tok = int(data.get("eval_count") or 0)
        return ChatResult(
            content=content,
            provider="ollama",
            model=data.get("model", chosen_model),
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            duration_ms=duration_ms,
            ttft_ms=duration_ms,
            cached_input_tokens=0,
            cache_write_tokens=0,
            reasoning_tokens=0,
            usage_source="provider_reported",
            raw_usage={
                "prompt_eval_count": in_tok,
                "eval_count": out_tok,
            },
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
        _ = cache_key
        import json as _json

        chosen_model = model or self.settings.ollama_chat_model
        url = f"{self.settings.ollama_base_url}/api/chat"
        payload: dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "stream": True,
            "think": False,
            "options": {
                "temperature": temperature,
                "num_ctx": num_ctx,
                "num_predict": max_output_tokens,
            },
        }
        t0 = time.perf_counter()
        ttft_ms: int | None = None
        chunks: list[str] = []
        in_tok = 0
        out_tok = 0
        used_model = chosen_model
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream("POST", url, json=payload) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        data = _json.loads(line)
                        used_model = data.get("model", used_model)
                        delta = (data.get("message") or {}).get("content") or ""
                        if delta:
                            if ttft_ms is None:
                                ttft_ms = int((time.perf_counter() - t0) * 1000)
                            chunks.append(delta)
                            yield ("delta", delta)
                        if data.get("done"):
                            in_tok = int(data.get("prompt_eval_count") or 0)
                            out_tok = int(data.get("eval_count") or 0)
        except httpx.HTTPError as exc:
            raise ProviderUnavailableError(
                f"Ollama streaming request failed at {self.settings.ollama_base_url} ({type(exc).__name__})."
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        yield (
            "done",
            ChatResult(
                content="".join(chunks).strip(),
                provider="ollama",
                model=used_model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=in_tok + out_tok,
                duration_ms=duration_ms,
                ttft_ms=ttft_ms or duration_ms,
                usage_source="provider_reported",
            ),
        )
