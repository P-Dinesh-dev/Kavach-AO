"""Translator agent: streaming, LLM fallback, Sarvam and LLM Telugu paths, HTML and PDF handling.
Offline: FakeLLM for models, respx for Sarvam."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import httpx
import pytest
import respx

from agents.core import Emitter, FakeLLM, Finding, LLMError, MemorySink, Settings
from agents.core.base import AgentContext
from agents.translator.agent import TranslatorAgent
from agents.translator.fallback import HEADINGS
from agents.translator.prompts import TELUGU_SYSTEM
from agents.translator.telugu import split_text

SARVAM = "https://api.sarvam.ai/translate"
SCAN = "scan1"


class BrokenLLM(FakeLLM):
    """Every model call fails, the way a provider outage looks."""

    async def stream(self, system, user, *, tier="strong", purpose=""):  # type: ignore[override]
        raise LLMError("model down")
        yield ""  # pragma: no cover - makes this an async generator

    async def complete(self, messages, **kw):  # type: ignore[override]
        raise LLMError("model down")


class TwoFaceLLM(FakeLLM):
    """English streamed from `english`; Telugu returned by complete()."""

    def __init__(self, telugu: str = "తెలుగు అనువాదం", english: str = "Short English report."):
        super().__init__(text=english)
        self.telugu = telugu
        self.complete_messages: list[list[dict]] = []

    async def complete(self, messages, **kw):  # type: ignore[override]
        self.complete_messages.append(messages)
        return self.telugu


@pytest.fixture(autouse=True)
def no_weasyprint(monkeypatch):
    # Deterministic: no PDF unless a test fakes WeasyPrint itself.
    monkeypatch.setitem(sys.modules, "weasyprint", None)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # Explicit empty key so a real key in the developer's .env cannot change the test path.
    return Settings(data_dir=tmp_path, sarvam_api_key="")


@pytest.fixture
def shot(settings: Settings) -> Path:
    path = settings.evidence_dir / SCAN / "chameleon-1.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\nfake-image")
    return path


def make_findings(shot: Path) -> list[Finding]:
    return [
        Finding(
            agent="chameleon",
            kind="cloaking",
            severity=80,
            summary="Search engines see gambling text while visitors see a college page.",
            url="https://college.example.ac.in/",
            evidence=[str(shot), "https://college.example.ac.in/ -> https://casino.example/ (js)"],
        ),
        Finding(
            agent="librarian",
            kind="indexed_spam",
            severity=60,
            summary="Search results show slot pages on this domain.",
            url="https://college.example.ac.in/slot",
            data={"live": True},
        ),
        Finding(agent="locksmith", kind="outdated_software", severity=40, summary="Old CMS version."),
    ]


def payload(findings: list[Finding], scan_id: str = SCAN) -> str:
    return json.dumps(
        {
            "target": "https://college.example.ac.in/",
            "scan_id": scan_id,
            "findings": [f.model_dump(mode="json") for f in findings],
        }
    )


async def run_agent(settings: Settings, llm: FakeLLM, raw: str, scan_id: str = SCAN):
    sink = MemorySink()
    agent = TranslatorAgent(AgentContext(settings=settings, llm=llm))
    findings = await agent.scan(raw, Emitter(scan_id, "translator", [sink]))
    return findings, sink.events


def steps(events) -> list[str]:
    return [e.message for e in events if e.type == "step"]


async def test_report_chunks_are_emitted_and_concatenate_to_the_text(settings, shot):
    llm = FakeLLM(text="What we found\nAlpha beta gamma.\nWhat to do now\n1. Change passwords.\n")
    findings, events = await run_agent(settings, llm, payload(make_findings(shot)))

    chunks = [e.data["text"] for e in events if e.type == "report_chunk"]
    assert len(chunks) > 1
    report = findings[0]
    assert "".join(chunks) == report.data["en"]
    assert report.data["en"].startswith("What we found")


async def test_llm_failure_uses_the_template_and_still_streams(settings, shot):
    findings, events = await run_agent(settings, BrokenLLM(), payload(make_findings(shot)))

    chunks = [e.data["text"] for e in events if e.type == "report_chunk"]
    en = findings[0].data["en"]
    assert "".join(chunks) == en
    positions = [en.index(h) for h in HEADINGS]
    assert positions == sorted(positions)
    assert "Model report unavailable" in " ".join(steps(events))
    assert findings[0].data["te"] == ""
    assert any("Telugu translation unavailable" in s for s in steps(events))


async def test_sarvam_path_splits_long_text_and_sends_the_key_in_the_header(settings, shot):
    keyed = settings.model_copy(update={"sarvam_api_key": "test-key-not-real"})
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(SARVAM).mock(
            return_value=httpx.Response(200, json={"translated_text": "భాగం"})
        )
        findings, _ = await run_agent(keyed, TwoFaceLLM(), payload(make_findings(shot)))

    assert route.call_count == len(split_text(findings[0].data["en"], 900))
    assert route.call_count >= 1
    request = route.calls[0].request
    assert request.headers["api-subscription-key"] == "test-key-not-real"
    body = json.loads(request.content)
    assert body["source_language_code"] == "en-IN"
    assert body["target_language_code"] == "te-IN"
    assert len(body["input"]) <= 900
    assert findings[0].data["te"] == "\n\n".join(["భాగం"] * route.call_count)


async def test_sarvam_failure_falls_back_to_llm_translation(settings, shot):
    keyed = settings.model_copy(update={"sarvam_api_key": "test-key-not-real"})
    llm = TwoFaceLLM(telugu="తెలుగు LLM")
    with respx.mock(assert_all_called=False) as mock:
        mock.post(SARVAM).mock(return_value=httpx.Response(500, json={"error": "down"}))
        findings, events = await run_agent(keyed, llm, payload(make_findings(shot)))

    assert findings[0].data["te"] == "తెలుగు LLM"
    assert any("Sarvam translation failed" in s for s in steps(events))
    assert llm.complete_messages[0][0]["content"] == TELUGU_SYSTEM


async def test_both_translators_failing_leaves_telugu_empty_and_says_so(settings, shot):
    keyed = settings.model_copy(update={"sarvam_api_key": "test-key-not-real"})
    with respx.mock(assert_all_called=False) as mock:
        mock.post(SARVAM).mock(return_value=httpx.Response(503))
        findings, events = await run_agent(keyed, BrokenLLM(), payload(make_findings(shot)))

    assert findings[0].data["te"] == ""
    assert any("the report is in English only" in s for s in steps(events))


async def test_without_a_key_the_model_translates(settings, shot):
    findings, _ = await run_agent(settings, TwoFaceLLM(telugu="తెలుగు మోడల్"), payload(make_findings(shot)))
    assert findings[0].data["te"] == "తెలుగు మోడల్"


async def test_html_report_is_written_with_telugu_section_and_findings(settings, shot):
    findings, _ = await run_agent(settings, TwoFaceLLM(telugu="తెలుగు సారాంశం"), payload(make_findings(shot)))
    html_path = settings.data_dir / "reports" / SCAN / "report.html"
    html = html_path.read_text(encoding="utf-8")

    assert str(html_path) in findings[0].evidence
    assert 'lang="te"' in html
    assert "Noto Sans Telugu" in html
    assert "తెలుగు సారాంశం" in html
    assert '<span class="badge red">red</span>' in html
    assert "Search engines see gambling text" in html
    assert "casino.example" in html
    assert "/api/evidence/scan1/chameleon-1.png" in html


async def test_pdf_is_skipped_gracefully_without_weasyprint(settings, shot, monkeypatch):
    monkeypatch.setitem(sys.modules, "weasyprint", None)  # makes `import weasyprint` raise ImportError
    findings, events = await run_agent(settings, FakeLLM(), payload(make_findings(shot)))

    assert "PDF skipped: WeasyPrint not installed" in steps(events)
    assert not any(p.endswith(".pdf") for p in findings[0].evidence)


async def test_pdf_is_written_when_weasyprint_is_available(settings, shot, monkeypatch):
    seen: dict[str, str] = {}

    class FakeHTML:
        def __init__(self, string: str, base_url: str):
            seen["html"] = string

        def write_pdf(self, path: str) -> None:
            Path(path).write_bytes(b"%PDF-fake")

    fake = types.ModuleType("weasyprint")
    fake.HTML = FakeHTML  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "weasyprint", fake)

    findings, events = await run_agent(settings, FakeLLM(), payload(make_findings(shot)))

    pdf = settings.data_dir / "reports" / SCAN / "report.pdf"
    assert pdf.read_bytes() == b"%PDF-fake"
    assert str(pdf) in findings[0].evidence
    assert "file:///" in seen["html"]  # PDF screenshots point at files, not at the API
    assert "PDF report saved" in steps(events)


async def test_report_finding_and_verdict_event(settings, shot):
    findings, events = await run_agent(settings, FakeLLM(), payload(make_findings(shot)))

    report = findings[0]
    assert report.kind == "report"
    assert report.agent == "translator"
    assert report.severity == 85  # cloaking 80 + one more confirming agent (+5)
    assert report.evidence[0].endswith("report.html")
    assert report.evidence[-1].endswith(".zip")
    assert set(report.data) == {"en", "te", "verdict"}
    assert report.data["verdict"]["level"] == "red"

    verdict_events = [e for e in events if e.type == "verdict"]
    assert len(verdict_events) == 1
    assert verdict_events[0].data["level"] == "red"
    assert verdict_events[0].data["risk_score"] == 85


async def test_unsafe_scan_id_is_rejected(settings, shot):
    with pytest.raises(ValueError):
        await run_agent(settings, FakeLLM(), payload(make_findings(shot), scan_id="../escape"))


async def test_no_findings_gives_an_unknown_report(settings):
    findings, events = await run_agent(settings, FakeLLM(), payload([]))
    assert findings[0].data["verdict"]["level"] == "unknown"
    assert findings[0].severity == 0
