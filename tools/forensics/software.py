"""Software exposure for Pathfinder: what the homepage reveals about its CMS, plugins, theme, server and
libraries, whether those versions are end-of-life, and which known CVEs match.

Passive by design: the homepage HTML and headers we were given, then two free public APIs (endoflife.date and
the NVD 2.0 API). No path is probed and nothing is sent to the site beyond the GET that already happened."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections import Counter
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from tools._util import cache_file, cache_read, cache_write, get_retrying

log = logging.getLogger("kavach.forensics.software")

Kind = Literal["cms", "plugin", "theme", "language", "server", "library"]

EOL_URL = "https://endoflife.date/api/{product}.json"
EOL_TIMEOUT_S = 10.0
EOL_RETRIES = 1
NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
# NVD without an API key allows about 5 requests in any 30 s window; one request every 6.5 s stays under it.
NVD_MIN_GAP_S = 6.5
_NVD_LOCK = asyncio.Lock()
_nvd_last = 0.0


async def _nvd_pace() -> None:
    """Wait until the next NVD request is allowed (process-wide, so parallel scans share the limit)."""
    global _nvd_last
    async with _NVD_LOCK:
        loop = asyncio.get_running_loop()
        wait = _nvd_last + NVD_MIN_GAP_S - loop.time()
        if wait > 0:
            await asyncio.sleep(wait)
        _nvd_last = loop.time()
NVD_TIMEOUT_S = 20.0
NVD_RETRIES = 1
NVD_PAGE_SIZE = 100
CACHE_MAX_AGE_S = 7 * 86400
SUMMARY_MAX = 220
UNCONFIRMED = " (version match not confirmed)"
NOT_TRACKED = "not tracked"
DEFAULT_LIMIT = 5

# Component name (lower case) -> endoflife.date product slug.
EOL_PRODUCTS: dict[str, str] = {
    "wordpress": "wordpress",
    "php": "php",
    "drupal": "drupal",
    "nginx": "nginx",
    "apache": "apache-http-server",
    "joomla": "joomla",
}
# Component name (lower case) -> (vendor, product) for NVD virtualMatchString CPE queries.
CPE_PRODUCTS: dict[str, tuple[str, str]] = {
    "wordpress": ("wordpress", "wordpress"),
    "php": ("php", "php"),
    "drupal": ("drupal", "drupal"),
    "joomla": ("joomla", r"joomla\!"),
    "nginx": ("nginx", "nginx"),
    "apache": ("apache", "http_server"),
    "jquery": ("jquery", "jquery"),
}
# Order in which the limited CVE lookup budget is spent.
LOOKUP_PRIORITY: tuple[Kind, ...] = ("cms", "plugin", "language", "server", "theme", "library")


class Component(BaseModel):
    kind: Kind
    name: str
    version: str | None = None
    evidence: str


class Eol(BaseModel):
    product: str
    cycle: str | None = None
    eol: bool | None = None
    eol_date: str | None = None
    latest: str | None = None
    error: str | None = None


class Cve(BaseModel):
    id: str
    cvss: float | None = None
    severity: str | None = None
    summary: str = ""
    published: str | None = None


class Exposure(BaseModel):
    component: Component
    eol: Eol | None = None
    cves: list[Cve] = Field(default_factory=list)
    max_cvss: float | None = None


class SoftwareReport(BaseModel):
    url: str
    components: list[Component] = Field(default_factory=list)
    exposures: list[Exposure] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------------------------------------------
# Page and header detection (pure)
# ---------------------------------------------------------------------------------------------------------------

_N = r"(\d+(?:\.\d+)*)"
_VER_PARAM = re.compile(r"[?&]ver=(\d+(?:\.\d+)*)", re.I)
_GENERATORS: list[tuple[str, re.Pattern[str]]] = [
    ("wordpress", re.compile(r"WordPress(?:\s+(\d+(?:\.\d+)*))?", re.I)),
    ("joomla", re.compile(r"Joomla!?(?:\s+(\d+(?:\.\d+)*))?", re.I)),
    ("drupal", re.compile(r"Drupal(?:\s+(\d+(?:\.\d+)*))?", re.I)),
]
_ASSET_HINTS: list[tuple[str, re.Pattern[str]]] = [
    ("wordpress", re.compile(r"/wp-content/|/wp-includes/", re.I)),
    ("joomla", re.compile(r"/media/jui/|/media/system/|/components/com_", re.I)),
    ("drupal", re.compile(r"/sites/default/|drupal\.settings|/core/misc/drupal", re.I)),
]
_WP_ASSET = re.compile(r"/wp-content/(plugins|themes)/([A-Za-z0-9._-]+)/[^\"'\s<>]*", re.I)
# Only WordPress core assets carry the core version; bundled libraries carry their own numbers.
_WP_CORE = re.compile(r"/wp-includes/([^\"'\s<>?]+)\?(?:[^\"'\s<>]*&)?ver=(\d+(?:\.\d+)*)", re.I)
_BUNDLED = re.compile(
    r"/(jquery|dist/vendor|underscore|backbone|tinymce|plupload|mediaelement|swfobject|crypto-js)", re.I
)
_JQUERY = re.compile(r"[^\"'\s<>(]*jquery(?:-(\d+(?:\.\d+)+))?(?:\.min)?\.js(?:\?[^\"'\s<>)]*)?", re.I)
_PHP = re.compile(r"\bPHP(?:/(\d+(?:\.\d+)*))?", re.I)
_ASPNET = re.compile(r"ASP\.NET", re.I)
_SERVER = re.compile(r"\s*(Apache|nginx|Microsoft-IIS|LiteSpeed)(?:/(\d+(?:\.\d+)*))?", re.I)


def _header(headers: dict[str, str], name: str) -> str | None:
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return value
    return None


def _generator_text(html: str) -> str | None:
    if not html:
        return None
    for node in HTMLParser(html).css("meta"):
        if (node.attributes.get("name") or "").lower() == "generator":
            return (node.attributes.get("content") or "").strip() or None
    return None


def _cms_component(html: str) -> Component | None:
    generator = _generator_text(html)
    if generator:
        for cms, pattern in _GENERATORS:
            match = pattern.search(generator)
            if match:
                return Component(
                    kind="cms", name=cms, version=match.group(1), evidence=f"meta generator: {generator[:80]}"
                )
    for cms, pattern in _ASSET_HINTS:
        match = pattern.search(html)
        if match:
            return Component(kind="cms", name=cms, version=None, evidence=f"asset path {match.group(0)}")
    return None


def _wp_core_version(html: str) -> tuple[str, str] | None:
    votes: Counter[str] = Counter()
    first: dict[str, str] = {}
    for match in _WP_CORE.finditer(html):
        if _BUNDLED.search(match.group(1)):
            continue
        version = match.group(2)
        votes[version] += 1
        first.setdefault(version, match.group(0))
    if not votes:
        return None
    version = votes.most_common(1)[0][0]
    return version, f"core asset {first[version][:100]}"


def _asset_components(html: str) -> list[Component]:
    out: list[Component] = []
    for match in _WP_ASSET.finditer(html):
        kind: Kind = "plugin" if match.group(1).lower() == "plugins" else "theme"
        version = _VER_PARAM.search(match.group(0))
        out.append(
            Component(
                kind=kind,
                name=match.group(2).lower(),
                version=version.group(1) if version else None,
                evidence=f"asset {match.group(0)[:120]}",
            )
        )
    return out


def _library_components(html: str) -> list[Component]:
    out: list[Component] = []
    for match in _JQUERY.finditer(html):
        version = match.group(1)
        if version is None:
            query = _VER_PARAM.search(match.group(0))
            version = query.group(1) if query else None
        if version:
            out.append(
                Component(
                    kind="library", name="jquery", version=version, evidence=f"asset {match.group(0)[:120]}"
                )
            )
    return out


def _language_components(headers: dict[str, str]) -> list[Component]:
    out: list[Component] = []
    powered = (_header(headers, "x-powered-by") or "").strip()
    aspnet_version = (_header(headers, "x-aspnet-version") or "").strip() or None
    php = _PHP.search(powered)
    if php:
        out.append(
            Component(
                kind="language", name="php", version=php.group(1), evidence=f"x-powered-by: {powered[:80]}"
            )
        )
    if _ASPNET.search(powered) or aspnet_version:
        evidence = (
            f"x-aspnet-version: {aspnet_version}" if aspnet_version else f"x-powered-by: {powered[:80]}"
        )
        out.append(Component(kind="language", name="asp.net", version=aspnet_version, evidence=evidence))
    return out


def _server_components(headers: dict[str, str]) -> list[Component]:
    server = (_header(headers, "server") or "").strip()
    match = _SERVER.match(server)
    if not match:
        return []
    return [
        Component(
            kind="server",
            name=match.group(1).lower(),
            version=match.group(2),
            evidence=f"server header: {server[:80]}",
        )
    ]


def _merge(found: dict[tuple[str, str], Component], comp: Component) -> None:
    """Keep one component per (kind, name); a version seen on any asset beats a versionless first sighting."""
    key = (comp.kind, comp.name)
    previous = found.get(key)
    if previous is None or (previous.version is None and comp.version is not None):
        found[key] = comp


def components_from_page(html: str, headers: dict[str, str]) -> list[Component]:
    """Software named by the homepage HTML and response headers. Makes no requests."""
    html = html or ""
    headers = headers or {}
    found: dict[tuple[str, str], Component] = {}
    cms = _cms_component(html)
    if cms is not None:
        if cms.name == "wordpress" and cms.version is None:
            core = _wp_core_version(html)
            if core is not None:
                cms = Component(kind="cms", name="wordpress", version=core[0], evidence=core[1])
        _merge(found, cms)
    for comp in (
        _asset_components(html)
        + _library_components(html)
        + _language_components(headers)
        + _server_components(headers)
    ):
        _merge(found, comp)
    return list(found.values())


# ---------------------------------------------------------------------------------------------------------------
# Version ranges in CVE text (pure)
# ---------------------------------------------------------------------------------------------------------------

_RANGE_RE = re.compile(
    rf"(?:from|since|versions?)\s+v?{_N}\s+(through|to|up to|before|prior to)\s+(?:version\s+)?v?{_N}", re.I
)
_BEFORE_RE = re.compile(rf"(?:before|prior to|earlier than|older than|below)\s+(?:version\s+)?v?{_N}", re.I)
_UPTO_RE = re.compile(
    rf"(?:up to(?: and including)?|through|until and including|<=)\s*(?:version\s+)?v?{_N}", re.I
)
_LESS_RE = re.compile(rf"<(?!=)\s*v?{_N}")
_EARLIER_RE = re.compile(rf"\bv?{_N}\s+(?:and|or)\s+(?:earlier|prior|below|older|lower)", re.I)


def _vcmp(a: str, b: str) -> int:
    left = [int(x) for x in a.split(".")]
    right = [int(x) for x in b.split(".")]
    width = max(len(left), len(right))
    left += [0] * (width - len(left))
    right += [0] * (width - len(right))
    return (left > right) - (left < right)


def affects(description: str, version: str) -> bool | None:
    """Whether the version falls inside a version range the description names.

    True/False when a range such as "before 4.6", "up to and including 1.2.3", "<= 3.1" or "from 3.0 through
    3.5" is found; None when the text names no range or the version is not numeric."""
    wanted = (version or "").strip().lstrip("vV")
    if not description or not re.fullmatch(r"\d+(?:\.\d+)*", wanted):
        return None
    intervals: list[
        tuple[str | None, str, bool]
    ] = []  # (inclusive lower bound or None, upper bound, upper incl.)
    spans: list[tuple[int, int]] = []
    for match in _RANGE_RE.finditer(description):
        spans.append(match.span())
        intervals.append(
            (match.group(1), match.group(3), match.group(2).lower() in ("through", "to", "up to"))
        )
    for pattern, inclusive in ((_BEFORE_RE, False), (_UPTO_RE, True), (_LESS_RE, False), (_EARLIER_RE, True)):
        for match in pattern.finditer(description):
            if any(start <= match.start() < end for start, end in spans):
                continue
            intervals.append((None, match.group(1), inclusive))
    if not intervals:
        return None
    for lower, upper, inclusive in intervals:
        if lower is not None and _vcmp(wanted, lower) < 0:
            continue
        cmp = _vcmp(wanted, upper)
        if cmp < 0 or (inclusive and cmp == 0):
            return True
    return False


