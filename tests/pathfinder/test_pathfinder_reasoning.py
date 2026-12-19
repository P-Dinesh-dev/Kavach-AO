"""Pathfinder reasoning on findings shaped like the real ciet.ncert.gov.in scan (Dec 2026)."""

from agents.pathfinder.reasoning import analyse, classify, hacked_hosts, mechanism, spam_kit, spam_urls

SITE = "ciet.ncert.gov.in"

CLOAK = {
    "agent": "chameleon", "kind": "redirect_hijack", "severity": 85,
    "url": "https://ciet.ncert.gov.in/betting/maxwin",
    "summary": "Phone visitors arriving from Google are redirected to tez7.vip",
    "data": {"profiles": {
        "desktop": {"title": "Just a moment...", "status": 200, "final_url": "https://ciet.ncert.gov.in/betting/maxwin",
                    "spam_terms": []},
        "googlebot": {"title": "maxwin - Apps on Google Play", "status": 200,
                      "final_url": "https://ciet.ncert.gov.in/betting/maxwin", "spam_terms": ["maxwin", "rummy"]},
        "mobile_google": {"title": "TEZ7", "status": 200,
                          "final_url": "https://tez7.vip/_play.html?referrer=6368616e6e656c2533446d656c6f303031",
                          "spam_terms": []},
    }},
}
INDEXED = {
    "agent": "librarian", "kind": "indexed_spam", "severity": 85, "url": "https://ciet.ncert.gov.in/",
    "summary": "Google has 4 spam pages indexed; 2 still answer.",
    "data": {"pages": [
        {"url": "https://ciet.ncert.gov.in/betting/maxwin", "live": True, "title": "maxwin - Apps on Google Play - ncert"},
        {"url": "https://ciet.ncert.gov.in/aviator/maxwin-day", "live": False,
         "title": "aviator maxwin day - Apps on Google Play - ncert"},
        {"url": "https://ciet.ncert.gov.in/betting/trust-score", "live": False,
         "title": "betting trust score - Apps on Google Play - ncert"},
        {"url": "https://www.ciet.ncert.gov.in/teen-patti/maxwin", "live": True,
         "title": "teen patti - Apps on Google Play - ncert"},
    ]},
}
TOKEN = {"agent": "librarian", "kind": "ownership_token", "severity": 60, "summary": "planted verification", "data": {}}


def test_spam_urls_and_hosts():
    urls = spam_urls([CLOAK, INDEXED])
    assert urls[0] == "https://ciet.ncert.gov.in/betting/maxwin"
    assert len(urls) == 4
    assert hacked_hosts(SITE, [CLOAK, INDEXED]) == ["ciet.ncert.gov.in", "www.ciet.ncert.gov.in"]


def test_spam_kit_finds_the_title_template_prefixes_and_destination():
    kit = spam_kit([CLOAK, INDEXED])
    assert kit["title_template"] == "Apps on Google Play"
    assert kit["path_prefixes"] == ["betting"]
    assert kit["destinations"] == ["tez7.vip"]


def test_mechanism_sees_server_side_cloaking_redirects_and_doorways():
    lines, facts = mechanism([CLOAK, INDEXED], spam_kit([CLOAK, INDEXED]))
    assert facts["ua_cloak"] and facts["referrer_redirect"] and facts["doorway"] and facts["normal_404"]
    assert any("on the server" in line for line in lines)


def test_full_analysis_for_a_cloaked_wordpress_site_with_a_vulnerable_plugin():
    software = {
        "components": [{"kind": "cms", "name": "wordpress", "version": "5.0", "evidence": "meta generator"},
                       {"kind": "plugin", "name": "revslider", "version": "4.6", "evidence": "asset path"}],
        "exposures": [
            {"component": {"kind": "plugin", "name": "revslider", "version": "4.6", "evidence": "asset path"},
             "eol": None, "max_cvss": 9.8,
             "cves": [{"id": "CVE-2014-9734", "cvss": 9.8, "summary": "arbitrary file download"}]},
            {"component": {"kind": "language", "name": "php", "version": "5.6.40", "evidence": "X-Powered-By"},
             "eol": {"eol": True, "cycle": "5.6", "eol_date": "2018-12-31"}, "max_cvss": None, "cves": []},
        ],
    }
    rc = analyse(
        SITE, [CLOAK, INDEXED, TOKEN], software=software,
        timeline={"first_seen": "2026-03-01", "days_hidden": 290},
        roles={"ciet.ncert.gov.in": {"role": "main", "reason": ""}},
        hosting={"ciet.ncert.gov.in": {"ips": ["1.2.3.4"], "asn_org": "NIC"}},
        shared={"ip:1.2.3.4": [SITE, "other.gov.in"]},
        history=[{"level": "red"}],
    )
    assert rc.compromise_type == "server_compromise"
    assert rc.entry[0].vector == "Known vulnerability in revslider 4.6"
    assert rc.entry[0].confidence == "high"
    assert any("CVE-2014-9734" in e for e in rc.entry[0].evidence)
    assert {"hidden_by_cloaking", "attacker_search_console", "long_dwell", "partly_cleaned", "unmaintained_stack"} <= set(rc.flags)
    assert any("wp-content/uploads" in loc for loc in rc.malware_location)
    assert any(c.vector.startswith("Shared server") for c in rc.entry)
    assert rc.systemic_keys["ip"] == ["1.2.3.4"] and rc.systemic_keys["destination"] == ["tez7.vip"]
    assert rc.checklist[0].startswith("Take a full backup")


def test_classification_rules():
    roles_panel = {"webmail.atri.edu.in": "service_panel"}
    assert classify([], {"ua_cloak": False}, roles_panel) == "hosting_account"
    stale = [{"kind": "indexed_spam", "data": {"pages": [{"url": "https://x.gov.in/a/b", "live": False}]}}]
    assert classify(stale, {}, {}) == "stale_index"
    takeover = [{"kind": "dangling_subdomain", "data": {}}]
    assert classify(takeover, {}, {}) == "subdomain_takeover"
    search = [{"kind": "injected_spam", "url": "https://x.gov.in/search?q=slot+gacor", "data": {}}]
    assert classify(search, {"visible_injection": True}, {}) == "feature_abuse"


def test_no_evidence_means_no_invented_cause():
    rc = analyse("x.gov.in", [])
    assert rc.compromise_type == "unknown"
    assert rc.entry[0].vector == "Not visible from outside" and rc.entry[0].confidence == "low"


def test_reinfection_is_flagged_from_history():
    rc = analyse(SITE, [CLOAK], history=[{"level": "red"}, {"level": "green"}, {"level": "red"}])
    assert "reinfected" in rc.flags


def test_a_browser_library_is_never_the_way_in():
    software = {"components": [{"kind": "library", "name": "jquery", "version": "3.6.0", "evidence": "asset"}],
                "exposures": [{"component": {"kind": "library", "name": "jquery", "version": "3.6.0", "evidence": "x"},
                               "eol": None, "max_cvss": 9.0,
                               "cves": [{"id": "CVE-2014-6071", "cvss": 9.0, "summary": "xss"}]}]}
    rc = analyse(SITE, [CLOAK], software=software)
    assert not any("jquery" in c.vector.lower() for c in rc.entry)
