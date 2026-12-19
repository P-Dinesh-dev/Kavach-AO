"""The systemic view across every site Pathfinder has explained: what kind of compromise, how attackers got in,
why the sites stayed hacked, and what links them (same server, vendor, spam kit, casino or affiliate ID).

Pure: takes the stored root_cause findings (newest first) and returns JSON for GET /api/rootcauses."""

from __future__ import annotations

from collections import Counter
from statistics import median
from typing import Any

ENTRY_CATEGORIES: list[tuple[str, str]] = [
    ("Subdomain takeover", "takeover"),
    ("Hosting control-panel", "hosting_account"),
    ("Unmaintained", "forgotten_copy"),
    ("Known vulnerability", "known_vulnerability"),
    ("Unsupported", "unsupported_software"),
    ("Outdated", "outdated_software"),
    ("Shared server", "shared_server"),
    ("Same web vendor", "shared_vendor"),
    ("Stolen or weak admin password", "weak_password"),
    ("Not visible from outside", "not_visible"),
]
ENTRY_LABELS = {
    "takeover": "Subdomain takeover via stale DNS",
    "hosting_account": "Hosting control-panel (cPanel) account",
    "forgotten_copy": "Forgotten staging / legacy copy",
    "known_vulnerability": "Known vulnerability in the software",
    "unsupported_software": "Software with no security support",
    "outdated_software": "Outdated content system",
    "shared_server": "Shared server with other hacked sites",
    "shared_vendor": "Same web vendor as other hacked sites",
    "weak_password": "Stolen or weak admin password",
    "not_visible": "Not visible from outside (logs needed)",
}
FLAG_LABELS = {
    "hidden_by_cloaking": "Hidden from the site's own staff by cloaking",
    "attacker_search_console": "Attacker controls the site's Google verification",
    "unowned_asset": "Hacked host is a forgotten / unowned part of the site",
    "long_dwell": "Live for 30 days or more",
    "partly_cleaned": "Partly cleaned: pages removed, the code that makes them left",
    "cleaned_index_stale": "Already cleaned; Google still lists old pages",
    "reinfected": "Cleaned before, hacked again",
    "unmaintained_stack": "Runs software with no security support",
}
SHARED_KINDS = ("ip", "asn_org", "vendor", "destination", "campaign", "kit_title", "software")


def entry_category(vector: str) -> str:
    for prefix, key in ENTRY_CATEGORIES:
        if vector.startswith(prefix):
            return key
    return "not_visible"


def latest_per_site(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One root_cause per site: the newest (rows arrive newest first)."""
    seen: dict[str, dict[str, Any]] = {}
    for r in rows:
        data = r.get("data") or {}
        site = str(data.get("site") or "")
        if site and site not in seen:
            seen[site] = r
    return list(seen.values())


def build_rootcauses(rows: list[dict[str, Any]]) -> dict[str, Any]:
    per_site = latest_per_site(rows)
    sites: list[dict[str, Any]] = []
    types: Counter[str] = Counter()
    entries: Counter[str] = Counter()
    flags: Counter[str] = Counter()
    dwell: list[tuple[int, str]] = []
    pairs: dict[str, list[tuple[str, str]]] = {k: [] for k in SHARED_KINDS}

    for r in per_site:
        d = r.get("data") or {}
        site = str(d.get("site"))
        top = (d.get("entry") or [{}])[0]
        types[str(d.get("compromise_type") or "unknown")] += 1
        cat = entry_category(str(top.get("vector") or ""))
        entries[cat] += 1
        for f in d.get("flags") or []:
            flags[str(f)] += 1
        if isinstance(d.get("days_hidden"), int):
            dwell.append((int(d["days_hidden"]), site))
        for kind in SHARED_KINDS:
            for value in (d.get("systemic_keys") or {}).get(kind) or []:
                pairs[kind].append((site, str(value)))
        sites.append({
            "site": site,
            "scan_id": r.get("scan_id"),
            "created_at": r.get("created_at"),
            "summary": r.get("summary"),
            "compromise_type": d.get("compromise_type"),
            "compromise_label": d.get("compromise_label"),
            "entry": (d.get("entry") or [])[:3],
            "entry_category": cat,
            "flags": d.get("flags") or [],
            "why_unfixed": d.get("why_unfixed") or [],
            "malware_location": d.get("malware_location") or [],
            "checklist": d.get("checklist") or [],
            "mechanism": d.get("mechanism") or [],
            "hacked_hosts": d.get("hacked_hosts") or [],
            "first_seen": d.get("first_seen"),
            "days_hidden": d.get("days_hidden"),
            "spam_kit": d.get("spam_kit") or {},
            "narrative": d.get("narrative") or "",
        })

    clusters: list[dict[str, Any]] = []
    for kind, items in pairs.items():
        by_value: dict[str, set[str]] = {}
        for site, value in items:
            if value:
                by_value.setdefault(value, set()).add(site)
        for value, members in by_value.items():
            if len(members) >= 2:
                clusters.append({"kind": kind, "value": value, "sites": sorted(members), "count": len(members)})
    clusters.sort(key=lambda c: (-c["count"], c["kind"], c["value"]))

    n = len(sites)
    findings: list[str] = []
    if n:
        def pct(k: int) -> str:
            return f"{round(100 * k / n)}%"

        if flags["hidden_by_cloaking"]:
            findings.append(f"{flags['hidden_by_cloaking']} of {n} sites ({pct(flags['hidden_by_cloaking'])}) hide the "
                            "spam from their own staff: they cannot fix what they cannot see.")
        unowned = flags["unowned_asset"]
        if unowned:
            findings.append(f"{unowned} of {n} were hacked on a forgotten part of the site (staging copy, old "
                            "subdomain or hosting panel host), not the main website.")
        if dwell:
            days = sorted(x for x, _ in dwell)
            longest = max(dwell)
            findings.append(f"Hacks we could date had been live for {int(median(days))} days (median); the longest, "
                            f"{longest[1]}, for {longest[0]} days.")
        cleaned = flags["partly_cleaned"] + flags["cleaned_index_stale"]
        if cleaned:
            findings.append(f"{cleaned} of {n} show signs of a clean-up that removed pages but not the cause, or of "
                            "Google still listing pages that were already removed.")
        if flags["attacker_search_console"]:
            findings.append(f"{flags['attacker_search_console']} of {n} carry an attacker's Google verification, so "
                            "Google's hacked-site warnings may never reach the real owner.")
        if entries:
            cat, k = entries.most_common(1)[0]
            findings.append(f"The most common likely way in: {ENTRY_LABELS.get(cat, cat)} ({k} of {n} sites).")
        big = [c for c in clusters if c["kind"] in ("ip", "vendor", "campaign", "destination", "kit_title")][:1]
        if big:
            c = big[0]
            findings.append(f"{c['count']} hacked sites share the same {c['kind'].replace('_', ' ')} ({c['value']}): "
                            "one operator or one weak point behind many sites.")

    return {
        "sites": sites,
        "total": n,
        "by_type": dict(types.most_common()),
        "by_entry": [{"key": k, "label": ENTRY_LABELS.get(k, k), "count": v} for k, v in entries.most_common()],
        "by_flag": [{"key": k, "label": FLAG_LABELS.get(k, k), "count": v} for k, v in flags.most_common()],
        "dwell": {
            "dated": len(dwell),
            "median_days": int(median([x for x, _ in dwell])) if dwell else None,
            "max_days": max(dwell)[0] if dwell else None,
            "max_site": max(dwell)[1] if dwell else None,
        },
        "clusters": clusters[:30],
        "findings": findings,
    }
