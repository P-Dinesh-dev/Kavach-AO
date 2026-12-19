"""A slow model must never stall a scan: judge() gives up and every caller falls back to its rules."""

import asyncio

import pytest
from pydantic import BaseModel

from agents.core.llm import LLM, LLMError
from agents.core.settings import Settings


class Verdict(BaseModel):
    ok: bool


async def test_judge_raises_llm_error_when_the_model_is_too_slow(monkeypatch):
    llm = LLM(Settings(llm_judge_timeout_s=0.05))

    async def slow_complete(*args, **kwargs):
        await asyncio.sleep(5)
        return '{"ok": true}'

    monkeypatch.setattr(llm, "complete", slow_complete)
    with pytest.raises(LLMError, match="no answer within"):
        await llm.judge("system", "user", Verdict)


async def test_judge_still_answers_when_the_model_is_quick(monkeypatch):
    llm = LLM(Settings(llm_judge_timeout_s=5))

    async def quick_complete(*args, **kwargs):
        return '{"ok": true}'

    monkeypatch.setattr(llm, "complete", quick_complete)
    assert (await llm.judge("system", "user", Verdict)).ok is True
