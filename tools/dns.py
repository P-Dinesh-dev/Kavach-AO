"""DNS lookups with dnspython's async resolver. NXDOMAIN is a result, not an error."""

from __future__ import annotations

import asyncio

import dns.asyncresolver
import dns.exception
import dns.resolver

from tools.models import DnsInfo

RECORD_TYPES = ("A", "AAAA", "CNAME", "NS", "MX", "TXT")
_FIELD = {"A": "a", "AAAA": "aaaa", "CNAME": "cname", "NS": "ns", "MX": "mx", "TXT": "txt"}


def _make_resolver() -> dns.asyncresolver.Resolver:
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = 8.0
    resolver.timeout = 4.0
    return resolver


def _rdata_text(rdtype: str, rdata) -> str:
    if rdtype in ("CNAME", "NS"):
        return rdata.target.to_text().rstrip(".").lower()
    if rdtype == "MX":
        return f"{rdata.preference} {rdata.exchange.to_text().rstrip('.').lower()}"
    if rdtype == "TXT":
        return "".join(
            part.decode("utf-8", "replace") if isinstance(part, bytes) else str(part) for part in rdata.strings
        )
    return rdata.to_text()


async def _query(resolver, name: str, rdtype: str) -> tuple[list[str], bool, str | None]:
    """Returns (values, nxdomain, error)."""
    try:
        answer = await resolver.resolve(name, rdtype)
    except dns.resolver.NXDOMAIN:
        return [], True, None
    except dns.resolver.NoAnswer:
        return [], False, None
    except dns.exception.Timeout:
        return [], False, "timeout"
    except dns.exception.DNSException as exc:
        return [], False, str(exc) or type(exc).__name__
    return [_rdata_text(rdtype, rdata) for rdata in answer], False, None


async def resolve(name: str) -> DnsInfo:
    clean = name.strip().lower().rstrip(".")
    info = DnsInfo(name=clean)
    resolver = _make_resolver()
    results = await asyncio.gather(*(_query(resolver, clean, rdtype) for rdtype in RECORD_TYPES))
    errors: list[str] = []
    for rdtype, (values, nxdomain, error) in zip(RECORD_TYPES, results, strict=True):
        setattr(info, _FIELD[rdtype], values)
        if nxdomain:
            info.nxdomain = True
        if error:
            errors.append(f"{rdtype}: {error}")
    if len(errors) == len(RECORD_TYPES):
        info.error = "; ".join(errors)
    return info


async def resolve_many(names: list[str], concurrency: int = 10) -> list[DnsInfo]:
    semaphore = asyncio.Semaphore(concurrency)

    async def one(name: str) -> DnsInfo:
        async with semaphore:
            return await resolve(name)

    return list(await asyncio.gather(*(one(n) for n in names)))
