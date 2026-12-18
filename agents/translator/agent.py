"""Translator: score the scan, write the plain-English report, translate it to Telugu and build the
report files. Input is a JSON string {"target", "scan_id", "findings": [Finding dicts]}."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from agents.core import BaseAgent, Emitter, Finding, LLMError, Verdict

from .certin import build_evidence_pack, report_dir
from .fallback import fallback_report
from .prompts import english_prompt
from .render import render_report
from .risk import risk_score
from .telugu import llm_translate, sarvam_translate

SCAN_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def parse_payload(raw: str, default_scan_id: str) -> tuple[str, str, list[Finding]]:
    try:
        payload: Any = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"translator input must be JSON: {e}") from e
    if not isinstance(payload, dict):
        raise ValueError("translator input must be a JSON object")
    site = str(payload.get("target") or "")
    scan_id = str(payload.get("scan_id") or default_scan_id)
    if not SCAN_ID_RE.fullmatch(scan_id):
        raise ValueError(f"unsafe scan_id: {scan_id!r}")
    findings = [Finding.model_validate(f) for f in payload.get("findings") or []]
    return site, scan_id, findings


def _lines(text: str) -> list[str]:
    """Pieces of about one line each, so streamed text reads naturally."""
    return [p for p in re.split(r"(?<=\n)", text) if p]


class TranslatorAgent(BaseAgent):
    name = "translator"

    async def run(self, target: str, emit: Emitter) -> list[Finding]:
        site, scan_id, findings = parse_payload(target, emit.scan_id)
        verdict = risk_score(site, findings)
        await self.step(
            emit,
            f"Verdict: {verdict.level.upper()} (risk {verdict.risk_score} out of 100)",
            level=verdict.level,
            risk_score=verdict.risk_score,
        )

        en_text = await self._write_english(site, verdict, findings, emit)
        te_text = await self._translate_telugu(en_text, emit)

        folder = report_dir(self.settings, scan_id)
        evidence_dir = self.settings.evidence_dir
        await self.step(emit, "Building the HTML report")
        html_path = folder / "report.html"
        html_path.write_text(
            render_report(site, verdict, findings, en_text, te_text, evidence_dir=evidence_dir),
            encoding="utf-8",
        )
        evidence = [str(html_path)]

        pdf_path = await self._make_pdf(site, verdict, findings, en_text, te_text, folder, emit)
        if pdf_path is not None:
            evidence.append(str(pdf_path))

        await self.step(emit, "Packing the CERT-In evidence bundle (a draft email, not sent)")
        try:
            zip_path = await asyncio.to_thread(
                build_evidence_pack, scan_id, site, verdict, findings, settings=self.settings
            )
            evidence.append(str(zip_path))
        except Exception as e:  # noqa: BLE001 - the report itself is still useful without the bundle
            await self.step(emit, f"Evidence bundle failed ({type(e).__name__}); the report files are still saved")

        report = Finding(
            agent=self.name,
            kind="report",
            severity=verdict.risk_score,
            summary=verdict.headline,
            evidence=evidence,
            url=site or None,
            data={"en": en_text, "te": te_text, "verdict": verdict.model_dump(mode="json")},
        )
        await emit.emit("verdict", verdict.headline, **verdict.model_dump(mode="json"))
        return [report]

    async def _write_english(self, site: str, verdict: Verdict, findings: list[Finding], emit: Emitter) -> str:
        await self.step(emit, "Writing the report in plain English for the site administrator")
        system, user = english_prompt(site, verdict, findings)
        chunks: list[str] = []
        try:
            async for piece in self.llm.stream(system, user, tier="strong", purpose="translator-report", emit=emit):
                chunks.append(piece)
                await emit.emit("report_chunk", text=piece)
            if not "".join(chunks).strip():
                raise LLMError("model returned no text")
        except Exception as e:  # noqa: BLE001 - any model failure falls back to the template
            await self.step(emit, f"Model report unavailable ({type(e).__name__}); using the standard template")
            partial = "".join(chunks)
            if partial.strip():
                await emit.emit("report_chunk", text="\n\n")
                chunks.append("\n\n")
            for piece in _lines(fallback_report(site, verdict, findings)):
                chunks.append(piece)
                await emit.emit("report_chunk", text=piece)
        return "".join(chunks)

    async def _translate_telugu(self, en_text: str, emit: Emitter) -> str:
        key = self.settings.sarvam_api_key
        if key:
            await self.step(emit, "Translating the report to Telugu with Sarvam")
            try:
                return await sarvam_translate(en_text, key, timeout_s=self.settings.http_timeout_s)
            except Exception as e:  # noqa: BLE001 - try the model next
                await self.step(emit, f"Sarvam translation failed ({type(e).__name__}); trying the model")
        await self.step(emit, "Translating the report to Telugu with the model")
        try:
            return await llm_translate(self.llm, en_text, emit=emit)
        except Exception as e:  # noqa: BLE001 - the English report still stands
            await self.step(emit, f"Telugu translation unavailable ({type(e).__name__}); the report is in English only")
            return ""

    async def _make_pdf(
        self,
        site: str,
        verdict: Verdict,
        findings: list[Finding],
        en_text: str,
        te_text: str,
        folder: Path,
        emit: Emitter,
    ) -> Path | None:
        try:
            import weasyprint
        except ImportError:
            await self.step(emit, "PDF skipped: WeasyPrint not installed")
            return None
        except OSError as e:  # installed, but its native libraries (Pango/Cairo) are missing
            await self.step(emit, f"PDF skipped: WeasyPrint cannot load its native libraries ({e})")
            return None

        # The PDF runs without the API, so screenshot links must point at files on disk.
        html = render_report(
            site,
            verdict,
            findings,
            en_text,
            te_text,
            evidence_dir=self.settings.evidence_dir,
            img_prefix=self.settings.evidence_dir.as_uri() + "/",
        )
        pdf_path = folder / "report.pdf"
        try:
            await asyncio.to_thread(_write_pdf, weasyprint, html, folder, pdf_path)
        except Exception as e:  # noqa: BLE001 - the HTML report is still saved
            await self.step(emit, f"PDF skipped: WeasyPrint failed ({type(e).__name__})")
            return None
        await self.step(emit, "PDF report saved")
        return pdf_path


def _write_pdf(weasyprint: Any, html: str, base_dir: Path, out: Path) -> None:
    weasyprint.HTML(string=html, base_url=str(base_dir)).write_pdf(str(out))

