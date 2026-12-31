"""Common provider abstraction interfaces for chat, structured output, tool calling, and embeddings."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


class ProviderUnavailableError(RuntimeError):
    """Raised when the configured inference or embedding provider is unavailable or misconfigured."""


@dataclass
class ChatResult:
    content: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    duration_ms: int
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0
    ttft_ms: int | None = None
    usage_source: str = "provider_reported"  # "provider_reported" | "estimated"
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    raw_usage: dict[str, Any] = field(default_factory=dict)

    @property
    def uncached_input_tokens(self) -> int:
        return max(0, self.input_tokens - self.cached_input_tokens - self.cache_write_tokens)


@dataclass
class EmbedResult:
    embeddings: list[list[float]]
    provider: str
    model: str
    input_tokens: int
    duration_ms: int
    usage_source: str = "provider_reported"


def parse_json_content(text: str) -> dict[str, Any]:
    """Extract a JSON object from model output, tolerating fenced markdown blocks."""
    cleaned = (text or "").strip()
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


class LLMProvider(ABC):
    """Abstract chat completion provider."""

    provider_name: str

    @abstractmethod
    async def health_check(self) -> dict[str, Any]:
        """Verify provider reachability and required configuration."""

    @abstractmethod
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
        """Execute a chat completion and return normalized usage + cache metrics."""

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
        """Yield ('delta', text) chunks followed by ('done', ChatResult).

        Default implementation falls back to non-streaming chat for providers/tests
        that do not override streaming.
        """
        result = await self.chat(
            messages,
            model=model,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            num_ctx=num_ctx,
            cache_key=cache_key,
        )
        if result.content:
            yield ("delta", result.content)
        yield ("done", result)

    @staticmethod
    def parse_json_content(text: str) -> dict[str, Any]:
        return parse_json_content(text)


class EmbeddingProvider(ABC):
    """Abstract embedding provider."""

    provider_name: str

    @abstractmethod
    async def health_check(self) -> dict[str, Any]:
        """Verify embedding provider readiness."""

    @abstractmethod
    async def embed(self, texts: list[str], *, model: str | None = None) -> EmbedResult:
        """Generate dense vector embeddings for a batch of strings."""
