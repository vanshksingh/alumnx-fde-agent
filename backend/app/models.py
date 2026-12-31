"""Pydantic request and response models for the API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

FeedbackValue = Literal["happy", "neutral", "not_happy"]


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    display_name: str = Field(default="", max_length=80)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=6000)


class FeedbackRequest(BaseModel):
    feedback: FeedbackValue


class Citation(BaseModel):
    page_number: int
    section_title: str
    score: float
    excerpt: str


class StageTokenBreakdown(BaseModel):
    stage: str
    provider: str = "ollama"
    model: str
    input_tokens: int
    uncached_input_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int
    reasoning_tokens: int = 0
    total_tokens: int
    estimated_cost_usd: float
    actual_cost_usd: float = 0.0
    duration_ms: int = 0
    ttft_ms: int | None = None


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    role: Literal["user", "assistant"]
    content: str
    message_type: str
    citations: list[Citation] = []
    metadata: dict[str, Any] = {}
    question_category: str | None = None
    human_feedback: FeedbackValue | None = None
    ai_sentiment: FeedbackValue | None = None
    ai_sentiment_reason: str = ""
    input_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    actual_cost_usd: float = 0.0
    stages: list[StageTokenBreakdown] = []
    created_at: str
