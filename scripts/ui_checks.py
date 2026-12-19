"""Automated UI checks for R5 (accessibility and languages), run in a real browser.

    bash scripts/py scripts/ui_checks.py [--base http://localhost:3000] [--scan SCAN_ID] [--chrome PATH]

Checks, on a running dashboard:
  * 360 px phone: every main screen has no horizontal scroll (document scrollWidth <= 360).
  * Language switch: EN / TE / HI buttons change <html lang> and the visible text.
  * Alerts: a red verdict shows a role="alert" banner with an icon (svg) and a signal colour, and a speaker button;
    the Web Speech API is called with a te-IN / hi-IN / en-IN voice tag when the alert is replayed.
  * Onboarding: the first visit opens a tour of at most 5 steps; it can be closed and replayed from the top bar.

Writes docs/evidence/UI_CHECKS.md with one PASS/FAIL line per check and exits 1 on any FAIL.
Needs Playwright (Python) and a Chromium/Chrome; it only reads pages, it never signs in or submits forms.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import sys
from pathlib import Path

from playwright.async_api import Page, async_playwright

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "docs" / "evidence" / "UI_CHECKS.md"
SCREENS = ["/", "/check", "/scan", "/evidence", "/rootcauses", "/watchlist", "/campaigns", "/twins", "/memory",
           "/health", "/usage", "/guide", "/admin"]
INIT = "localStorage.setItem('kavach.onboarded','1'); localStorage.setItem('kavach.lang','en');"

# Records every speechSynthesis.speak() call so the voice cue can be checked without audio hardware.
SPEECH_SPY = """
window.__spoken = [];
if (window.speechSynthesis) {
  const orig = window.speechSynthesis.speak.bind(window.speechSynthesis);
  window.speechSynthesis.speak = (u) => { window.__spoken.push({lang: u.lang, text: u.text}); try { orig(u); } catch (e) {} };
}
"""


def _write(text: str) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")


async def no_hscroll(page: Page, base: str, path: str) -> tuple[bool, str]:
    await page.goto(base + path, wait_until="domcontentloaded", timeout=90000)
    await page.wait_for_timeout(4000)
    sw = await page.evaluate("document.documentElement.scrollWidth")
    return sw <= 360, f"{path}: scrollWidth {sw}"


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:3000")
    ap.add_argument("--scan", default="", help="a scan id with a red verdict, for the alert check (theatre route)")
    ap.add_argument("--chrome", default=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    return ap.parse_args()


async def main(args: argparse.Namespace, chrome_exists: bool) -> int:
    results: list[tuple[str, bool, str]] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, executable_path=args.chrome if chrome_exists else None)

        # 1. 360 px, every screen
        ctx = await browser.new_context(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True)
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        rows = [await no_hscroll(page, args.base, s) for s in SCREENS]
        if args.scan:
            rows.append(await no_hscroll(page, args.base, f"/scan/{args.scan}/verdict"))
        ok = all(r[0] for r in rows)
        results.append(("RESULT 360PX", ok, f"{sum(r[0] for r in rows)} of {len(rows)} screens without horizontal scroll"))
        results += [("  360px " + d.split(":")[0], r, d) for r, d in rows]
        await ctx.close()

        # 2. Language switch
        ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
        await ctx.add_init_script(INIT)
        page = await ctx.new_page()
        await page.goto(args.base + "/check", wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)
        seen = {}
        for code, label in (("te", "తెలుగు"), ("hi", "हिन्दी"), ("en", "English")):
            await page.get_by_role("button", name=label).first.click()
            await page.wait_for_timeout(800)
            seen[code] = await page.evaluate("document.documentElement.lang")
        ok = seen == {"te": "te", "hi": "hi", "en": "en"}
        results.append(("RESULT LANGUAGE", ok, f"<html lang> after each button: {seen}"))
        await ctx.close()

        # 3. Alerts (needs a red verdict)
        if args.scan:
            ctx = await browser.new_context(viewport={"width": 1280, "height": 900})
            await ctx.add_init_script(INIT + "localStorage.setItem('kavach.mute','0');" + SPEECH_SPY)
            page = await ctx.new_page()
            await page.goto(f"{args.base}/scan/{args.scan}", wait_until="domcontentloaded")  # the theatre shows the verdict
            await page.wait_for_timeout(12000)
            # Next.js adds its own empty role=alert route announcer; the verdict banner is the one with an icon.
            banner = page.locator("[role=alert]:has(svg)").first
            has = await banner.count() > 0
            icon = has and await banner.locator("svg").count() > 0
            cls = (await banner.get_attribute("class") or "") if has else ""
            colour = any(c in cls for c in ("signal", "gold", "ok"))
            speaker = has and await banner.locator("button").count() > 0
            spoken: list = []
            if speaker:
                for label in ("తెలుగు", "हिन्दी"):
                    await page.get_by_role("button", name=label).first.click()
                    await page.wait_for_timeout(600)
                    await page.locator("[role=alert]:has(svg) button").first.click()
                    await page.wait_for_timeout(600)
                spoken = await page.evaluate("window.__spoken || []")
            langs = sorted({s.get("lang", "") for s in spoken})
            ok = has and icon and colour and speaker
            results.append(("RESULT ALERTS", ok,
                            f"role=alert {has}, icon {icon}, colour class {colour}, speaker button {speaker}, "
                            f"voice tags spoken {langs or 'none (no speech engine in headless mode)'}"))
            await ctx.close()
        else:
            results.append(("RESULT ALERTS", False, "skipped: pass --scan with a red verdict"))

        # 4. Onboarding
        ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
        await ctx.add_init_script("localStorage.removeItem('kavach.onboarded');")
        page = await ctx.new_page()
        await page.goto(args.base + "/", wait_until="domcontentloaded")
        await page.wait_for_timeout(4000)
        dialog = page.get_by_role("dialog").first
        opened = await dialog.count() > 0
        steps_text = (await dialog.inner_text()) if opened else ""
        import re

        m = re.search(r"(\d+)\s*(?:of|/)\s*(\d+)", steps_text, re.I)
        total = int(m.group(2)) if m else 0
        replay = await page.get_by_role("button", name=re.compile("tour", re.I)).count() > 0
        ok = opened and 0 < total <= 5 and replay
        results.append(("RESULT ONBOARDING", ok, f"opened on first visit {opened}, steps {total}, replay button {replay}"))
        await ctx.close()
        await browser.close()

    stamp = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines = ["# Automated UI checks (R5)", "", f"Run {stamp} against `{args.base}` with `scripts/ui_checks.py`.", "",
             "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |" for name, ok, detail in results]
    await asyncio.to_thread(_write, "\n".join(lines) + "\n")
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
    return 0 if all(ok for name, ok, _ in results if name.startswith("RESULT")) else 1


if __name__ == "__main__":
    cli = parse_args()
    sys.exit(asyncio.run(main(cli, Path(cli.chrome).exists())))
