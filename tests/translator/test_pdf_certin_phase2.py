"""CERT-In incident-format PDF (agents/translator/pdf.py) and the translator step that builds it.
Offline: FakeLLM for models; PDF text is checked through ReportLab's story (the PDF streams are compressed)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image as PILImage
from reportlab.platypus import Paragraph, Table

from agents.core import AgentContext, Emitter, FakeLLM, Finding, MemorySink, Settings, Verdict
from agents.translator import pdf as certin_pdf
from agents.translator.agent import TranslatorAgent
from agents.translator.pdf import TITLE, build_certin_pdf

SCAN = "scan-pdf1"
SITE = "https://college.example.ac.in/"
PAGE_RE = re.compile(rb"/Type\s*/Page(?![s\w])")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path, sarvam_api_key="")


@pytest.fixture
def shot(settings: Settings) -> Path:
    path = settings.evidence_dir / SCAN / "chameleon-googlebot.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    PILImage.new("RGB", (640, 360), (20, 40, 80)).save(path)
    return path


def verdict(findings: list[Finding]) -> Verdict:
    return Verdict(
        target=SITE,
        risk_score=88,
        level="red",
        headline="Googlebot is shown gambling spam on college.example.ac.in that visitors do not see.",
        findings=findings,
    )


def cloaking(shot: Path | None = None) -> Finding:
    evidence = [
        "https://college.example.ac.in/ -> https://casino.example/ (js)",
        "outbound link: https://slot-win.example/",
        "redirect: a.example/ -> https://casino.example/x",
    ]
    if shot is not None:
        evidence.insert(0, str(shot))
    return Finding(
        agent="chameleon",
        kind="cloaking",
        severity=85,
        summary="Search engines see gambling text while visitors see a college page.",
        url=SITE,
        evidence=evidence,
        data={"diffs": []},
    )


def root_cause() -> Finding:
    return Finding(
        agent="pathfinder",
        kind="root_cause",
        severity=85,
        summary="Known vulnerability in an old plugin; most likely way in: old plugin (high confidence).",
        url=SITE,
        data={
            "site": SITE,
            "compromise_type": "cloaking",
            "compromise_label": "Cloaked gambling spam",
            "mechanism": "a planted script swaps the page for Googlebot",
            "entry": [
                {
                    "vector": "Old slider plugin 4.6",
                    "detail": "Known public exploit.",
                    "score": 0.8,
                    "confidence": "high",
                    "evidence": [],
                }
            ],
            "malware_location": ["wp-content/uploads/ (unknown .php files)", "theme functions.php"],
            "checklist": ["Restore functions.php from a clean backup.", "Rotate the admin password."],
            "first_seen": "2026-11-02",
            "campaigns": [{"host": "casino.example", "param": "aff", "value": "4471"}],
        },
    )


def _plain(story: list[Any]) -> str:
    """All visible text of a story, including table cells."""
    parts: list[str] = []
    for flow in story:
        if isinstance(flow, Paragraph):
            parts.append(flow.getPlainText())
        elif isinstance(flow, Table):
            for row in flow._cellvalues:  # noqa: SLF001 - ReportLab keeps the cell flowables here
                for cell in row:
                    if isinstance(cell, Paragraph):
                        parts.append(cell.getPlainText())
                    elif isinstance(cell, str):
                        parts.append(cell)
        else:
            inner = getattr(flow, "_content", None)
            if inner:
                parts.append(_plain(list(inner)))
    return "\n".join(parts)


def _story(findings: list[Finding], *, te: str = "", en: str = "", shot_dir: Path | None = None) -> list[Any]:
    return certin_pdf._story(
        SITE,
        verdict(findings),
        findings,
        en,
        te,
        shot_dir or Path("."),
        certin_pdf._styles("Helvetica", "Helvetica-Bold"),
    )


def _pages(path: Path) -> int:
    return len(PAGE_RE.findall(path.read_bytes()))


def test_builds_a_pdf_with_the_draft_header_and_all_sections(settings, shot, tmp_path):
    out = build_certin_pdf(
        tmp_path / "x.pdf",
        SITE,
        verdict([cloaking(shot), root_cause()]),
        [cloaking(shot), root_cause()],
        "What we found\nSpam is shown to Googlebot.",
        "",
        settings.evidence_dir,
    )
    data = out.read_bytes()
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")
    assert _pages(out) >= 1


def test_story_has_the_title_and_every_numbered_section(shot):
    text = _plain(_story([cloaking(shot), root_cause()], shot_dir=shot.parent.parent))
    assert TITLE in text
    assert TITLE == "Cyber Security Incident Report (CERT-In format) \u2014 DRAFT, not submitted"
    for n in range(1, 11):
        assert re.search(rf"^{n}\. ", text, re.M), f"section {n} missing"
    assert "Status: DRAFT" in text


def test_reporter_fields_are_placeholders(shot):
    text = _plain(_story([cloaking(shot)]))
    assert text.count("[to be filled by the site owner]") >= 4


def test_incident_type_and_indicators_come_from_the_findings(shot):
    findings = [cloaking(shot), root_cause()]
    text = _plain(_story(findings))
    assert "Cloaking: Googlebot is shown spam" in text
    assert "slot-win.example" in text  # outbound link evidence
    assert "casino.example" in text  # redirect destination
    assert "host=casino.example, param=aff, value=4471" in text  # campaign IDs from the root cause
    assert "Old slider plugin 4.6" in text and "wp-content/uploads/" in text  # likely way in, where to look


def test_remediation_uses_the_root_cause_checklist_or_the_default(shot):
    with_rc = _plain(_story([root_cause()]))
    assert "Restore functions.php from a clean backup." in with_rc
    without = _plain(_story([cloaking(shot)]))
    assert "Back up the site files and database" in without
    assert "Restore functions.php" not in without


def test_no_root_cause_says_logs_are_needed(shot):
    text = _plain(_story([cloaking(shot)]))
    assert "No root-cause analysis was run" in text


def test_first_observed_comes_from_root_cause_and_detection_from_findings(shot):
    text = _plain(_story([cloaking(shot), root_cause()]))
    assert "2026-11-02" in text
    assert "Detected by Kavach" in text


def test_screenshots_only_when_the_file_exists_and_inside_the_evidence_dir(settings, shot):
    missing = settings.evidence_dir / SCAN / "gone.png"
    outside = settings.data_dir.parent / "elsewhere.png"
    f = Finding(
        agent="chameleon",
        kind="cloaking",
        severity=50,
        summary="s",
        evidence=[str(missing), str(outside), str(shot), str(shot)],
    )
    shots = certin_pdf._screenshots([f], settings.evidence_dir)
    assert [p for p, _ in shots] == [shot]  # the duplicate is listed once


def test_at_most_three_screenshots_are_embedded(settings):
    paths = []
    for i in range(5):
        p = settings.evidence_dir / SCAN / f"shot{i}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        PILImage.new("RGB", (100, 50), (i * 40, 0, 0)).save(p)
        paths.append(str(p))
    f = Finding(agent="chameleon", kind="cloaking", severity=50, summary="s", evidence=paths)
    assert len(certin_pdf._screenshots([f], settings.evidence_dir)) == 3


def test_evidence_table_is_capped_and_says_how_many_more(shot):
    many = [
        Finding(
            agent="librarian",
            kind="suspect_url",
            severity=10,
            summary=f"item {i}",
            url=f"https://h{i}.example/",
        )
        for i in range(40)
    ]
    text = _plain(_story(many))
    assert "item 0" in text and "item 24" in text and "item 39" not in text
    assert "15 more findings" in text


def test_telugu_block_without_a_font_is_a_note_not_glyphs(monkeypatch, shot):
    monkeypatch.setattr(certin_pdf, "telugu_font_name", lambda: None)
    text = _plain(_story([cloaking(shot)], te="తెలుగు సారాంశం"))
    assert "Telugu version: see the Telugu section of the HTML report" in text
    assert "తెలుగు సారాంశం" not in text


def test_telugu_block_with_a_font_is_written_in_that_font(monkeypatch, shot):
    # CI runners have no Telugu font: register a stand-in face under the name, as telugu_font_name() would.
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    from reportlab.pdfbase.ttfonts import TTFont

    if "KavachTelugu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("KavachTelugu", str(certin_pdf._VERA_DIR / "Vera.ttf")))
        registerFontFamily("KavachTelugu", normal="KavachTelugu", bold="KavachTelugu", italic="KavachTelugu",
                           boldItalic="KavachTelugu")
    monkeypatch.setattr(certin_pdf, "telugu_font_name", lambda: "KavachTelugu")
    story = _story([cloaking(shot)], te="తెలుగు సారాంశం")
    telugu = [f for f in story if isinstance(f, Paragraph) and "తెలుగు" in f.getPlainText()]
    assert telugu and telugu[0].style.fontName == "KavachTelugu"


def test_telugu_font_lookup_is_safe_without_fonts(monkeypatch):
    monkeypatch.setattr(certin_pdf, "_registered", {"telugu": None})
    monkeypatch.setattr(certin_pdf, "_TELUGU_CANDIDATES", (("/no/such/font.ttf", None),))
    monkeypatch.setenv("KAVACH_TELUGU_FONT", "/no/such/other.ttf")
    assert certin_pdf.telugu_font_name() is None


def test_long_report_spans_several_pages_and_numbers_them(settings, shot, tmp_path):
    findings = [cloaking(shot)] + [
        Finding(
            agent="librarian",
            kind="suspect_url",
            severity=10,
            summary=f"lead number {i} " * 4,
            url=f"https://h{i}.example/",
        )
        for i in range(25)
    ]
    out = build_certin_pdf(
        tmp_path / "long.pdf", SITE, verdict(findings), findings, "x " * 3000, "", settings.evidence_dir
    )
    assert _pages(out) >= 2


def test_root_cause_helpers_and_time_formatting():
    assert certin_pdf._rc([cloaking()]) is None
    assert certin_pdf._rc([root_cause()])["compromise_label"] == "Cloaked gambling spam"
    from datetime import datetime

    assert certin_pdf._when(datetime(2026, 12, 1, 10, 30)) == "01 December 2026, 10:30 UTC"
    assert certin_pdf._as_list("one") == ["one"] and certin_pdf._as_list(None) == []


def test_indicators_are_deduplicated_and_hosts_parsed():
    f = Finding(
        agent="x",
        kind="cloaking",
        severity=1,
        summary="s",
        evidence=[
            "outbound link: https://slot-win.example/a",
            "outbound link: https://slot-win.example/b",
            "redirect: a -> b -> https://casino.example/go",
        ],
    )
    spam, dests = certin_pdf._indicators([f, f])
    assert spam == ["slot-win.example"]
    assert dests == ["https://casino.example/go"]


def test_ips_come_from_finding_data_when_present():
    f = Finding(agent="x", kind="cloaking", severity=1, summary="s", data={"ip": "203.0.113.7"})
    assert certin_pdf._ips([f], None) == ["203.0.113.7"]
    assert certin_pdf._ips([cloaking()], None) == []


async def _run(settings: Settings, findings: list[Finding]) -> tuple[list[Finding], list[Any]]:
    sink = MemorySink()
    agent = TranslatorAgent(AgentContext(settings=settings, llm=FakeLLM(text="What we found\nSpam.\n")))
    raw = json.dumps(
        {"target": SITE, "scan_id": SCAN, "findings": [f.model_dump(mode="json") for f in findings]}
    )
    out = await agent.scan(raw, Emitter(SCAN, "translator", [sink]))
    return out, sink.events


def _steps(events: list[Any]) -> list[str]:
    return [e.message for e in events if e.type == "step"]


async def test_translator_writes_the_certin_pdf_and_reports_the_step(settings, shot, monkeypatch):
    monkeypatch.setitem(sys.modules, "weasyprint", None)  # WeasyPrint is not used any more
    findings, events = await _run(settings, [cloaking(shot), root_cause()])

    pdf = settings.data_dir / "reports" / SCAN / "report.pdf"
    assert pdf.read_bytes().startswith(b"%PDF-")
    assert str(pdf) in findings[0].evidence
    assert "Building the CERT-In PDF report" in _steps(events)
    assert "PDF report saved" in _steps(events)


async def test_translator_keeps_going_when_the_pdf_build_fails(settings, shot, monkeypatch):
    def boom(*_a: Any, **_k: Any) -> Path:
        raise RuntimeError("font broke")

    monkeypatch.setattr("agents.translator.agent.build_certin_pdf", boom)
    findings, events = await _run(settings, [cloaking(shot)])

    assert findings[0].kind == "report"  # the agent still succeeds
    assert not any(p.endswith(".pdf") for p in findings[0].evidence)
    assert any("CERT-In PDF failed (RuntimeError)" in s for s in _steps(events))
    assert (settings.data_dir / "reports" / SCAN / "report.html").is_file()
