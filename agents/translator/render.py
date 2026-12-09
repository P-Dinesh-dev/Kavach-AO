"""Render the report HTML (Jinja2). The same template feeds the web report and, when WeasyPrint
is installed, the PDF; they differ only in where screenshot links point."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader

from agents.core import Finding, Verdict

from .certin import evidence_relpath
from .fallback import HEADINGS

TEMPLATE_DIR = Path(__file__).parent / "templates"
API_EVIDENCE_PREFIX = "/api/evidence/"

_env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=True)


def parse_sections(text: str) -> list[tuple[str, str]]:
    """Split a report into (heading, body) pairs using HEADINGS. Text before the first heading
    keeps an empty heading. If no heading is found, the whole text is one section."""
    known = {h.lower(): h for h in HEADINGS}
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        key = re.sub(r"[^a-z ]", "", line.lower()).strip()
        if key in known:
            sections.append((known[key], []))
        else:
            sections[-1][1].append(line)
    return [(title, "\n".join(body).strip()) for title, body in sections if title or "\n".join(body).strip()]


def _evidence_split(items: list[str], evidence_dir: Path, prefix: str) -> tuple[list[str], list[str]]:
    images: list[str] = []
    texts: list[str] = []
    for item in items:
        rel = evidence_relpath(item, evidence_dir)
        if rel is None:
            texts.append(item)  # redirect chains, URLs, and anything that is not a screenshot
        else:
            images.append(prefix + quote(rel, safe="/"))
    return images, texts


def render_report(
    site: str,
    verdict: Verdict,
    findings: list[Finding],
    en_text: str,
    te_text: str,
    *,
    evidence_dir: Path,
    img_prefix: str = API_EVIDENCE_PREFIX,
) -> str:
    rows = []
    for f in findings:
        if f.kind == "report":
            continue
        images, texts = _evidence_split(f.evidence, evidence_dir, img_prefix)
        rows.append(
            {
                "agent": f.agent,
                "kind": f.kind,
                "severity": f.severity,
                "summary": f.summary,
                "url": f.url or "",
                "images": images,
                "texts": texts,
            }
        )
    template = _env.get_template("report.html.j2")
    return template.render(
        kavach_name="Kavach",
        site=site,
        verdict=verdict.model_dump(mode="json"),
        checked_on=datetime.now(UTC).strftime("%d %B %Y, %H:%M UTC"),
        en_sections=parse_sections(en_text),
        te_text=te_text,
        rows=rows,
    )
