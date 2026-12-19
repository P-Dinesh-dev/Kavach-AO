"""Build the submission documentation PDF from docs/PROJECT_REPORT.md.

    bash scripts/py scripts/build_docs_pdf.py [--out submission/HWA26-9NWF_docs.pdf] [--chrome PATH]

Markdown -> HTML (tables, code, the architecture Mermaid diagram rendered in the page, screenshots from
docs/screenshots/) -> A4 PDF printed by headless Chromium, with the team code and page numbers in the footer.
Needs the `markdown` and `playwright` Python packages; the Mermaid script is loaded from a CDN when online
(offline, the ASCII diagram that follows it in the report still prints).
"""

from __future__ import annotations

import argparse
import asyncio
import html
import re
import sys
from pathlib import Path

import markdown
from playwright.async_api import async_playwright

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "docs" / "PROJECT_REPORT.md"
TEAM = "HWA26-9NWF"
MERMAID = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", Arial, sans-serif; color: #141414; font-size: 10.5pt; line-height: 1.5; }
h1 { font-size: 26pt; margin: 0 0 6pt; letter-spacing: -0.5pt; }
h2 { font-size: 16pt; margin: 18pt 0 6pt; padding-top: 6pt; border-top: 2px solid #ff4f1a; break-after: avoid; }
h3 { font-size: 12.5pt; margin: 12pt 0 4pt; break-after: avoid; }
h4 { font-size: 11pt; margin: 10pt 0 3pt; }
p, li { orphans: 3; widows: 3; }
a { color: #c2410c; text-decoration: none; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f2f0ea; padding: 0 3px; border-radius: 3px; }
pre { background: #111; color: #eee; padding: 10pt; border-radius: 6pt; font-size: 8.5pt; overflow-wrap: anywhere;
      white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; color: inherit; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 9pt; break-inside: auto; }
th, td { border: 1px solid #ddd8cc; padding: 4pt 6pt; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
th { background: #141414; color: #f5f4f1; }
tr { break-inside: avoid; }
img { max-width: 100%; border: 1px solid #ddd8cc; border-radius: 6pt; margin: 6pt 0 2pt; break-inside: avoid; }
p:has(> img) { text-align: center; font-size: 9pt; color: #555; break-inside: avoid; }
blockquote { border-left: 3px solid #ff4f1a; margin: 8pt 0; padding: 2pt 10pt; color: #333; background: #faf8f3; }
.mermaid { text-align: center; margin: 8pt 0; break-inside: avoid; }
.cover { height: 250mm; display: flex; flex-direction: column; justify-content: center; break-after: page; }
.cover .tag { color: #ff4f1a; font-weight: 700; letter-spacing: 3pt; font-size: 10pt; }
.cover h1 { font-size: 44pt; margin: 8pt 0; }
.cover .sub { font-size: 15pt; color: #333; max-width: 140mm; }
.cover .meta { margin-top: 24pt; font-size: 11pt; color: #555; }
"""


def to_html(md_text: str) -> str:
    # Mermaid fences become <div class="mermaid"> so the diagram is drawn in the page before printing.
    def mermaid(m: re.Match[str]) -> str:
        return f'\n<div class="mermaid">\n{html.escape(m.group(1))}\n</div>\n'

    md_text = re.sub(r"```mermaid\n(.*?)```", mermaid, md_text, flags=re.S)
    body = markdown.markdown(md_text, extensions=["tables", "fenced_code", "sane_lists", "attr_list"])
    # Relative image paths in the report are relative to docs/.
    body = re.sub(r'src="(?!https?:|file:)([^"]+)"', lambda m: f'src="{(REPO / "docs" / m.group(1)).resolve().as_uri()}"', body)
    cover = (
        '<section class="cover"><div class="tag">HACKWITHADITYA 2026 &middot; PHASE 2 &middot; ' + TEAM + "</div>"
        "<h1>Kavach</h1><div class='sub'>Agents that find hacked Indian government and education websites hiding "
        "gambling spam from their own owners, prove it from three points of view, trace how it happened, and draft "
        "the CERT-In report.</div><div class='meta'>Team code " + TEAM + " &middot; Live dashboard kavach-ao.vercel.app"
        " &middot; Documentation for R1-R5 and NFR with screenshots</div></section>"
    )
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>Kavach - {TEAM}</title><style>{CSS}</style>"
        f"<script src='{MERMAID}'></script></head><body>{cover}{body}"
        "<script>window.mermaidDone=false;try{mermaid.initialize({startOnLoad:false,theme:'neutral'});"
        "mermaid.run({querySelector:'.mermaid'}).then(()=>{window.mermaidDone=true}).catch(()=>{window.mermaidDone=true})}"
        "catch(e){window.mermaidDone=true}</script></body></html>"
    )


async def build(out: Path, chrome: str | None) -> None:
    page_html = to_html(SRC.read_text(encoding="utf-8"))
    tmp = REPO / "docs" / "_report_print.html"
    tmp.write_text(page_html, encoding="utf-8")
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, executable_path=chrome)
            page = await browser.new_page()
            await page.goto(tmp.as_uri(), wait_until="load")
            try:
                await page.wait_for_function("window.mermaidDone === true", timeout=20000)
            except Exception:  # noqa: BLE001 - offline: the ASCII diagram still prints
                pass
            out.parent.mkdir(parents=True, exist_ok=True)
            footer = (
                "<div style='font-size:8px;width:100%;padding:0 16mm;color:#777;display:flex;justify-content:space-between'>"
                f"<span>Kavach &middot; {TEAM}</span><span><span class='pageNumber'></span> / <span class='totalPages'></span></span></div>"
            )
            await page.pdf(path=str(out), format="A4", print_background=True, display_header_footer=True,
                           header_template="<div></div>", footer_template=footer,
                           margin={"top": "18mm", "bottom": "20mm", "left": "16mm", "right": "16mm"})
            await browser.close()
    finally:
        tmp.unlink(missing_ok=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "submission" / f"{TEAM}_docs.pdf")
    ap.add_argument("--chrome", default=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    args = ap.parse_args()
    chrome = args.chrome if Path(args.chrome).exists() else None
    asyncio.run(build(args.out, chrome))
    print(f"wrote {args.out} ({args.out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
