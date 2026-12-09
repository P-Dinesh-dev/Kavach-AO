"""Domain registration facts via RDAP (rdap.org redirects to the right registry)."""

from __future__ import annotations

from datetime import UTC, datetime

from agents.core import get_settings
from tools._util import get_retrying, registrable_host
from tools.models import RdapInfo

RDAP_URL = "https://rdap.org/domain/{domain}"


def _event_date(data: dict, action: str) -> str | None:
    for event in data.get("events") or []:
        if isinstance(event, dict) and event.get("eventAction") == action and event.get("eventDate"):
            return str(event["eventDate"])
    return None


def _age_days(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        when = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max((datetime.now(UTC) - when).days, 0)


def _registrar(data: dict) -> str | None:
    for entity in data.get("entities") or []:
        if not isinstance(entity, dict) or "registrar" not in (entity.get("roles") or []):
            continue
        vcard = entity.get("vcardArray")
        if isinstance(vcard, list) and len(vcard) > 1:
            for prop in vcard[1]:
                if isinstance(prop, list) and len(prop) >= 4 and prop[0] == "fn":
                    return str(prop[3])
    return None


async def rdap(domain: str) -> RdapInfo:
    name = registrable_host(domain) or domain.strip().lower()
    info = RdapInfo(domain=name)
    resp, error = await get_retrying(
        RDAP_URL.format(domain=name),
        headers={"Accept": "application/rdap+json, application/json"},
        timeout=get_settings().http_timeout_s,
        follow=True,
    )
    if error or resp is None:
        info.error = error or "no response"
        return info
    try:
        data = resp.json()
    except ValueError:
        info.error = "invalid RDAP JSON"
        return info
    if not isinstance(data, dict):
        info.error = "unexpected RDAP payload"
        return info
    registered = _event_date(data, "registration")
    info.registered = registered[:10] if registered else None
    info.age_days = _age_days(registered)
    info.registrar = _registrar(data)
    info.nameservers = [
        str(ns["ldhName"]).lower() for ns in data.get("nameservers") or [] if isinstance(ns, dict) and ns.get("ldhName")
    ]
    return info
