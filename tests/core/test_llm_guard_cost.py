"""Gateway tests for the PII guard and per-scan cost ledger (agents/core/llm.py). Offline: litellm is monkeypatched.

Fake values only. Captured messages must never contain the raw values; the answer must come back restored.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import litellm
import pytest
from pydantic import BaseModel

from agents.core.context import scan_scope
from agents.core.events import Emitter, MemorySink
from agents.core.llm import LLM
from agents.core.settings import Settings
from tools import usage as usage_mod

EMAIL = "rahul@gmail.com"
PHONE = "9876543210"
PAN = "ABCDE1234F"
RAW_VALUES = (EMAIL, PHONE, PAN)


@pytest.fixture(autouse=True)
def _never_read_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)


@pytest.fixture
def ledger_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cfg = Settings(_env_file=None, data_dir=tmp_path / "data")
    monkeypatch.setattr(usage_mod, "get_settings", lambda: cfg)
    return cfg.data_dir


def _settings(data_dir: Path, **kw) -> Settings:
    return Settings(_env_file=None, data_dir=data_dir, **kw)


def _chat(text: str, prompt: int = 10, completion: int = 5) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion),
        _hidden_params={},
    )


def _capture(monkeypatch: pytest.MonkeyPatch, reply: str) -> list[list[dict]]:
    """Patch litellm.acompletion: record the messages it receives and answer with `reply`."""
    sent: list[list[dict]] = []

    async def fake(**kwargs):
        sent.append(kwargs["messages"])
        return _chat(reply)

    monkeypatch.setattr(litellm, "acompletion", fake)
    return sent


def _all_sent_text(sent: list[list[dict]]) -> str:
    return json.dumps(sent, ensure_ascii=False)


def _ledger_text(data_dir: Path) -> str:
    return "".join(p.read_text(encoding="utf-8") for p in (data_dir / "usage").glob("*.jsonl"))


async def test_complete_sends_no_raw_pii_and_restores_the_answer(ledger_dir, monkeypatch) -> None:
    sent = _capture(monkeypatch, "Reply to [EMAIL_1] or [PHONE_1]; PAN [PAN_1] is on file.")
    llm = LLM(_settings(ledger_dir))
    prompt = f"Contact {EMAIL} or +91 98765 43210, PAN {PAN}. Evidence https://www.example.ac.in/page?id={PHONE}"
    text = await llm.complete([{"role": "user", "content": prompt}])

    seen = _all_sent_text(sent)
    for raw in (EMAIL, "98765 43210", PAN):
        assert raw not in seen
    assert "[EMAIL_1]" in seen and "[PHONE_1]" in seen and "[PAN_1]" in seen
    assert "https://www.example.ac.in/page?id=9876543210" in seen  # the URL is evidence and stays as it is
    # The placeholder restores to the first form the user wrote: "+91 98765 43210".
    assert text == f"Reply to {EMAIL} or +91 98765 43210; PAN {PAN} is on file."


async def test_pii_guard_off_sends_the_raw_text(ledger_dir, monkeypatch) -> None:
    sent = _capture(monkeypatch, "plain answer")
    llm = LLM(_settings(ledger_dir, pii_guard=False))
    assert await llm.complete([{"role": "user", "content": f"mail {EMAIL}"}]) == "plain answer"
    assert sent[0][0]["content"] == f"mail {EMAIL}"


async def test_pii_restore_off_keeps_the_placeholders_in_the_answer(ledger_dir, monkeypatch) -> None:
    _capture(monkeypatch, "Reply to [EMAIL_1]")
    llm = LLM(_settings(ledger_dir, pii_restore=False))
    assert await llm.complete([{"role": "user", "content": f"mail {EMAIL}"}]) == "Reply to [EMAIL_1]"


async def test_judge_gets_masked_input_and_a_restored_answer(ledger_dir, monkeypatch) -> None:
    class Note(BaseModel):
        ok: bool
        note: str = ""

    sent = _capture(monkeypatch, json.dumps({"ok": True, "note": "write to [EMAIL_1]"}))
    llm = LLM(_settings(ledger_dir))
    answer = await llm.judge("Judge the page.", f"Page mentions {EMAIL}", Note)
    assert answer.note == f"write to {EMAIL}"
    assert EMAIL not in _all_sent_text(sent)


async def test_pii_redacted_event_has_counts_and_no_values(ledger_dir, monkeypatch) -> None:
    _capture(monkeypatch, "ok")
    sink = MemorySink()
    llm = LLM(_settings(ledger_dir))
    await llm.complete([{"role": "user", "content": f"{EMAIL} and {EMAIL} and {PHONE}"}],
                       emit=Emitter("scan-ev", "chameleon", [sink]))
    events = [e for e in sink.events if e.type == "pii_redacted"]
    assert len(events) == 1
    event = events[0]
    assert event.data["counts"] == {"EMAIL": 1, "PHONE": 1}
    assert "2 personal details" in event.message
    blob = json.dumps(event.model_dump(mode="json"))
    for raw in (EMAIL, PHONE):
        assert raw not in blob


async def test_ledger_line_has_cost_and_scan_id_and_no_pii(ledger_dir, monkeypatch) -> None:
    _capture(monkeypatch, "done")
    llm = LLM(_settings(ledger_dir, model_fast="gemini/gemini-3.5-flash"))
    with scan_scope("scan-42"):
        await llm.complete([{"role": "user", "content": f"mail {EMAIL} phone {PHONE}"}])

    rows = [json.loads(x) for x in _ledger_text(ledger_dir).splitlines() if x.strip()]
    row = next(r for r in rows if r["provider"] == "gemini")
    assert row["scan_id"] == "scan-42"
    assert row["pii_redactions"] == 2
    # 10 in and 5 out at gemini-3.5-flash list price ($1.50 and $9.00 per million tokens).
    assert row["cost_usd"] == pytest.approx(10 * 1.5e-6 + 5 * 9e-6)
    text = _ledger_text(ledger_dir)
    for raw in RAW_VALUES:
        assert raw not in text


async def test_ledger_line_without_a_scan_has_no_scan_id(ledger_dir, monkeypatch) -> None:
    _capture(monkeypatch, "done")
    llm = LLM(_settings(ledger_dir, model_fast="gemini/gemini-3.5-flash"))
    await llm.complete([{"role": "user", "content": "hello"}])
    row = json.loads(_ledger_text(ledger_dir).splitlines()[0])
    assert "scan_id" not in row and "pii_redactions" not in row and row["cost_usd"] > 0


async def test_stream_masks_input_and_restores_a_split_placeholder(ledger_dir, monkeypatch) -> None:
    sent: list[list[dict]] = []

    async def chunks():
        for piece in ["Write to [EM", "AIL_1] about ", "[PHONE_", "1]."]:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=piece))])

    async def fake(**kwargs):
        sent.append(kwargs["messages"])
        return chunks()

    monkeypatch.setattr(litellm, "acompletion", fake)
    llm = LLM(_settings(ledger_dir))
    out = "".join([c async for c in llm.stream("Report.", f"Mail {EMAIL}, call {PHONE}")])
    assert out == f"Write to {EMAIL} about {PHONE}."
    assert EMAIL not in _all_sent_text(sent) and PHONE not in _all_sent_text(sent)


async def test_embed_masks_inputs_and_never_restores_vectors(ledger_dir, monkeypatch) -> None:
    seen: list[list[str]] = []

    async def fake(**kwargs):
        seen.append(kwargs["input"])
        return SimpleNamespace(data=[{"embedding": [0.1, 0.2]}], usage=SimpleNamespace(prompt_tokens=4))

    monkeypatch.setattr(litellm, "aembedding", fake)
    llm = LLM(_settings(ledger_dir))
    vectors = await llm.embed([f"spam page by {EMAIL}"])
    assert vectors == [[0.1, 0.2]]
    assert seen == [["spam page by [EMAIL_1]"]]
    row = json.loads(_ledger_text(ledger_dir).splitlines()[0])
    assert row["kind"] == "embedding" and row["pii_redactions"] == 1
    assert EMAIL not in _ledger_text(ledger_dir)
