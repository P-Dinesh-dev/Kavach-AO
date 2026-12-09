import asyncio

import pytest
from pydantic import BaseModel

from agents.core import (
    BaseAgent,
    Emitter,
    FakeLLM,
    Finding,
    MemorySink,
    run_with_limits,
)
from agents.core.base import AgentContext
from agents.core.llm import _extract_json


def test_finding_bounds():
    Finding(agent="x", kind="clean", severity=0, summary="ok")
    with pytest.raises(ValueError):
        Finding(agent="x", kind="clean", severity=101, summary="bad")


async def test_emitter_fans_out_and_survives_bad_sink():
    sink = MemorySink()

    async def broken(ev):
        raise RuntimeError("boom")

    em = Emitter("s1", "chameleon", [sink, broken])
    await em.step("hello", n=1)
    await em.finding(Finding(agent="chameleon", kind="clean", severity=0, summary="fine"))
    assert [e.type for e in sink.events] == ["step", "finding"]
    assert sink.events[0].data["n"] == 1
    assert em.child("librarian").agent == "librarian"


class _Slow(BaseAgent):
    name = "slow"

    async def run(self, target, emit):
        await asyncio.sleep(5)
        return []


class _Steppy(BaseAgent):
    name = "steppy"
    max_steps = 2

    async def run(self, target, emit):
        for i in range(5):
            await self.step(emit, f"step {i}")
        return []


class _Boom(BaseAgent):
    name = "boom"

    async def run(self, target, emit):
        raise ValueError("bug")


@pytest.mark.parametrize("agent_cls", [_Slow, _Steppy, _Boom])
async def test_limits_turn_failures_into_retry_later(agent_cls):
    sink = MemorySink()
    ctx = AgentContext(llm=FakeLLM())
    out = await run_with_limits(agent_cls(ctx), "example.gov.in", Emitter("s", agent_cls.name, [sink]), 0.2)
    assert len(out) == 1 and out[0].kind == "retry_later"
    assert any(e.type == "status" and e.data["state"] == "failed" for e in sink.events)


class _Answer(BaseModel):
    spam: bool = False
    reason: str = ""


async def test_fake_llm_judge():
    llm = FakeLLM({"_Answer": {"spam": True, "reason": "slot gacor"}})
    a = await llm.judge("sys", "user", _Answer)
    assert a.spam and llm.calls[0][0] == "_Answer"


def test_extract_json():
    assert _extract_json('```json\n{"a":1}\n```') == '{"a":1}'
    assert _extract_json('Sure: {"a":1}') == '{"a":1}'
