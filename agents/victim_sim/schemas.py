"""LLM output for the victim simulator: one next action per turn."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class NextAction(BaseModel):
    action: Literal["wait", "scroll", "tap_link", "stop"]
    link_index: int | None = None  # required for tap_link; must be a number from the numbered menu
    reason: str = Field(default="", max_length=300)
