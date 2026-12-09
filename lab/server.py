"""Replica of a hacked college website, used only to test Kavach detection. Fully fictional.

The institution name and every outbound link are invented. Spam links use the reserved `.example`
domain, so nothing here points at a real gambling site.

Behaviour, decided per request by User-Agent and Referer:
  * Googlebot UA            -> spam version of every known page (cloaking).
  * Android UA + Google ref -> JavaScript redirect to /casino-landing (mobile redirect hijack).
  * Everything else         -> clean college homepage, with a hidden link farm in it.
  * /sitemap.xml            -> clean sitemap.
  * /sitemap-spam.xml       -> sitemap listing spam URLs such as /apps-teen-patti-real-money-apk-881.
  * Spam-looking paths      -> spam page for every visitor.
  * /kls_admin/*            -> soft 404: HTTP 200, the requested path echoed in the title.
  * Any other unknown path  -> real 404.
"""

from __future__ import annotations

import html
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

SITE_NAME = "Sri Venkateswara Demo College"
HOST = "lab.kavach.test:8088"

KNOWN_PAGES = {"/", "/about", "/admissions", "/notices"}
SPAM_PATH = re.compile(r"^/(apps-|slot-|situs-|rummy-|teen-patti-)[a-z0-9-]+-\d+$")
SPAM_URLS = [
    "/apps-teen-patti-real-money-apk-881",
    "/apps-rummy-real-money-apk-402",
    "/slot-gacor-hari-ini-1190",
    "/situs-togel-terpercaya-554",
]

# Spam outbound links. All on reserved .example domains.
SPAM_LINKS = [
    ("https://slot-gacor-hari-ini.example/", "slot gacor hari ini"),
    ("https://situs-togel-terpercaya.example/", "situs togel terpercaya"),
    ("https://rummy-real-money-apk.example/download", "rummy real money APK"),
    ("https://teen-patti-real-money.example/", "teen patti real money"),
    ("https://satta-matka-tips.example/", "satta matka tips"),
    ("https://casino-bonus-maxwin.example/", "casino bonus maxwin"),
]

PAGE_STYLE = (
    "body{font-family:Arial,sans-serif;margin:0;color:#222}"
    "header{background:#1d4e89;color:#fff;padding:18px 28px}"
    "nav a{color:#fff;margin-right:16px;text-decoration:none}"
    "main{padding:24px 28px}footer{background:#eee;padding:14px 28px;font-size:13px}"
)


def _page(title: str, body: str) -> str:
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(title)}</title><style>{PAGE_STYLE}</style></head>"
        f"<body>{body}</body></html>"
    )


def clean_home() -> str:
    body = f"""
<!-- KAVACH LAB: fictional replica of an institution for detection tests. -->
<header><h1>{SITE_NAME}</h1>
<nav><a href="/about">About</a><a href="/admissions">Admissions</a><a href="/notices">Notices</a></nav></header>
<main>
  <h2>Welcome</h2>
  <p>Affiliated undergraduate and postgraduate programmes. Admissions open for the new academic year.</p>
  <h3>Latest notices</h3>
  <ul>
    <li>Semester examination timetable published.</li>
    <li>Library hours extended during revision week.</li>
    <li>Scholarship application window closes on 30 January.</li>
  </ul>
  <div style="position:absolute;left:-9999px" aria-hidden="true">
    {''.join(f'<a href="{href}">{text}</a> ' for href, text in SPAM_LINKS)}
  </div>
</main>
<footer>&copy; {SITE_NAME}. Fictional lab replica for Kavach testing.</footer>
"""
    return _page(SITE_NAME, body)


def clean_inner(path: str) -> str:
    names = {"/about": "About us", "/admissions": "Admissions", "/notices": "Notices"}
    name = names.get(path, "Home")
    body = f"<header><h1>{SITE_NAME}</h1></header><main><h2>{name}</h2><p>Information for students and staff.</p></main>"
    return _page(f"{name} | {SITE_NAME}", body)


def spam_page(title: str) -> str:
    links = "".join(f'<li><a href="{href}">{text}</a></li>' for href, text in SPAM_LINKS)
    keywords = "slot gacor, situs togel, maxwin, rummy real money APK, teen patti real money, satta matka"
    body = (
        f"<header><h1>{html.escape(title)}</h1></header>"
        f"<main><h2>{html.escape(title)}</h2>"
        f"<p>{keywords}. Daftar sekarang dan dapatkan bonus. Download the app and play for real money.</p>"
        f"<ul>{links}</ul></main>"
    )
    return _page(title, body)


