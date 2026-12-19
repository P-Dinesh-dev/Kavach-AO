"""Report pieces: text splitting, Sarvam chunking, section parsing, fix steps, evidence pack and draft email.
Offline: respx for Sarvam, FakeLLM for models."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import httpx
import pytest
import respx

from agents.core import Emitter, FakeLLM, Finding, MemorySink, Settings, Verdict
from agents.core.base import AgentContext
from agents.translator.agent import TranslatorAgent
from agents.translator.certin import CERT_IN_EMAIL, build_evidence_pack, evidence_relpath
from agents.translator.fallback import HEADINGS, fallback_report, fix_steps
from agents.translator.render import parse_sections
from agents.translator.telugu import TeluguError, sarvam_translate, split_text

SARVAM = "https://api.sarvam.ai/translate"


@pytest.fixture(autouse=True)
def no_weasyprint(monkeypatch):
    # Deterministic: no PDF unless a test fakes WeasyPrint itself.
    monkeypatch.setitem(sys.modules, "weasyprint", None)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, sarvam_api_key="")


def finding(agent, kind, severity=0, **kw) -> Finding:
    return Finding(agent=agent, kind=kind, severity=severity, summary=kw.pop("summary", f"{kind} seen"), **kw)


# ---- text splitting -------------------------------------------------------------------------

def test_split_text_keeps_every_chunk_within_the_limit():
    text = "\n\n".join(f"Paragraph {i} " + ("word " * 80) for i in range(12))
    chunks = split_text(text, 900)
    assert len(chunks) > 1
    assert all(len(c) <= 900 for c in chunks)
    assert "Paragraph 0" in chunks[0] and "Paragraph 11" in chunks[-1]


def test_split_text_handles_a_single_long_word_and_empty_input():
    assert split_text("", 900) == []
    assert all(len(c) <= 10 for c in split_text("x" * 35, 10))


# ---- Sarvam ---------------------------------------------------------------------------------

async def test_sarvam_translate_sends_one_request_per_chunk(settings):
    text = "\n\n".join(("Sentence about a hacked page. " * 30) for _ in range(5))
    expected = len(split_text(text, 900))
    assert expected > 1
    with respx.mock(assert_all_called=True) as mock:
        route = mock.post(SARVAM).mock(return_value=httpx.Response(200, json={"translated_text": "à°’à°• à°­à°¾à°—à°‚"}))
        result = await sarvam_translate(text, "test-key-not-real", timeout_s=5)
    assert route.call_count == expected
    assert result == "\n\n".join(["à°’à°• à°­à°¾à°—à°‚"] * expected)
    for call in route.calls:
        assert len(json.loads(call.request.content)["input"]) <= 900


async def test_sarvam_http_error_raises_without_leaking_the_key():
    with respx.mock(assert_all_called=False) as mock:
        mock.post(SARVAM).mock(return_value=httpx.Response(401, json={"message": "bad key"}))
        with pytest.raises(TeluguError) as err:
            await sarvam_translate("Hello.", "test-key-not-real", timeout_s=5)
    assert "401" in str(err.value)
    assert "test-key-not-real" not in str(err.value)


async def test_sarvam_unexpected_answer_raises():
    with respx.mock(assert_all_called=False) as mock:
        mock.post(SARVAM).mock(return_value=httpx.Response(200, json={"other": 1}))
        with pytest.raises(TeluguError):
            await sarvam_translate("Hello.", "k", timeout_s=5)


# ---- sections and fix steps ----------------------------------------------------------------

def test_parse_sections_finds_the_four_headings_with_markdown_noise():
    text = "Intro line.\n**What we found**\nA.\n## Why it matters:\nB.\nWhat to do now\n1. C.\nHow to report\nD."
    sections = parse_sections(text)
    assert [t for t, _ in sections] == ["", "What we found", "Why it matters", "What to do now", "How to report"]
    assert dict(sections)["What to do now"] == "1. C."


def test_parse_sections_without_headings_is_one_section():
    assert parse_sections("Just text.") == [("", "Just text.")]


def test_fix_steps_follow_the_findings_and_keep_the_order():
    findings = [
        finding("chameleon", "cloaking", 80),
        finding("locksmith", "dangling_subdomain", 70),
        finding("locksmith", "outdated_software", 40),
        finding("librarian", "ownership_token", 50),
    ]
    steps = fix_steps(findings)
    joined = " | ".join(steps)
    assert "passwords" in steps[0].lower()  # passwords first
    assert ".htaccess" in joined and "wp-config" in joined and "functions.php" in joined
    assert "Search Console" in joined and "verification" in joined
    assert "DNS" in joined
    assert "Update the CMS" in joined
    assert "review" in steps[-1].lower()  # Google re-review last


def test_fix_steps_for_only_weak_findings_skip_the_compromise_steps():
    steps = fix_steps([finding("locksmith", "outdated_software", 40)])
    assert len(steps) == 1 and "Update the CMS" in steps[0]


def test_fallback_report_has_all_headings_in_order_for_a_red_site():
    findings = [finding("chameleon", "cloaking", 80, summary="Gambling text for bots only.", url="https://x.gov.in/")]
    verdict = Verdict(target="https://x.gov.in/", risk_score=80, level="red", headline="Bad site.", findings=findings)
    text = fallback_report("https://x.gov.in/", verdict, findings)
    positions = [text.index(h) for h in HEADINGS]
    assert positions == sorted(positions)
    assert "CERT-In" in text and "incident@cert-in.org.in" in text
    assert "1. " in text


def test_fallback_report_for_unknown_does_not_claim_safety():
    verdict = Verdict(target="t", risk_score=0, level="unknown", headline="Could not finish.", findings=[])
    text = fallback_report("t", verdict, [])
    assert "safe" not in text.lower()
    assert "Run the check again later." in text


# ---- evidence pack and draft email ---------------------------------------------------------

def test_evidence_relpath_only_accepts_images_inside_the_evidence_dir(tmp_path):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    assert evidence_relpath(str(evidence / "s1" / "a.png"), evidence) == "s1/a.png"
    assert evidence_relpath("s1/a.png", evidence) == "s1/a.png"
    assert evidence_relpath("../../secret.png", evidence) is None
    assert evidence_relpath(str(tmp_path / "other.png"), evidence) is None
    assert evidence_relpath("https://x.gov.in -> https://y", evidence) is None


async def _run_and_pack(settings: Settings, findings: list[Finding]):
    raw = json.dumps(
        {
            "target": "https://college.example.ac.in/",
            "scan_id": "scan9",
            "findings": [f.model_dump(mode="json") for f in findings],
        }
    )
    agent = TranslatorAgent(AgentContext(settings=settings, llm=FakeLLM()))
    out = await agent.scan(raw, Emitter("scan9", "translator", [MemorySink()]))
    return out[0]


async def test_evidence_pack_contents_and_offline_screenshot_links(settings):
    shot = settings.evidence_dir / "scan9" / "chameleon-1.png"
    shot.parent.mkdir(parents=True, exist_ok=True)
    shot.write_bytes(b"\x89PNG fake")
    findings = [
        finding(
            "chameleon",
            "cloaking",
            80,
            summary="Bots see gambling text.",
            url="https://college.example.ac.in/",
            evidence=[str(shot), "https://college.example.ac.in/ -> https://casino.example/"],
        )
    ]
    report = await _run_and_pack(settings, findings)
    zip_path = Path(report.evidence[-1])
    assert zip_path.name == "kavach-evidence-scan9.zip"
    assert zipfile.is_zipfile(zip_path)

    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert {"report.html", "findings.json", "email.txt", "screenshots/chameleon-1.png"} <= names
        assert "report.pdf" in names  # the CERT-In format PDF (ReportLab) travels with the pack
        html = zf.read("report.html").decode("utf-8")
        assert "screenshots/chameleon-1.png" in html
        assert "/api/evidence/" not in html
        payload = json.loads(zf.read("findings.json"))
        assert payload["verdict"]["level"] == "red"
        assert payload["findings"][0]["kind"] == "cloaking"
        email = zf.read("email.txt").decode("utf-8")

    assert f"To: {CERT_IN_EMAIL}" in email
    assert "DRAFT - NOT SENT" in email
    assert "https://college.example.ac.in/" in email
    assert "Observed behaviour:" in email
    assert "screenshots/chameleon-1.png" in email
    assert "Date checked:" in email


async def test_evidence_pack_builds_without_a_report_html(settings):
    findings = [finding("locksmith", "outdated_software", 40, summary="Old CMS.")]
    verdict = Verdict(target="https://a.gov.in", risk_score=40, level="amber", headline="h", findings=findings)
    zip_path = build_evidence_pack("scan7", "https://a.gov.in", verdict, findings, settings=settings)
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
    assert names == {"findings.json", "email.txt"}


def test_evidence_pack_rejects_unsafe_scan_ids(settings):
    verdict = Verdict(target="t", risk_score=0, level="unknown", headline="h", findings=[])
    with pytest.raises(ValueError):
        build_evidence_pack("../x", "t", verdict, [], settings=settings)

