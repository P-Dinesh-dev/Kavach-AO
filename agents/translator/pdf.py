"""CERT-In incident-format PDF, built with ReportLab platypus (A4).

A DRAFT for the site owner. Nothing is submitted: the reporter fields are placeholders and the owner
reviews the document before sending it to CERT-In themselves.

Telugu text needs a font with Telugu glyphs. The first one found on this machine is used; when none is
found, the PDF says the Telugu version is in the HTML report instead of printing broken glyphs.
"""

from __future__ import annotations

import glob
import logging
import os
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from agents.core import Finding, Verdict

from .certin import CERT_IN_EMAIL, evidence_relpath

log = logging.getLogger("kavach.translator.pdf")

MARGIN = 20 * mm
CONTENT_WIDTH = A4[0] - 2 * MARGIN
MAX_SHOT_HEIGHT = 80 * mm
MAX_SHOTS = 3
MAX_EVIDENCE_ROWS = 25
MAX_NARRATIVE_CHARS = 6000
PLACEHOLDER = "[to be filled by the site owner]"
TELUGU_NOTE = "Telugu version: see the Telugu section of the HTML report (report.html)."
TITLE = "Cyber Security Incident Report (CERT-In format) \u2014 DRAFT, not submitted"

_BODY_FONT = "KavachBody"
_BOLD_FONT = "KavachBodyBold"
_TELUGU_FONT = "KavachTelugu"
_VERA_DIR = Path(reportlab.__file__).resolve().parent / "fonts"

# (path, subfontIndex) pairs, tried in order. Windows collections need the subfont index.
_TELUGU_CANDIDATES: tuple[tuple[str, int | None], ...] = (
    ("C:/Windows/Fonts/Nirmala.ttc", 0),
    ("C:/Windows/Fonts/gautami.ttf", None),
    ("C:/Windows/Fonts/vani.ttf", None),
    ("C:/Windows/Fonts/Tunga.ttf", None),
    ("/usr/share/fonts/truetype/noto/NotoSansTelugu-Regular.ttf", None),
    ("/usr/share/fonts/truetype/lohit-telugu/Lohit-Telugu.ttf", None),
    ("/usr/share/fonts/opentype/noto/NotoSansTelugu-Regular.otf", None),
    ("/Library/Fonts/NotoSansTelugu-Regular.ttf", None),
)

_registered: dict[str, bool] = {}


def _register_fonts() -> tuple[str, str]:
    """Latin body fonts: Vera ships with ReportLab and covers the punctuation used here."""
    if not _registered.get("body"):
        try:
            pdfmetrics.registerFont(TTFont(_BODY_FONT, str(_VERA_DIR / "Vera.ttf")))
            pdfmetrics.registerFont(TTFont(_BOLD_FONT, str(_VERA_DIR / "VeraBd.ttf")))
        except Exception:  # noqa: BLE001 - fall back to the built-in Helvetica
            log.warning("bundled Vera font not found; using Helvetica")
            return "Helvetica", "Helvetica-Bold"
        _registered["body"] = True
    return _BODY_FONT, _BOLD_FONT


def telugu_font_name() -> str | None:
    """Register the first usable Telugu font and return its name, or None when the machine has none."""
    if _registered.get("telugu") is not None:
        return _TELUGU_FONT if _registered["telugu"] else None
    candidates: list[tuple[str, int | None]] = []
    env = os.environ.get("KAVACH_TELUGU_FONT", "").strip()
    if env:
        candidates.append((env, None))
    candidates.extend(_TELUGU_CANDIDATES)
    for pattern in ("/usr/share/fonts/**/*Telugu*.ttf", "/usr/share/fonts/**/*telugu*.otf"):
        candidates.extend((p, None) for p in glob.glob(pattern, recursive=True))
    for path, index in candidates:
        if not Path(path).is_file():
            continue
        try:
            font = (
                TTFont(_TELUGU_FONT, path)
                if index is None
                else TTFont(_TELUGU_FONT, path, subfontIndex=index)
            )
            pdfmetrics.registerFont(font)
            # One face for every style, so <b>/<i> markup in a Telugu paragraph never fails to resolve.
            registerFontFamily(_TELUGU_FONT, normal=_TELUGU_FONT, bold=_TELUGU_FONT, italic=_TELUGU_FONT,
                               boldItalic=_TELUGU_FONT)
        except Exception as e:  # noqa: BLE001 - try the next candidate
            log.info("Telugu font %s unusable (%s)", path, type(e).__name__)
            continue
        _registered["telugu"] = True
        return _TELUGU_FONT
    _registered["telugu"] = False
    return None


