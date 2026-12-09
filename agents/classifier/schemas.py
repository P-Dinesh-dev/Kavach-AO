"""LLM output schema for distillation labels."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class LabelVerdict(BaseModel):
    label: Literal["spam", "clean"]
