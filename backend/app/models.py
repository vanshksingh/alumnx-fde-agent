"""Pydantic request and response models for the API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

FeedbackValue = Literal["happy", "neutral", "not_happy"]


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
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    duration_ms: int = 0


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
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    stages: list[StageTokenBreakdown] = []
    created_at: str
