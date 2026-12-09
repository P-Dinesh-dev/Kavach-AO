"""LLM output schema for the Chameleon judge."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CloakingVerdict(BaseModel):
    is_compromised: bool = False
    kind: Literal["cloaking", "injected_spam", "redirect_hijack", "clean", "unsure"] = "unsure"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    explanation: str = ""
    key_evidence: list[str] = Field(default_factory=list)
