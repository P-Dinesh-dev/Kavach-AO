"""Certificate transparency names from crt.sh, with Cert Spotter (SSLMate) as the fallback.

crt.sh is slow and often answers 502/404 or times out (most hunts in Dec 2026 lost half their lookups),
so each request gets a short timeout and one retry, and a failed lookup is retried once on Cert Spotter's
free public API before it counts as "not checked". Callers that need many domains run the lookups
concurrently under their own time budget."""

from __future__ import annotations

import logging
from pathlib import Path

from tools._util import cache_file, cache_read, cache_write, get_retrying, host_of
from tools.models import CertName

log = logging.getLogger("kavach.tools.crtsh")

CRT_URL = "https://crt.sh/"
TIMEOUT_S = 12.0  # per request: 2 tries (24 s) + the Cert Spotter fallback (15 s) fit the 45 s hunt budget
RETRIES = 1  # one retry after a timeout, a 502 or a connection error
CACHE_MAX_AGE_S = 86400
CERTSPOTTER_URL = "https://api.certspotter.com/v1/issuances"
CERTSPOTTER_TIMEOUT_S = 15.0


def parse_rows(rows: list, domain: str) -> list[CertName]:
    """Turn crt.sh JSON rows into de-duplicated names under `domain` (wildcards stripped)."""
    suffix = "." + domain.lower()
    found: dict[str, CertName] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        issuer = str(row.get("issuer_name") or "")
        not_before = str(row.get("not_before") or "")
        first_seen = str(row.get("entry_timestamp") or row.get("min_entry_timestamp") or "")
        for raw in str(row.get("name_value") or "").splitlines():
            name = raw.strip().lower()
            if name.startswith("*."):
                name = name[2:]
            if not name or " " in name or "@" in name:
                continue
            if name != domain.lower() and not name.endswith(suffix):
                continue
            previous = found.get(name)
            if previous is None or (first_seen and (not previous.first_seen or first_seen < previous.first_seen)):
                found[name] = CertName(name=name, issuer=issuer, not_before=not_before, first_seen=first_seen)
    return sorted(found.values(), key=lambda c: c.name)


async def cert_names(domain: str) -> list[CertName]:
    """Names seen in certificates issued for *.domain. [] on failure (the error is logged)."""
    names, _error = await cert_names_checked(domain)
    return names


async def cert_names_checked(domain: str) -> tuple[list[CertName], str | None]:
    """Like cert_names, but also says whether the lookup failed, so callers never mistake an
    unavailable crt.sh for "no names" (a failed check is not a clean result)."""
    name = host_of(domain).lstrip("*.") or domain.strip().lower().lstrip("*.")
    if not name:
        return [], "no domain"
    path = cache_file("crtsh", name)
    cached = cache_read(path, CACHE_MAX_AGE_S)
    if isinstance(cached, list):
        return [CertName(**row) for row in cached], None
    resp, error = await get_retrying(
        CRT_URL,
        params={"q": f"%.{name}", "output": "json"},
        timeout=TIMEOUT_S,
        retries=RETRIES,
    )
    if error or resp is None:
        log.warning("crt.sh lookup failed for %s: %s; trying Cert Spotter", name, error)
        return await _certspotter(name, path, f"crt.sh: {error or 'no response'}")
    text = resp.text.strip()
    if not text:
        rows: list = []
    else:
        try:
            rows = resp.json()
        except ValueError:
            log.warning("crt.sh returned non-JSON for %s", name)
            return [], "crt.sh returned non-JSON"
    if not isinstance(rows, list):
        return [], "crt.sh returned an unexpected shape"
    names = parse_rows(rows, name)
    cache_write(path, [n.model_dump() for n in names])
    return names, None


def parse_certspotter(rows: list, domain: str) -> list[CertName]:
    """Turn Cert Spotter issuances (expand=dns_names) into names under `domain`, like parse_rows."""
    suffix = "." + domain.lower()
    found: dict[str, CertName] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        not_before = str(row.get("not_before") or "")
        for raw in row.get("dns_names") or []:
            name = str(raw).strip().lower()
            if name.startswith("*."):
                name = name[2:]
            if not name or " " in name or "@" in name:
                continue
            if name != domain.lower() and not name.endswith(suffix):
                continue
            if name not in found:
                found[name] = CertName(name=name, issuer="", not_before=not_before, first_seen=not_before)
    return sorted(found.values(), key=lambda c: c.name)


async def _certspotter(name: str, path: Path, crt_error: str) -> tuple[list[CertName], str | None]:
    """Fallback lookup on Cert Spotter. One page of recent issuances is enough to spot spam subdomains."""
    resp, error = await get_retrying(
        CERTSPOTTER_URL,
        params={"domain": name, "include_subdomains": "true", "expand": "dns_names"},
        timeout=CERTSPOTTER_TIMEOUT_S,
        retries=0,
    )
    if error or resp is None:
        log.warning("Cert Spotter lookup failed for %s: %s", name, error)
        return [], f"{crt_error}; Cert Spotter: {error or 'no response'}"
    try:
        rows = resp.json()
    except ValueError:
        return [], f"{crt_error}; Cert Spotter returned non-JSON"
    if not isinstance(rows, list):
        return [], f"{crt_error}; Cert Spotter returned an unexpected shape"
    names = parse_certspotter(rows, name)
    cache_write(path, [n.model_dump() for n in names])
    return names, None

