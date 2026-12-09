"""Structured LLM output for Hunter's AI judge."""

from __future__ import annotations

from pydantic import BaseModel, Field


class JudgedItem(BaseModel):
    url: str
    is_spam: bool
    confidence: float = Field(ge=0.0, le=1.0)
    pivot_phrase: str | None = None


class HuntJudgement(BaseModel):
    items: list[JudgedItem] = Field(default_factory=list)
