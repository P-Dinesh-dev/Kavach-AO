"""Certificate transparency names from crt.sh. Slow and often 502s, so it gets a long timeout and retries."""

from __future__ import annotations

import logging

from tools._util import cache_file, cache_read, cache_write, get_retrying, host_of
from tools.models import CertName

log = logging.getLogger("kavach.tools.crtsh")

CRT_URL = "https://crt.sh/"
TIMEOUT_S = 60.0
CACHE_MAX_AGE_S = 86400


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
    name = host_of(domain).lstrip("*.") or domain.strip().lower().lstrip("*.")
    if not name:
        return []
    path = cache_file("crtsh", name)
    cached = cache_read(path, CACHE_MAX_AGE_S)
    if isinstance(cached, list):
        return [CertName(**row) for row in cached]
    resp, error = await get_retrying(
        CRT_URL,
        params={"q": f"%.{name}", "output": "json"},
        timeout=TIMEOUT_S,
        retries=2,
    )
    if error or resp is None:
        log.warning("crt.sh lookup failed for %s: %s", name, error)
        return []
    text = resp.text.strip()
    if not text:
        rows: list = []
    else:
        try:
            rows = resp.json()
        except ValueError:
            log.warning("crt.sh returned non-JSON for %s", name)
            return []
    if not isinstance(rows, list):
        return []
    names = parse_rows(rows, name)
    cache_write(path, [n.model_dump() for n in names])
    return names
