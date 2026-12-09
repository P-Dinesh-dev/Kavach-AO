"""LLM output schema for the Twin Hunter judge."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TwinVerdict(BaseModel):
    is_impersonation: bool
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(max_length=300)
