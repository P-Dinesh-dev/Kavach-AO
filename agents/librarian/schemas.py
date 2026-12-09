"""LLM output schema for the Librarian's batch spam judge."""

from __future__ import annotations

from pydantic import BaseModel, Field


class IndexedItem(BaseModel):
    url: str
    is_spam: bool = False
    reason: str = ""


class IndexedBatch(BaseModel):
    items: list[IndexedItem] = Field(default_factory=list)
