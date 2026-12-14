"""Chameleon and long-term memory: the 'What Kavach remembers' block reaches the AI prompt only.

Offline, like the other Chameleon tests: HTTP is faked, the AI judge is a capturing FakeLLM, memory is a fake.
"""

from __future__ import annotations

from typing import Any

from agents.chameleon import ChameleonAgent
from agents.core import AgentContext, Emitter, FakeLLM, MemorySink
from agents.core.memory import Memory
from agents.core.settings import Settings
from tools.models import FetchResult, Soft404Result

ORIGIN = "https://klscollege.ac.in/"
CLEAN_HTML = "<html><title>Portal</title><body>Notices and tenders</body></html>"
SPAM_HTML = "<html><title>Portal</title><body>Notices. Slot gacor maxwin togel</body></html>"
VERDICT = {"is_compromised": True, "kind": "cloaking", "confidence": 0.9, "explanation": "spam for crawler",
           "key_evidence": ["gacor"]}


def page(profile: str, html: str) -> FetchResult:
    return FetchResult(url=ORIGIN, profile=profile, final_url=ORIGIN, status=200, html=html, title="Portal",
                       redirect_chain=[])


def stub_web(monkeypatch, googlebot_html: str = SPAM_HTML) -> None:
    pages = {
        "desktop": page("desktop", CLEAN_HTML),
        "googlebot": page("googlebot", googlebot_html),
        "mobile_google": page("mobile_google", CLEAN_HTML),
    }

    async def fake_fetch_all(url: str):
        return dict(pages)

    async def fake_soft404(domain: str, profile: str = "googlebot") -> Soft404Result:
        return Soft404Result(domain=domain, probe_url=f"https://{domain}/zq81", status=200,
                             echoes_path=False, is_soft404=False)

    monkeypatch.setattr("tools.http.fetch_all_profiles", fake_fetch_all)
    monkeypatch.setattr("tools.soft404.check", fake_soft404)


class CapturingLLM(FakeLLM):
    """FakeLLM that keeps the full user prompt (FakeLLM itself only keeps 200 characters)."""

    def __init__(self) -> None:
        super().__init__({"CloakingVerdict": VERDICT})
        self.users: list[str] = []

    async def judge(self, system, user, schema, *, tier="fast", purpose="", emit=None, attempts=2):  # type: ignore[override]
        self.users.append(user)
        return await super().judge(system, user, schema, tier=tier, purpose=purpose, emit=emit, attempts=attempts)


class FakeMemory:
    def __init__(self, history: list[Memory], similar: list[Memory], *, broken: bool = False) -> None:
        self.history = history
        self.similar = similar
        self.broken = broken
        self.about_subjects: list[str] = []
        self.recall_calls: list[dict[str, Any]] = []

    async def about(self, subject: str, *, limit: int = 10) -> list[Memory]:
        self.about_subjects.append(subject)
        if self.broken:
            raise RuntimeError("database is down")
        return self.history

    async def recall(self, query: str, *, k: int = 5, kind: str | None = None,
                     exclude_subject: str | None = None, min_score: float = 0.78) -> list[Memory]:
        self.recall_calls.append({"query": query, "kind": kind, "exclude_subject": exclude_subject, "k": k})
        if self.broken:
            raise RuntimeError("database is down")
        return self.similar


def _memory(kind: str, subject: str, content: str, last_seen: str = "2026-12-12T10:00:00+00:00") -> Memory:
    return Memory(id=1, kind=kind, subject=subject, agent="chameleon", content=content, data={},
                  created_at=last_seen, last_seen=last_seen, hits=1)


async def run_with(llm: CapturingLLM, memory: Any | None) -> tuple[list[Any], list[str]]:
    extra: dict[str, Any] = {} if memory is None else {"memory": memory}
    ctx = AgentContext(settings=Settings(_env_file=None), llm=llm, extra=extra)
    sink = MemorySink()
    findings = await ChameleonAgent(ctx).scan(ORIGIN, Emitter("scan-test", "chameleon", [sink]))
    return findings, [e.message for e in sink.events if e.type == "step"]


async def test_memory_block_reaches_the_ai_prompt_and_a_step_mentions_it(monkeypatch) -> None:
    stub_web(monkeypatch)
    memory = FakeMemory(
        history=[_memory("site_history", "klscollege.ac.in", "2026-12-12: verdict red (90) - spam found")],
        similar=[_memory("spam_page", "x.ac.in", "Googlebot sees slot and togel links")],
    )
    llm = CapturingLLM()

    findings, steps = await run_with(llm, memory)

    (prompt,) = llm.users
    assert "What Kavach remembers" in prompt
    assert "2026-12-12: verdict red (90)" in prompt
    assert "Googlebot sees slot and togel links" in prompt
    assert len(prompt[prompt.index("What Kavach remembers"):]) <= 700
    assert memory.about_subjects == ["klscollege.ac.in"]
    assert memory.recall_calls[0]["kind"] == "spam_page"
    assert memory.recall_calls[0]["exclude_subject"] == "klscollege.ac.in"
    assert memory.recall_calls[0]["query"].strip() != ""

    memory_steps = [s for s in steps if s.startswith("Memory:")]
    assert len(memory_steps) == 1
    assert "flagged before on 12 Dec" in memory_steps[0]
    assert "1 similar spam page(s) seen on other sites (x.ac.in)" in memory_steps[0]
    assert findings[0].kind == "cloaking"


async def test_memory_never_changes_the_rules_decision(monkeypatch) -> None:
    stub_web(monkeypatch)
    without, _ = await run_with(CapturingLLM(), None)
    with_memory, _ = await run_with(CapturingLLM(), FakeMemory([], [_memory("spam_page", "x.ac.in", "slot")]))

    assert [f.kind for f in with_memory] == [f.kind for f in without]
    assert with_memory[0].severity == without[0].severity


async def test_no_memory_in_context_changes_nothing(monkeypatch) -> None:
    stub_web(monkeypatch)
    llm = CapturingLLM()

    findings, steps = await run_with(llm, None)

    (prompt,) = llm.users
    assert "What Kavach remembers" not in prompt
    assert not any(s.startswith("Memory:") for s in steps)
    assert findings[0].kind == "cloaking"


async def test_empty_memory_adds_no_block_and_no_step(monkeypatch) -> None:
    stub_web(monkeypatch)
    llm = CapturingLLM()

    _, steps = await run_with(llm, FakeMemory([], []))

    assert "What Kavach remembers" not in llm.users[0]
    assert not any(s.startswith("Memory:") for s in steps)


async def test_a_failing_memory_is_silent(monkeypatch) -> None:
    stub_web(monkeypatch)
    llm = CapturingLLM()

    findings, steps = await run_with(llm, FakeMemory([], [], broken=True))

    assert "What Kavach remembers" not in llm.users[0]
    assert findings[0].kind == "cloaking"
    assert not any(s.startswith("Memory:") for s in steps)