def _styles(body: str, bold: str) -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    return {
        "title": ParagraphStyle("kTitle", parent=base, fontName=bold, fontSize=14, leading=18, spaceAfter=6),
        "meta": ParagraphStyle(
            "kMeta",
            parent=base,
            fontName=body,
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#555555"),
        ),
        "h": ParagraphStyle(
            "kH",
            parent=base,
            fontName=bold,
            fontSize=11,
            leading=14,
            spaceBefore=10,
            spaceAfter=4,
            textColor=colors.HexColor("#0b2e5c"),
        ),
        "p": ParagraphStyle(
            "kP", parent=base, fontName=body, fontSize=9.5, leading=13, alignment=TA_LEFT, spaceAfter=3
        ),
        "cell": ParagraphStyle("kCell", parent=base, fontName=body, fontSize=8.5, leading=10.5),
        "cellb": ParagraphStyle("kCellB", parent=base, fontName=bold, fontSize=8.5, leading=10.5),
        "small": ParagraphStyle(
            "kSmall", parent=base, fontName=body, fontSize=8, leading=10, textColor=colors.HexColor("#555555")
        ),
    }


def _p(text: str) -> str:
    """Escape text for a Paragraph; newlines become line breaks."""
    return escape(text).replace("\n", "<br/>")


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower() if url.startswith(("http://", "https://")) else ""


def _rc(findings: Iterable[Finding]) -> dict[str, Any] | None:
    """Data of the root-cause finding, when Pathfinder produced one."""
    for f in findings:
        if f.kind == "root_cause":
            return f.data
    return None


def _when(ts: datetime) -> str:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts.astimezone(UTC).strftime("%d %B %Y, %H:%M UTC")


def _as_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list | tuple):
        return [str(v) for v in value if str(v).strip()]
    return []


def _ips(findings: list[Finding], rc: dict[str, Any] | None) -> list[str]:
    found: list[str] = []
    sources = [f.data for f in findings] + [(rc or {}).get("forensics") or {}]
    for data in sources:
        if not isinstance(data, dict):
            continue
        for key in ("ip", "ips", "ip_address", "addresses"):
            for ip in _as_list(data.get(key)):
                if ip not in found:
                    found.append(ip)
    return found


def _incident_types(findings: list[Finding], rc: dict[str, Any] | None) -> list[str]:
    labels = {
        "cloaking": "Cloaking: Googlebot is shown spam that normal visitors do not see",
        "injected_spam": "SEO spam injected into the page",
        "redirect_hijack": "Redirect hijack: phone visitors from Google are sent to another site",
        "indexed_spam": "Spam pages indexed under the site",
    }
    kinds = {f.kind for f in findings}
    out = [label for kind, label in labels.items() if kind in kinds]
    if rc and rc.get("compromise_label"):
        out.append(f"Root-cause analysis: {rc['compromise_label']}")
    return out


def _indicators(findings: list[Finding]) -> tuple[list[str], list[str]]:
    """(spam or outbound domains, redirect destinations) taken from the evidence lines of the findings."""
    spam: list[str] = []
    dests: list[str] = []
    for f in findings:
        for item in f.evidence:
            if item.startswith("outbound link: "):
                host = _host(item[len("outbound link: ") :].strip())
                if host and host not in spam:
                    spam.append(host)
            elif item.startswith("redirect: ") and " -> " in item:
                last = item.rsplit(" -> ", 1)[-1].strip()
                if last and last not in dests:
                    dests.append(last)
    return spam, dests


def _screenshots(findings: list[Finding], evidence_dir: Path) -> list[tuple[Path, str]]:
    shots: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for f in findings:
        for item in f.evidence:
            rel = evidence_relpath(item, evidence_dir)
            if rel is None:
                continue
            path = evidence_dir / rel
            if path in seen or not path.is_file():
                continue
            seen.add(path)
            shots.append((path, f"{f.kind}: {f.summary[:120]}"))
    return shots[:MAX_SHOTS]


def _image_flow(path: Path, caption: str, st: dict[str, ParagraphStyle]) -> list[Any] | None:
    try:
        w, h = ImageReader(str(path)).getSize()
    except Exception:  # noqa: BLE001 - a broken screenshot is skipped, not fatal
        return None
    if not w or not h:
        return None
    ratio = w / h
    width = min(CONTENT_WIDTH, MAX_SHOT_HEIGHT * ratio)
    height = width / ratio
    return [
        KeepTogether(
            [
                Image(str(path), width=width, height=height),
                Paragraph(_p(caption), st["small"]),
                Spacer(1, 4),
            ]
        )
    ]