# ---------------------------------------------------------------------------------------------------------------
# End of life (endoflife.date)
# ---------------------------------------------------------------------------------------------------------------


async def _eol_rows(api: str) -> tuple[list[dict[str, Any]], str | None]:
    path = cache_file("endoflife", api)
    cached = cache_read(path, CACHE_MAX_AGE_S)
    if isinstance(cached, list):
        return [row for row in cached if isinstance(row, dict)], None
    resp, error = await get_retrying(EOL_URL.format(product=api), timeout=EOL_TIMEOUT_S, retries=EOL_RETRIES)
    if error or resp is None:
        return [], f"endoflife.date {error or 'no response'}"
    try:
        data = resp.json()
    except ValueError:
        return [], "endoflife.date returned invalid JSON"
    if not isinstance(data, list):
        return [], "endoflife.date returned an unexpected shape"
    rows: list[dict[str, Any]] = [row for row in data if isinstance(row, dict)]
    cache_write(path, rows)
    return rows, None


def _matching_cycle(rows: list[dict[str, Any]], version: str) -> dict[str, Any] | None:
    """The most specific cycle the version belongs to: "7.2" matches "7.2.34", "9" matches "9.5.11"."""
    best: dict[str, Any] | None = None
    best_len = -1
    for row in rows:
        cycle = str(row.get("cycle") or "")
        if not cycle or not version:
            continue
        if version == cycle or version.startswith(cycle + "."):
            if len(cycle) > best_len:
                best, best_len = row, len(cycle)
    return best