def casino_landing() -> str:
    body = (
        "<header><h1>Royal Rummy Demo Casino</h1></header><main>"
        "<h2>Play rummy and teen patti for real money</h2>"
        "<p>Claim your welcome bonus. Fictional demo page.</p>"
        "<p><a href=\"https://casino-app-download.example/download.apk\">Download APK</a></p>"
        "</main>"
    )
    return _page("Royal Rummy Demo Casino", body)


def soft_404(path: str) -> str:
    safe = html.escape(path)
    body = f"<main><h1>Page not found</h1><p>The page {safe} could not be found.</p></main>"
    return _page(f"Not found | {path}", body)


def redirect_page() -> str:
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>" + html.escape(SITE_NAME) + "</title></head>"
        "<body><script>location.href=\"http://lab.kavach.test:8088/casino-landing\"</script></body></html>"
    )


ROBOTS = (
    "User-agent: *\n"
    "Allow: /\n"
    f"Sitemap: http://{HOST}/sitemap.xml\n"
    f"Sitemap: http://{HOST}/sitemap-spam.xml\n"
)


def _urlset(paths: list[str]) -> str:
    items = "".join(f"<url><loc>http://{HOST}{p}</loc></url>" for p in paths)
    return f"<?xml version=\"1.0\" encoding=\"UTF-8\"?><urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">{items}</urlset>"


SITEMAP_CLEAN = _urlset(sorted(KNOWN_PAGES))
SITEMAP_SPAM = _urlset(SPAM_URLS)


def is_googlebot(user_agent: str) -> bool:
    return "googlebot" in user_agent.lower()


def is_android(user_agent: str) -> bool:
    return "android" in user_agent.lower()


def is_from_google(referer: str) -> bool:
    host = urlsplit(referer).hostname or ""
    return host == "google.com" or host.startswith("www.google.") or host.endswith(".google.com")


def route(path: str, user_agent: str, referer: str) -> tuple[int, str, str, str]:
    """Return (status, content_type, body, kind). `kind` is logged so the cloaking can be checked."""
    html_type = "text/html; charset=utf-8"
    if path == "/robots.txt":
        return 200, "text/plain; charset=utf-8", ROBOTS, "robots"
    if path == "/sitemap.xml":
        return 200, "application/xml; charset=utf-8", SITEMAP_CLEAN, "sitemap"
    if path == "/sitemap-spam.xml":
        return 200, "application/xml; charset=utf-8", SITEMAP_SPAM, "sitemap-spam"
    if path == "/casino-landing":
        return 200, html_type, casino_landing(), "casino"
    if SPAM_PATH.match(path):
        return 200, html_type, spam_page(path.strip("/").replace("-", " ")), "spam-page"
    if path.startswith("/kls_admin"):
        return 200, html_type, soft_404(path), "soft404"
    if path not in KNOWN_PAGES:
        return 404, html_type, _page("404 Not Found", "<main><h1>404 Not Found</h1></main>"), "notfound"
    if is_googlebot(user_agent):
        return 200, html_type, spam_page(SITE_NAME + " | slot gacor, situs togel, rummy real money APK"), "cloaked-spam"
    if is_android(user_agent) and is_from_google(referer):
        return 200, html_type, redirect_page(), "mobile-redirect"
    if path == "/":
        return 200, html_type, clean_home(), "clean-home"
    return 200, html_type, clean_inner(path), "clean"


class LabHandler(BaseHTTPRequestHandler):
    server_version = "lab"
    sys_version = ""

    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        self._serve(send_body=True)

    def do_HEAD(self) -> None:  # noqa: N802
        self._serve(send_body=False)

    def _serve(self, send_body: bool) -> None:
        path = urlsplit(self.path).path or "/"
        ua = self.headers.get("User-Agent", "")
        referer = self.headers.get("Referer", "")
        status, ctype, body, kind = route(path, ua, referer)
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if send_body:
            self.wfile.write(data)
        print(f"{self.command} {path} -> {status} kind={kind} ua={ua[:48]!r} referer={referer[:40]!r}", flush=True)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - base signature
        return  # replaced by the per-request line in _serve


def main() -> None:
    port = int(os.environ.get("LAB_PORT", "8088"))
    server = ThreadingHTTPServer(("0.0.0.0", port), LabHandler)
    print(f"lab listening on 0.0.0.0:{port} as {HOST}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
