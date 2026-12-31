"""Local-only Ollama LLM & embedding client. No cloud fallbacks."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import Settings, get_settings


class OllamaUnavailableError(RuntimeError):
    """Raised when local Ollama cannot be reached or required models are missing."""


@dataclass
class OllamaChatResult:
    content: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    duration_ms: int


@dataclass
class OllamaEmbedResult:
    embeddings: list[list[float]]
    model: str
    input_tokens: int
    duration_ms: int


class OllamaClient:
    """Async client strictly targeting local Ollama at 127.0.0.1:11434."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        if self.settings.llm_provider != "ollama":
            raise OllamaUnavailableError(
                f"Unsupported LLM_PROVIDER={self.settings.llm_provider!r}. Only 'ollama' is permitted."
            )

    async def health_check(self) -> dict[str, Any]:
        """Verify Ollama reachability and presence of configured chat/embed models."""
        url = f"{self.settings.ollama_base_url}/api/tags"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            raise OllamaUnavailableError(
                f"Local Ollama is unavailable at {self.settings.ollama_base_url}. "
                f"Start Ollama locally and ensure '{self.settings.ollama_chat_model}' is pulled. ({exc})"
            ) from exc

        installed = [m.get("name", "") for m in data.get("models", [])]
        chat_ok = any(
            name == self.settings.ollama_chat_model
            or name.split(":")[0] == self.settings.ollama_chat_model.split(":")[0]
            and self.settings.ollama_chat_model in installed
            for name in installed
        )
        embed_ok = self.settings.ollama_embed_model in installed or any(
            name.startswith(self.settings.ollama_embed_model.split(":")[0]) for name in installed
        )
        return {
            "status": "ok" if (chat_ok and embed_ok) else "degraded",
            "base_url": self.settings.ollama_base_url,
            "chat_model": self.settings.ollama_chat_model,
            "chat_model_available": self.settings.ollama_chat_model in installed,
            "embed_model": self.settings.ollama_embed_model,
            "embed_model_available": embed_ok,
            "installed_models": installed,
        }

    async def embed(self, texts: list[str]) -> OllamaEmbedResult:
        """Generate vector embeddings locally via Ollama /api/embed."""
        if not texts:
            return OllamaEmbedResult(
                embeddings=[],
                model=self.settings.ollama_embed_model,
                input_tokens=0,
                duration_ms=0,
            )
        url = f"{self.settings.ollama_base_url}/api/embed"
        payload = {
            "model": self.settings.ollama_embed_model,
            "input": texts,
        }
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise OllamaUnavailableError(
                f"Ollama embedding request failed at {self.settings.ollama_base_url}: {exc}"
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        embeddings = data.get("embeddings") or []
        prompt_tokens = data.get("prompt_eval_count")
        if prompt_tokens is None:
            prompt_tokens = sum(max(1, len(t) // 4) for t in texts)
        return OllamaEmbedResult(
            embeddings=embeddings,
            model=data.get("model", self.settings.ollama_embed_model),
            input_tokens=int(prompt_tokens),
            duration_ms=duration_ms,
        )

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        json_format: bool = False,
        num_ctx: int = 8192,
    ) -> OllamaChatResult:
        """Run chat completion locally via Ollama /api/chat."""
        url = f"{self.settings.ollama_base_url}/api/chat"
        payload: dict[str, Any] = {
            "model": self.settings.ollama_chat_model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": temperature,
                "num_ctx": num_ctx,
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
            raise OllamaUnavailableError(
                f"Ollama chat request failed at {self.settings.ollama_base_url}: {exc}"
            ) from exc

        duration_ms = int((time.perf_counter() - t0) * 1000)
        msg = data.get("message") or {}
        content = (msg.get("content") or "").strip()
        in_tok = int(data.get("prompt_eval_count") or 0)
        out_tok = int(data.get("eval_count") or 0)
        return OllamaChatResult(
            content=content,
            model=data.get("model", self.settings.ollama_chat_model),
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            duration_ms=duration_ms,
        )

    @staticmethod
    def parse_json_content(text: str) -> dict[str, Any]:
        """Extract JSON object from model output, tolerating fenced blocks."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 3:
                cleaned = "\n".join(lines[1:-1]).strip()
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else {"data": parsed}
        except json.JSONDecodeError:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    parsed = json.loads(cleaned[start : end + 1])
                    return parsed if isinstance(parsed, dict) else {"data": parsed}
                except json.JSONDecodeError:
                    pass
        return {}