def _eol_flag(raw: object, today: date) -> tuple[bool | None, str | None]:
    """(eol, eol_date) from endoflife.date's field: a boolean, or a date that is EOL once it is in the past."""
    if isinstance(raw, bool):
        return raw, None
    if isinstance(raw, str) and raw.strip():
        text = raw.strip()
        try:
            when = date.fromisoformat(text[:10])
        except ValueError:
            return None, text
        return when < today, text
    return None, None


async def eol_status(product: str, version: str, *, today: date | None = None) -> Eol:
    """End-of-life status of product/version from endoflife.date. Untracked products make no request."""
    name = (product or "").strip().lower()
    api = EOL_PRODUCTS.get(name)
    if api is None:
        return Eol(product=name, error=NOT_TRACKED)
    rows, error = await _eol_rows(api)
    if error:
        return Eol(product=name, error=error)
    row = _matching_cycle(rows, (version or "").strip())
    if row is None:
        return Eol(product=name, error="no matching cycle")
    eol, eol_date = _eol_flag(row.get("eol"), today or date.today())
    latest = row.get("latest")
    return Eol(
        product=name,
        cycle=str(row.get("cycle")),
        eol=eol,
        eol_date=eol_date,
        latest=str(latest) if latest is not None else None,
    )


# ---------------------------------------------------------------------------------------------------------------
# Known CVEs (NVD 2.0)
# ---------------------------------------------------------------------------------------------------------------