class _NumberedCanvas(rl_canvas.Canvas):
    """Canvas that knows the page total, so each footer can read 'Page x of y'."""

    footer_text = ""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._pages: list[dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 - ReportLab API name
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self.setFont(_BODY_FONT if _BODY_FONT in pdfmetrics.getRegisteredFontNames() else "Helvetica", 8)
            self.setFillColor(colors.HexColor("#555555"))
            self.drawString(MARGIN, 12 * mm, self.footer_text)
            self.drawRightString(A4[0] - MARGIN, 12 * mm, f"Page {self._pageNumber} of {total}")
            super().showPage()
        super().save()


def _story(
    site: str,
    verdict: Verdict,
    findings: list[Finding],
    en_text: str,
    te_text: str,
    evidence_dir: Path,
    st: dict[str, ParagraphStyle],
) -> list[Any]:
    rc = _rc(findings)
    body: list[Any] = []
    real = [f for f in findings if f.kind != "report"]
    now = datetime.now(UTC)

    def section(title: str) -> None:
        body.append(Paragraph(_p(title), st["h"]))

    def para(text: str) -> None:
        body.append(Paragraph(_p(text), st["p"]))

    def table(rows: list[list[str]], widths: list[float], header: bool = False) -> None:
        data = [
            [Paragraph(_p(cell), st["cellb" if header and i == 0 else "cell"]) for cell in row]
            for i, row in enumerate(rows)
        ]
        t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
        t.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f2f4f7"))
                    if not header
                    else ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e4e9f0")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        body.append(t)
        body.append(Spacer(1, 4))

    body.append(Paragraph(_p(TITLE), st["title"]))
    body.append(
        Paragraph(
            _p(
                f"Generated {now.strftime('%d %B %Y, %H:%M UTC')} by Kavach for the site owner. Review it, fill in the "
                f"placeholders, and send it to {CERT_IN_EMAIL} yourself. Kavach has not sent anything."
            ),
            st["meta"],
        )
    )

    section("1. Reporter and organisation")
    table(
        [
            ["Organisation name", PLACEHOLDER],
            ["Address", PLACEHOLDER],
            ["Contact person and designation", PLACEHOLDER],
            ["Email and phone", PLACEHOLDER],
        ],
        [CONTENT_WIDTH * 0.35, CONTENT_WIDTH * 0.65],
    )

    section("2. Incident type")
    para("Category: website compromise (SEO spam, cloaking or redirect).")
    types = _incident_types(real, rc)
    if types:
        for t in types:
            para(f"\u2022 {t}")
    else:
        para("No compromise was confirmed by the checks.")

    section("3. Affected system")
    hosts: list[str] = []
    for f in real:
        h = _host(f.url or "")
        if h and h not in hosts:
            hosts.append(h)
    ips = _ips(real, rc)
    table(
        [
            ["Site URL", site or PLACEHOLDER],
            ["Hosts seen in the findings", ", ".join(hosts) or "not recorded"],
            ["IP address", ", ".join(ips) or "not recorded in the scan"],
        ],
        [CONTENT_WIDTH * 0.35, CONTENT_WIDTH * 0.65],
    )

    section("4. Date and time")
    first = str((rc or {}).get("first_seen") or "") or "not known from the scan"
    detected = _when(min((f.created_at for f in real), default=now))
    table(
        [
            ["First observed", first],
            ["Detected by Kavach", detected],
        ],
        [CONTENT_WIDTH * 0.35, CONTENT_WIDTH * 0.65],
    )

    section("5. Description")
    para(verdict.headline)
    para(f"Overall result: {verdict.level.upper()} (risk {verdict.risk_score} out of 100).")
    mechanism = str((rc or {}).get("mechanism") or "").strip()
    if mechanism:
        para(f"How the spam is served: {mechanism}")

    section("6. Evidence")
    if real:
        rows = [["Finding", "Severity", "Summary", "URL"]]
        for f in real[:MAX_EVIDENCE_ROWS]:
            rows.append([f.kind, str(f.severity), f.summary, f.url or "-"])
        table(
            rows,
            [CONTENT_WIDTH * 0.18, CONTENT_WIDTH * 0.10, CONTENT_WIDTH * 0.42, CONTENT_WIDTH * 0.30],
            header=True,
        )
        if len(real) > MAX_EVIDENCE_ROWS:
            para(f"{len(real) - MAX_EVIDENCE_ROWS} more findings are listed in the HTML report.")
    else:
        para("No findings were recorded.")
    shots = _screenshots(real, evidence_dir)
    if shots:
        para("Screenshots (up to three shown):")
        for path, caption in shots:
            flow = _image_flow(path, caption, st)
            if flow:
                body.extend(flow)

    section("7. Indicators of compromise")
    spam, dests = _indicators(real)
    campaigns = (rc or {}).get("campaigns") or ((rc or {}).get("forensics") or {}).get("campaigns") or []
    campaign_lines = [
        ", ".join(f"{k}={v}" for k, v in item.items()) for item in campaigns if isinstance(item, dict)
    ]
    table(
        [
            ["Spam or outbound domains", ", ".join(spam) or "none recorded"],
            ["Redirect destinations", ", ".join(dests) or "none recorded"],
            ["Affiliate or campaign IDs", "; ".join(campaign_lines) or "none recorded"],
        ],
        [CONTENT_WIDTH * 0.35, CONTENT_WIDTH * 0.65],
    )

    section("8. Likely root cause and where to look")
    if rc:
        entry = rc.get("entry") or []
        top = entry[0] if entry and isinstance(entry[0], dict) else {}
        if top:
            para(
                f"Most likely way in: {top.get('vector', 'unknown')} (confidence: {top.get('confidence', 'unknown')})."
            )
            if top.get("detail"):
                para(str(top["detail"]))
        locations = _as_list(rc.get("malware_location"))
        if locations:
            para("Where to look first:")
            for loc in locations[:6]:
                para(f"\u2022 {loc}")
        if not top and not locations:
            para(
                "The root-cause analysis did not name a likely way in. The site's own server logs are needed."
            )
    else:
        para(
            "No root-cause analysis was run for this site. The site's own server logs are needed to confirm the way in."
        )

    section("9. Remediation steps")
    steps = _as_list((rc or {}).get("checklist")) or [
        "Back up the site files and database before changing anything, so the evidence is kept.",
        "Change every password and access key: hosting panel, FTP or SSH, CMS admin and database.",
        "Update the CMS, plugins, themes and server software; remove the ones you do not use.",
        "Search the files for the spam terms and for unknown PHP or JavaScript files; restore clean copies from a known-good backup.",
        "Check for new admin users and scheduled tasks (cron jobs) and remove anything you did not create.",
        "Ask your hosting provider to check the server for other sites hacked the same way.",
        "After cleaning up, ask Kavach to re-scan the site and ask search engines to re-index it.",
    ]
    for i, step in enumerate(steps[:12], start=1):
        para(f"{i}. {step}")

    section("10. Status and re-scan note")
    para("Status: DRAFT. This report has not been submitted to CERT-In.")
    para(
        "Re-scan: run Kavach again after the clean-up. The site should show no spam, cloaking or redirect in any of the three visitor views."
    )

    if en_text.strip():
        section("Annex A. Plain-English report")
        for block in en_text.strip()[:MAX_NARRATIVE_CHARS].split("\n"):
            if block.strip():
                para(block.strip())

    section("Annex B. Telugu report")
    font = telugu_font_name()
    if te_text.strip() and font:
        te_style = ParagraphStyle("kTe", parent=st["p"], fontName=font, fontSize=10, leading=15)
        for block in te_text.strip()[:MAX_NARRATIVE_CHARS].split("\n"):
            if block.strip():
                body.append(Paragraph(_p(block.strip()), te_style))
    else:
        para(TELUGU_NOTE)
    return body


def build_certin_pdf(
    path: Path | str,
    site: str,
    verdict: Verdict,
    findings: list[Finding],
    en_text: str,
    te_text: str,
    evidence_dir: Path | str,
) -> Path:
    """Write the CERT-In incident-format draft PDF to `path` and return the path."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    body, bold = _register_fonts()
    st = _styles(body, bold)
    _NumberedCanvas.footer_text = f"Kavach CERT-In draft for {site or 'the site'} \u2014 not submitted"
    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=20 * mm,
        title=TITLE,
        author="Kavach",
        subject="Draft CERT-In incident report",
    )
    story = _story(site, verdict, findings, en_text, te_text, Path(evidence_dir), st)
    doc.build(story, canvasmaker=partial(_NumberedCanvas))
    return out
