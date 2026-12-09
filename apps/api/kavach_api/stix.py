"""STIX 2.1 export of one scan. Only confirmed-malicious findings become indicators.

Bundle = Identity (Kavach) + one Indicator per confirmed URL and per confirmed domain
+ one ObservedData per indicator + one Report that references them all.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import stix2

from .orchestrator import CONFIRMED_KINDS


def _get(obj: Mapping[str, Any] | Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, Mapping) else getattr(obj, key, None)


def _quote(value: str) -> str:
    """Escape a value for a STIX pattern string literal."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _when(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime.now(UTC)


def to_stix(scan: Mapping[str, Any] | Any, findings: Sequence[Mapping[str, Any] | Any]) -> dict[str, Any]:
    """Build a STIX 2.1 bundle (as a dict) for one scan. Validates through `stix2`."""
    scan_id = str(_get(scan, "id") or "")
    headline = str(_get(scan, "headline") or "Kavach scan")
    now = datetime.now(UTC)

    identity = stix2.Identity(
        name="Kavach",
        identity_class="organization",
        description="Kavach: detection of hacked Indian official websites.",
    )

    confirmed = [f for f in findings if _get(f, "kind") in CONFIRMED_KINDS and _get(f, "url")]
    first_seen: dict[str, datetime] = {}
    domains: dict[str, datetime] = {}
    for f in confirmed:
        url = str(_get(f, "url"))
        seen = _when(_get(f, "created_at"))
        first_seen.setdefault(url, seen)
        host = _host(url)
        if host:
            domains.setdefault(host, seen)

    objects: list[Any] = [identity]
    refs: list[str] = []

    for url, seen in first_seen.items():
        ind = stix2.Indicator(
            name=f"Confirmed malicious URL {url}"[:250],
            pattern=f"[url:value = '{_quote(url)}']",
            pattern_type="stix",
            valid_from=seen,
            labels=["malicious-activity"],
            created_by_ref=identity.id,
        )
        obs = stix2.ObservedData(
            first_observed=seen,
            last_observed=max(seen, now),
            number_observed=1,
            objects={"0": stix2.v21.URL(value=url)},
            created_by_ref=identity.id,
        )
        objects.extend([ind, obs])
        refs.extend([ind.id, obs.id])

    for host, seen in domains.items():
        ind = stix2.Indicator(
            name=f"Confirmed malicious domain {host}"[:250],
            pattern=f"[domain-name:value = '{_quote(host)}']",
            pattern_type="stix",
            valid_from=seen,
            labels=["malicious-activity"],
            created_by_ref=identity.id,
        )
        obs = stix2.ObservedData(
            first_observed=seen,
            last_observed=max(seen, now),
            number_observed=1,
            objects={"0": stix2.v21.DomainName(value=host)},
            created_by_ref=identity.id,
        )
        objects.extend([ind, obs])
        refs.extend([ind.id, obs.id])

    report = stix2.Report(
        name=f"Kavach scan {scan_id}"[:250],
        description=headline,
        published=now,
        report_types=["threat-report"],
        object_refs=refs or [identity.id],
        created_by_ref=identity.id,
    )
    objects.append(report)

    bundle = stix2.Bundle(objects=objects, allow_custom=False)
    return json.loads(bundle.serialize())