def _summary(text: str, suffix: str = "") -> str:
    flat = " ".join(text.split())
    room = SUMMARY_MAX - len(suffix)
    if len(flat) > room:
        flat = flat[: room - 3].rstrip() + "..."
    return flat + suffix


def _mentions(text: str, slug: str) -> bool:
    for form in {slug, slug.replace("-", " ")}:
        if re.search(rf"(?<![\w-]){re.escape(form)}(?![\w-])", text, re.I):
            return True
    return False


def _cvss(metrics: object) -> tuple[float | None, str | None]:
    if not isinstance(metrics, dict):
        return None, None
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        rows = metrics.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("cvssData"), dict):
                continue
            data = row["cvssData"]
            score = data.get("baseScore")
            if isinstance(score, int | float) and not isinstance(score, bool):
                severity = data.get("baseSeverity") or row.get("baseSeverity")
                return float(score), severity if isinstance(severity, str) else None
    return None, None


def _parse_cve(item: object) -> tuple[str, float | None, str | None, str | None, str] | None:
    """(id, cvss, severity, published, english description). None for malformed or rejected entries."""
    if not isinstance(item, dict):
        return None
    body = item.get("cve", item)
    if not isinstance(body, dict):
        return None
    cve_id = body.get("id")
    if not isinstance(cve_id, str) or not cve_id:
        return None
    description = ""
    descriptions = body.get("descriptions")
    for entry in descriptions if isinstance(descriptions, list) else []:
        if isinstance(entry, dict) and entry.get("lang") == "en" and isinstance(entry.get("value"), str):
            description = entry["value"]
            break
    if description.startswith("** REJECT"):
        return None
    cvss, severity = _cvss(body.get("metrics"))
    published = body.get("published")
    return cve_id, cvss, severity, published if isinstance(published, str) else None, description


