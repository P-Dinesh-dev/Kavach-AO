"""Campaigns: compromised sites that send visitors to the same spam hosts.

Pure functions, no network and no LLM. `build_campaigns` takes rows from `Store.confirmed_findings()` and
returns the body of GET /api/campaigns (see CONTRACT.md). Grouping is union-find over a bipartite graph of
victim sites and spam hosts; a campaign is a connected group with at least two victim sites.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any, TypeGuard
from urllib.parse import urlsplit

from agents.campaign.analyst import COMMON_OUTBOUND

OFFICIAL_SUFFIXES = ("gov.in", "nic.in", "ac.in", "edu.in", "res.in")
EXTRA_BENIGN_HOSTS = frozenset({
    "googletagmanager.com", "google-analytics.com", "gstatic.com", "jsdelivr.net", "cloudflare.com",
    "cdnjs.cloudflare.com", "unpkg.com", "jquery.com", "fonts.googleapis.com", "bootstrapcdn.com",
    "youtube.com", "facebook.com", "wa.me", "wp.com", "wordpress.org", "w3.org", "schema.org",
})
BENIGN_HOSTS = frozenset(COMMON_OUTBOUND) | EXTRA_BENIGN_HOSTS
# http(s) URLs inside free text. Stops at whitespace, quotes, brackets and commas.
_URL_RE = re.compile(r"https?://[^\s\"'<>()\[\]{}|\\,]+", re.IGNORECASE)
_PUBLIC_HOST_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59})$")
_LAB_SUFFIXES = ("test", "localhost", "local", "invalid", "example")
_VICTIM = "victim:"
_SPAM = "spam:"


def _host_of(url: str) -> str | None:
    try:
        host = urlsplit(url.strip()).hostname
    except ValueError:
        return None
    if not host:
        return None
    return host.lower().rstrip(".")


def is_public_host(host: str | None) -> TypeGuard[str]:
    """A real internet host name: has a dot and a proper top-level domain; not an IP address, not a lab or
    test name (lab.kavach.test, localhost), and not a fragment cut out of a truncated URL (such as "ww")."""
    if not host or not _PUBLIC_HOST_RE.match(host):
        return False
    return not _under(host, _LAB_SUFFIXES)


def _without_www(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def _under(host: str, suffixes: Iterable[str]) -> bool:
    """True when host is one of `suffixes` or a subdomain of one."""
    return any(host == s or host.endswith("." + s) for s in suffixes)


def _strings(value: Any) -> Iterator[str]:
    """Every string inside a nested dict / list structure."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list | tuple):
            stack.extend(item)


def victim_host(finding: dict[str, Any]) -> str | None:
    """The compromised site: the host of the finding's URL. None for lab targets and IP addresses."""
    host = _host_of(str(finding.get("url") or ""))
    return host if is_public_host(host) else None


def spam_hosts(finding: dict[str, Any]) -> set[str]:
    """Hosts a finding points at (from every URL in its data and summary) that are not the victim, not an
    official Indian government or education host, and not a well-known benign host. Hosts are lower-case
    with a leading www. removed."""
    own = victim_host(finding)
    own_name = _without_www(own) if own else None
    texts = [*_strings(finding.get("data")), str(finding.get("summary") or "")]
    out: set[str] = set()
    for text in texts:
        for match in _URL_RE.findall(text):
            host = _host_of(match)
            if not is_public_host(host):
                continue
            name = _without_www(host)
            if name == own_name or _under(name, OFFICIAL_SUFFIXES) or _under(name, BENIGN_HOSTS):
                continue
            out.add(name)
    return out


def _find(parent: dict[str, str], node: str) -> str:
    while parent[node] != node:
        parent[node] = parent[parent[node]]
        node = parent[node]
    return node


def _union(parent: dict[str, str], a: str, b: str) -> None:
    ra, rb = _find(parent, a), _find(parent, b)
    if ra != rb:
        # The smaller id becomes the root, so the grouping never depends on input order.
        parent[max(ra, rb)] = min(ra, rb)


def build_campaigns(findings: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Campaigns, graph and timestamp for GET /api/campaigns. Deterministic for the same input set."""
    victims: Counter[str] = Counter()  # victim host -> findings touching it
    spams: Counter[str] = Counter()  # spam host -> findings touching it
    edges: dict[tuple[str, str], dict[str, Any]] = {}  # (victim, spam) -> kinds and weight

    for finding in findings:
        victim = victim_host(finding)
        if victim is None:
            continue
        kind = str(finding.get("kind") or "")
        victims[victim] += 1
        for spam in spam_hosts(finding):
            spams[spam] += 1
            edge = edges.setdefault((victim, spam), {"kinds": set(), "weight": 0})
            edge["kinds"].add(kind)
            edge["weight"] += 1

    parent = {f"{_VICTIM}{v}": f"{_VICTIM}{v}" for v in victims}
    parent.update({f"{_SPAM}{s}": f"{_SPAM}{s}" for s in spams})
    for victim, spam in sorted(edges):
        _union(parent, f"{_VICTIM}{victim}", f"{_SPAM}{spam}")

    groups: dict[str, list[str]] = {}
    for node in parent:
        groups.setdefault(_find(parent, node), []).append(node)

    # A campaign is a group with at least two victim sites. Largest first, then by label.
    pending: list[tuple[list[str], list[str], str]] = []
    for members in groups.values():
        victim_ids = sorted(m for m in members if m.startswith(_VICTIM))
        if len(victim_ids) < 2:
            continue
        spam_names = sorted(m[len(_SPAM):] for m in members if m.startswith(_SPAM))
        top = min(spam_names, key=lambda s: (-spams[s], s))
        pending.append((victim_ids, spam_names, f"{top} network"))
    pending.sort(key=lambda c: (-len(c[0]), c[2]))

    campaigns: list[dict[str, Any]] = []
    campaign_of: dict[str, int] = {}
    for index, (victim_ids, spam_names, label) in enumerate(pending, start=1):
        victim_names = [node[len(_VICTIM):] for node in victim_ids]
        for node in victim_ids:
            campaign_of[node] = index
        for name in spam_names:
            campaign_of[f"{_SPAM}{name}"] = index
        campaigns.append({
            "id": index,
            "label": label,
            "victims": victim_names,
            "spam_hosts": spam_names,
            "findings": sum(victims[v] for v in victim_names),
        })

    nodes: list[dict[str, Any]] = [
        {"id": f"{_VICTIM}{v}", "type": "victim", "label": v, "count": victims[v],
         "campaign": campaign_of.get(f"{_VICTIM}{v}")}
        for v in sorted(victims)
    ] + [
        {"id": f"{_SPAM}{s}", "type": "spam", "label": s, "count": spams[s],
         "campaign": campaign_of.get(f"{_SPAM}{s}")}
        for s in sorted(spams)
    ]
    edge_rows: list[dict[str, Any]] = [
        {"id": f"{_VICTIM}{v}->{_SPAM}{s}", "source": f"{_VICTIM}{v}", "target": f"{_SPAM}{s}",
         "kinds": sorted(data["kinds"]), "weight": data["weight"]}
        for (v, s), data in sorted(edges.items())
    ]
    return {
        "campaigns": campaigns,
        "graph": {"nodes": nodes, "edges": edge_rows},
        "generated_at": datetime.now(UTC).isoformat(),
    }
