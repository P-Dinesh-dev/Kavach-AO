"""Distillation step 1: label pages with the LLM teacher so a small local model can learn them."""

from __future__ import annotations

from typing import Any

from agents.classifier.prompts import MAX_TEXT_CHARS, SYSTEM
from agents.classifier.schemas import LabelVerdict
from agents.core import LLMError


def page_text(page: dict[str, Any]) -> str:
    """Public text of a page: `text`, or title + text_excerpt."""
    if page.get("text"):
        return str(page["text"])
    return f"{page.get('title') or ''}\n{page.get('text_excerpt') or ''}".strip()


async def llm_label(pages: list[dict[str, Any]], llm: Any) -> list[dict[str, str]]:
    """Return [{text, label}] for every page the teacher could label. Pages with LLM errors are skipped."""
    labelled: list[dict[str, str]] = []
    for page in pages:
        text = page_text(page)[:MAX_TEXT_CHARS]
        if not text.strip():
            continue
        try:
            verdict = await llm.judge(SYSTEM, text, LabelVerdict, tier="fast", purpose="classifier_label")
        except LLMError:
            continue
        labelled.append({"text": text, "label": verdict.label})
    return labelled
