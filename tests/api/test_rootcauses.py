"""The systemic root-cause view across sites."""

from apps.api.kavach_api.rootcauses import build_rootcauses, entry_category


def _rc(site, ctype, vector, flags, days, ip, created):
    return {"scan_id": f"s-{site}", "created_at": created, "summary": f"{site} summary", "data": {
        "site": site, "compromise_type": ctype, "compromise_label": ctype, "flags": flags, "days_hidden": days,
        "entry": [{"vector": vector, "confidence": "high", "score": 0.8, "detail": "", "evidence": []}],
        "systemic_keys": {"ip": [ip], "destination": ["tez7.vip"]},
    }}


def test_build_rootcauses_counts_types_entries_flags_dwell_and_clusters():
    rows = [
        _rc("a.gov.in", "server_compromise", "Known vulnerability in revslider 4.6", ["hidden_by_cloaking", "long_dwell"],
            300, "1.1.1.1", "2026-12-19"),
        _rc("b.ac.in", "hosting_account", "Hosting control-panel (cPanel) or mail account credentials",
            ["unowned_asset", "hidden_by_cloaking"], 90, "1.1.1.1", "2026-12-18"),
        _rc("a.gov.in", "unknown", "Not visible from outside", [], None, "9.9.9.9", "2026-12-01"),  # older: ignored
    ]
    out = build_rootcauses(rows)
    assert out["total"] == 2
    assert out["by_type"] == {"server_compromise": 1, "hosting_account": 1}
    assert {e["key"] for e in out["by_entry"]} == {"known_vulnerability", "hosting_account"}
    assert out["dwell"] == {"dated": 2, "median_days": 195, "max_days": 300, "max_site": "a.gov.in"}
    kinds = {(c["kind"], c["value"]) for c in out["clusters"]}
    assert ("ip", "1.1.1.1") in kinds and ("destination", "tez7.vip") in kinds
    assert any("hide the spam from their own staff" in f for f in out["findings"])


def test_entry_category_and_empty_input():
    assert entry_category("Unmaintained staging copy: x") == "forgotten_copy"
    assert entry_category("something else") == "not_visible"
    assert build_rootcauses([])["total"] == 0
