"""Structured LLM output for Locksmith's entry-point ranking."""

from __future__ import annotations

from pydantic import BaseModel, Field


class EntryVector(BaseModel):
    vector: str
    likelihood: float = Field(ge=0.0, le=1.0)
    why: str
    fix: str


class EntryPoints(BaseModel):
    ranked: list[EntryVector] = Field(default_factory=list)