def in_configured_range(item: object, vendor: str, product: str, version: str) -> bool | None:
    """Whether NVD's own affected-version data for this CVE includes `version`.

    True when a vulnerable cpeMatch for vendor:product names the exact version or a range containing it,
    False when matches exist but none contains it, None when the entry carries no usable range data.
    NVD's virtualMatchString alone is too loose (Dec 2026: jQuery 3.6.0 came back with CVEs for 1.x)."""
    if not isinstance(item, dict):
        return None
    body = item.get("cve", item)
    configs = body.get("configurations") if isinstance(body, dict) else None
    if not isinstance(configs, list):
        return None
    prefix = f"cpe:2.3:a:{vendor}:{product}:"
    seen_any = False
    for conf in configs:
        for node in (conf.get("nodes") or []) if isinstance(conf, dict) else []:
            for m in (node.get("cpeMatch") or []) if isinstance(node, dict) else []:
                if not isinstance(m, dict) or not m.get("vulnerable"):
                    continue
                crit = str(m.get("criteria") or "")
                if not crit.startswith(prefix):
                    continue
                seen_any = True
                exact = crit[len(prefix):].split(":")[0]
                lo_inc, lo_exc = m.get("versionStartIncluding"), m.get("versionStartExcluding")
                hi_inc, hi_exc = m.get("versionEndIncluding"), m.get("versionEndExcluding")
                if exact not in ("*", "-", ""):
                    if not (lo_inc or lo_exc or hi_inc or hi_exc):
                        if _vcmp(exact, version) == 0:
                            return True
                        continue
                if not (lo_inc or lo_exc or hi_inc or hi_exc):
                    continue  # "every version" with no bounds: too vague to confirm
                ok = True
                if lo_inc and _vcmp(version, str(lo_inc)) < 0:
                    ok = False
                if lo_exc and _vcmp(version, str(lo_exc)) <= 0:
                    ok = False
                if hi_inc and _vcmp(version, str(hi_inc)) > 0:
                    ok = False
                if hi_exc and _vcmp(version, str(hi_exc)) >= 0:
                    ok = False
                if ok:
                    return True
    return False if seen_any else None


async def _known_cves_checked(
    kind: str, name: str, version: str, limit: int = DEFAULT_LIMIT
) -> tuple[list[Cve], str | None]:
    """known_cves plus the error text, so callers can tell "no CVEs" from "lookup failed"."""
    slug = (name or "").strip().lower()
    if not slug:
        return [], None
    keyword = kind in ("plugin", "theme")
    params: dict[str, str | int]
    if keyword:
        params = {"keywordSearch": f"{slug} wordpress {kind}", "resultsPerPage": NVD_PAGE_SIZE}
    else:
        pair = CPE_PRODUCTS.get(slug)
        if pair is None or not version:
            return [], None
        vendor, product = pair
        params = {
            "virtualMatchString": f"cpe:2.3:a:{vendor}:{product}:{version}",
            "resultsPerPage": NVD_PAGE_SIZE,
        }

    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:32]
    path = cache_file("nvd-cves", key)
    cached = cache_read(path, CACHE_MAX_AGE_S)
    if isinstance(cached, list):
        items: list[Any] = cached
    else:
        await _nvd_pace()
        resp, error = await get_retrying(NVD_URL, params=params, timeout=NVD_TIMEOUT_S, retries=NVD_RETRIES)
        if error or resp is None:
            return [], f"NVD {error or 'no response'}"
        try:
            payload = resp.json()
        except ValueError:
            return [], "NVD returned invalid JSON"
        raw = payload.get("vulnerabilities") if isinstance(payload, dict) else None
        if not isinstance(raw, list):
            return [], "NVD response has no vulnerabilities list"
        items = raw
        cache_write(path, items)

    found: list[Cve] = []
    for item in items:
        parsed = _parse_cve(item)
        if parsed is None:
            continue
        cve_id, cvss, severity, published, description = parsed
        suffix = ""
        if not keyword:
            vendor, product = CPE_PRODUCTS[slug]
            ranged = in_configured_range(item, vendor, product, version)
            if ranged is False or (ranged is None and affects(description, version) is not True):
                continue  # only CVEs whose own data confirms this exact version is affected
        if keyword:
            if not _mentions(description, slug):
                continue
            verdict = affects(description, version) if version else None
            if verdict is False:
                continue
            if version and verdict is None:
                suffix = UNCONFIRMED
        found.append(
            Cve(
                id=cve_id,
                cvss=cvss,
                severity=severity,
                summary=_summary(description, suffix),
                published=published,
            )
        )
    found.sort(key=lambda cve: cve.published or "", reverse=True)  # newest first ...
    found.sort(
        key=lambda cve: cve.cvss if cve.cvss is not None else -1.0, reverse=True
    )  # ... then highest CVSS
    return found[: max(limit, 0)], None


