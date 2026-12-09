"""Passive CMS and server fingerprint. One homepage GET, plus at most one version file."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from tools.http import fetch
from tools.models import Fingerprint

_ASSET_SIGNALS: list[tuple[str, re.Pattern[str], str]] = [
    ("wordpress", re.compile(r"/wp-content/|/wp-includes/", re.I), "wp-content or wp-includes asset path"),
    ("joomla", re.compile(r"/media/jui/|/media/system/|/components/com_", re.I), "joomla media asset path"),
    ("drupal", re.compile(r"/sites/default/|drupal\.settings|/core/misc/drupal", re.I), "drupal asset path"),
]
_KNOWN_CMS = ("wordpress", "joomla", "drupal", "laravel")
_VERSION_FILES: dict[str, tuple[str, re.Pattern[str]]] = {
    "wordpress": ("/readme.html", re.compile(r"Version\s+(\d+(?:\.\d+)+)", re.I)),
    "joomla": ("/CHANGELOG.txt", re.compile(r"Joomla!?\s+(\d+(?:\.\d+)+)", re.I)),
    "drupal": ("/CHANGELOG.txt", re.compile(r"Drupal\s+(\d+(?:\.\d+)+)", re.I)),
}
# Only core assets carry the CMS's own version; plugin/theme assets carry their own numbers.
_CORE_VER_PARAM: dict[str, re.Pattern[str]] = {
    "wordpress": re.compile(r"/wp-includes/[^\"'\s?]+\?ver=(\d+(?:\.\d+)+)", re.I),
}
# Highest plausible major version per CMS; anything above is a misread (e.g. a plugin version).
_MAX_MAJOR = {"wordpress": 9, "joomla": 7, "drupal": 13}


def _plausible(cms: str | None, version: str | None) -> bool:
    if not cms or not version:
        return False
    try:
        major = int(version.split(".")[0])
    except ValueError:
        return False
    return 1 <= major <= _MAX_MAJOR.get(cms, 99)


_NUMBER = re.compile(r"(\d+(?:\.\d+)+)")


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _generator(html: str) -> str | None:
    for node in HTMLParser(html).css("meta"):
        if (node.attributes.get("name") or "").lower() == "generator":
            return (node.attributes.get("content") or "").strip() or None
    return None


async def fingerprint(url: str) -> Fingerprint:
    """Server, CMS and version hints from the homepage and, if needed, one readme/changelog file."""
    fp = Fingerprint(url=url)
    res = await fetch(url, "desktop")
    headers = res.headers
    fp.server = headers.get("server")
    fp.powered_by = headers.get("x-powered-by")
    if fp.server:
        fp.signals.append(f"server header: {fp.server}")
    if fp.powered_by:
        fp.signals.append(f"x-powered-by header: {fp.powered_by}")
    if res.error:
        fp.signals.append(f"fetch error: {res.error}")
        return fp

    html = res.html
    fp.generator = _generator(html) if html else None
    if fp.generator:
        fp.signals.append(f"meta generator: {fp.generator}")
        lowered = fp.generator.lower()
        for cms in _KNOWN_CMS:
            if cms in lowered:
                fp.cms = cms
                version = _NUMBER.search(fp.generator)
                fp.cms_version = version.group(1) if version and _plausible(cms, version.group(1)) else None
                break

    if fp.cms is None and html:
        for cms, pattern, label in _ASSET_SIGNALS:
            if pattern.search(html):
                fp.cms = cms
                fp.signals.append(label)
                break
    if fp.cms is None and "laravel_session" in headers.get("set-cookie", "").lower():
        fp.cms = "laravel"
        fp.signals.append("laravel_session cookie")

    if fp.cms and fp.cms_version is None:
        core = _CORE_VER_PARAM.get(fp.cms)
        if html and core is not None:
            from collections import Counter

            # Bundled third-party libraries (jQuery, polyfills) inside wp-includes carry their own versions.
            votes = Counter(
                m.group(1) for m in core.finditer(html)
                if not re.search(r"/js/(jquery|dist/vendor|underscore|backbone|tinymce|plupload|mediaelement)",
                                 m.group(0), re.I)
                and _plausible(fp.cms, m.group(1))
            )
            if votes:
                fp.cms_version = votes.most_common(1)[0][0]
                fp.signals.append(f"core asset version parameter: {fp.cms_version} ({votes[fp.cms_version]} assets)")
        if fp.cms_version is None and fp.cms in _VERSION_FILES:
            path, pattern = _VERSION_FILES[fp.cms]
            probe = await fetch(_origin(res.final_url or url) + path, "desktop")
            if probe.status == 200 and probe.html:
                match = pattern.search(probe.html)
                if match and _plausible(fp.cms, match.group(1)):
                    fp.cms_version = match.group(1)
                    fp.signals.append(f"version from {path}")
    return fp
