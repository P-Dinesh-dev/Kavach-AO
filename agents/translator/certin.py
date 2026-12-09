"""CERT-In evidence pack: a zip with the report, screenshots, findings and a DRAFT email.

Nothing is sent. The email is written to a file for the site administrator to review and send.
"""

from __future__ import annotations

import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote

from agents.core import Finding, Settings, Verdict, get_settings

CERT_IN_EMAIL = "incident@cert-in.org.in"
IMAGE_RE = re.compile(r"\.(png|jpe?g|webp)$", re.IGNORECASE)
SCAN_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_NOT_OBSERVED = frozenset({"clean", "retry_later", "report", "suspect_url"})
_SRC_RE = re.compile(r'/api/evidence/[^"\'\s<>]+')


def report_dir(settings: Settings, scan_id: str) -> Path:
    """data_dir/reports/<scan_id>, created on demand. Rejects ids that could escape the folder."""
    if not SCAN_ID_RE.fullmatch(scan_id):
        raise ValueError(f"unsafe scan id: {scan_id!r}")
    path = settings.data_dir / "reports" / scan_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def evidence_relpath(item: str, evidence_dir: Path) -> str | None:
    """Path of an image evidence item relative to the evidence dir, or None if it is not an image
    inside that dir. Works for absolute paths and for paths already relative to the evidence dir."""
    if not IMAGE_RE.search(item):
        return None
    base = evidence_dir.resolve()
    p = Path(item)
    try:
        rel = (p if p.is_absolute() else evidence_dir / p).resolve().relative_to(base)
    except (ValueError, OSError):
        return None
    return rel.as_posix()


def _screenshots(findings: list[Finding], evidence_dir: Path) -> list[Path]:
    seen: dict[str, Path] = {}
    for f in findings:
        for item in f.evidence:
            rel = evidence_relpath(item, evidence_dir)
            if rel is None:
                continue
            path = evidence_dir / rel
            if path.is_file():
                seen.setdefault(path.name, path)
    return list(seen.values())


def _offline_html(html: str) -> str:
    """Point screenshot links at the screenshots/ folder inside the zip."""
    return _SRC_RE.sub(lambda m: "screenshots/" + Path(unquote(m.group(0)[len("/api/evidence/"):])).name, html)


def draft_email(
    target: str,
    verdict: Verdict,
    findings: list[Finding],
    *,
    checked_on: str,
    zip_name: str,
    has_pdf: bool,
    shot_names: list[str],
) -> str:
    urls = sorted({target, *(f.url for f in findings if f.url)})
    observed = [f for f in findings if f.kind not in _NOT_OBSERVED]
    evidence = ["report.html (full report, English and Telugu)"]
    if has_pdf:
        evidence.append("report.pdf (the same report as PDF)")
    evidence.append("findings.json (every finding with its details)")
    evidence += [f"screenshots/{name}" for name in shot_names]

    out = [
        f"To: {CERT_IN_EMAIL}",
        f"Subject: [DRAFT - NOT SENT] Gambling or scam content found on website {target}",
        "",
        "DRAFT prepared by Kavach. Review it, add your name and contact details, and send it yourself.",
        f"Evidence pack: {zip_name}",
        "",
        "Dear CERT-In incident response team,",
        "",
        f"We look after the website {target}. An automated check on {checked_on} found signs that "
        "the site has been compromised. The details and the evidence are listed below.",
        "",
        "Affected URLs:",
        *(f"  - {u}" for u in urls),
        "",
        f"Date checked: {checked_on}",
        f"Overall result: {verdict.level.upper()} (risk {verdict.risk_score} out of 100)",
        "",
        "Observed behaviour:",
        *([f"  - [{f.kind}] {f.summary}" for f in observed] or ["  - No compromise was confirmed by the checks."]),
        "",
        "Evidence in the attached pack:",
        *(f"  - {e}" for e in evidence),
        "",
        "Please advise on the next steps for this site.",
        "",
        "Regards,",
        "[Name]",
        "[Department and office]",
        "[Phone and email]",
        "",
    ]
    return "\n".join(out)


def build_evidence_pack(
    scan_id: str,
    target: str,
    verdict: Verdict,
    findings: list[Finding],
    *,
    settings: Settings | None = None,
) -> Path:
    """Write data_dir/reports/<scan_id>/kavach-evidence-<scan_id>.zip and return its path."""
    settings = settings or get_settings()
    folder = report_dir(settings, scan_id)
    checked_on = datetime.now(UTC).strftime("%d %B %Y, %H:%M UTC")
    zip_name = f"kavach-evidence-{scan_id}.zip"
    zip_path = folder / zip_name

    html_path = folder / "report.html"
    pdf_path = folder / "report.pdf"
    shots = _screenshots(findings, settings.evidence_dir)
    has_pdf = pdf_path.is_file()
    email = draft_email(
        target,
        verdict,
        findings,
        checked_on=checked_on,
        zip_name=zip_name,
        has_pdf=has_pdf,
        shot_names=[s.name for s in shots],
    )
    payload = {
        "scan_id": scan_id,
        "target": target,
        "verdict": verdict.model_dump(mode="json"),
        "findings": [f.model_dump(mode="json") for f in findings],
    }

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        if html_path.is_file():
            zf.writestr("report.html", _offline_html(html_path.read_text(encoding="utf-8")))
        if has_pdf:
            zf.write(pdf_path, "report.pdf")
        for shot in shots:
            zf.write(shot, f"screenshots/{shot.name}")
        zf.writestr("findings.json", json.dumps(payload, indent=2, ensure_ascii=False))
        zf.writestr("email.txt", email)
    return zip_path