async def known_cves(kind: str, name: str, version: str, limit: int = DEFAULT_LIMIT) -> list[Cve]:
    """Known CVEs for a component from NVD, highest CVSS first. [] when there is nothing to look up or on failure.

    CMS, language, server and library names use an exact CPE version match. WordPress plugins and themes are
    keyword searches, kept only when the description names the slug and (if a version is known) the version
    is not ruled out by a range in the text."""
    cves, _error = await _known_cves_checked(kind, name, version, limit)
    return cves


# ---------------------------------------------------------------------------------------------------------------
# End-to-end assessment
# ---------------------------------------------------------------------------------------------------------------


def _lookupable(comp: Component) -> bool:
    if comp.kind in ("plugin", "theme"):
        return True
    return comp.name in CPE_PRODUCTS


def _max_cvss(cves: list[Cve]) -> float | None:
    scores = [cve.cvss for cve in cves if cve.cvss is not None]
    return max(scores) if scores else None


async def assess(
    url: str,
    html: str,
    headers: dict[str, str],
    *,
    budget_s: float = 40.0,
    max_nvd_calls: int = 6,
) -> SoftwareReport:
    """Components from the page, then EOL and CVE lookups under one time budget. Never raises."""
    errors: list[str] = []
    try:
        components = components_from_page(html, headers)
    except Exception as exc:  # parsing must never take the caller down
        log.warning("component detection failed for %s: %s", url, exc)
        return SoftwareReport(url=url, errors=[f"component detection failed: {type(exc).__name__}: {exc}"])

    eol_results: dict[int, Eol] = {}
    cve_results: dict[int, list[Cve]] = {}
    eol_wanted = [
        idx
        for idx, comp in enumerate(components)
        if comp.version and comp.kind in ("cms", "language", "server") and comp.name in EOL_PRODUCTS
    ]
    ordered = sorted(
        (idx for idx, comp in enumerate(components) if comp.version and _lookupable(comp)),
        key=lambda idx: LOOKUP_PRIORITY.index(components[idx].kind),
    )
    cap = max(max_nvd_calls, 0)
    cve_wanted = ordered[:cap]
    for idx in ordered[cap:]:
        errors.append(f"{components[idx].name}: CVE lookup skipped (limit of {cap} lookups per page)")

    async def _eol(idx: int) -> None:
        comp = components[idx]
        try:
            eol_results[idx] = await eol_status(comp.name, comp.version or "")
        except Exception as exc:
            eol_results[idx] = Eol(product=comp.name, error=f"{type(exc).__name__}: {exc}")

    async def _cves(idx: int) -> None:
        comp = components[idx]
        try:
            cves, error = await _known_cves_checked(comp.kind, comp.name, comp.version or "", DEFAULT_LIMIT)
        except Exception as exc:
            cves, error = [], f"{type(exc).__name__}: {exc}"
        cve_results[idx] = cves
        if error:
            errors.append(f"{comp.name}: {error}")

    coros = [_eol(idx) for idx in eol_wanted] + [_cves(idx) for idx in cve_wanted]
    if coros:
        try:
            await asyncio.wait_for(asyncio.gather(*coros), timeout=budget_s)
        except TimeoutError:
            for idx in eol_wanted:
                if idx not in eol_results:
                    errors.append(
                        f"{components[idx].name}: EOL check unfinished (time budget {budget_s:.0f}s)"
                    )
            for idx in cve_wanted:
                if idx not in cve_results:
                    errors.append(
                        f"{components[idx].name}: CVE lookup unfinished (time budget {budget_s:.0f}s)"
                    )
        except Exception as exc:
            errors.append(f"lookups failed: {type(exc).__name__}: {exc}")

    exposures: list[Exposure] = []
    for idx, comp in enumerate(components):
        eol = eol_results.get(idx)
        if eol is not None and eol.error and eol.error != NOT_TRACKED:
            errors.append(f"{comp.name}: EOL lookup: {eol.error}")
        cves = cve_results.get(idx, [])
        exposures.append(Exposure(component=comp, eol=eol, cves=cves, max_cvss=_max_cvss(cves)))
    return SoftwareReport(url=url, components=components, exposures=exposures, errors=errors)
