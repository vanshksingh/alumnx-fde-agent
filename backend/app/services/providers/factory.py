"""Provider factory enforcing explicit selection with zero silent cross-provider fallback."""

from __future__ import annotations

from ...config import Settings, get_settings
from .base import EmbeddingProvider, LLMProvider, ProviderUnavailableError
from .gemini_provider import GeminiProvider
from .ollama_provider import OllamaProvider
from .openai_provider import OpenAIProvider


def create_chat_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.ai_provider == "ollama":
        return OllamaProvider(cfg)
    if cfg.ai_provider == "openai":
        return OpenAIProvider(cfg)
    if cfg.ai_provider == "gemini":
        return GeminiProvider(cfg)
    raise ProviderUnavailableError(
        f"Unsupported AI_PROVIDER={cfg.ai_provider!r}. Choose one of: 'ollama', 'openai', 'gemini'."
    )


def create_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.embedding_provider == "ollama":
        return OllamaProvider(cfg)
    if cfg.embedding_provider == "openai":
        return OpenAIProvider(cfg)
    if cfg.embedding_provider == "gemini":
        return GeminiProvider(cfg)
    raise ProviderUnavailableError(
        f"Unsupported EMBEDDING_PROVIDER={cfg.embedding_provider!r}. Choose one of: 'ollama', 'openai', 'gemini'."
    )
