"""tools.forensics.software: page detection, EOL matching, NVD parsing, affects(), assess(). Offline (respx)."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
import respx

from tools.forensics.software import (
    UNCONFIRMED,
    affects,
    assess,
    components_from_page,
    eol_status,
    known_cves,
)


@pytest.fixture(autouse=True)
def _no_nvd_pacing(monkeypatch):
    """The real NVD pacing (6.5 s between calls) is pointless against mocks."""
    monkeypatch.setattr("tools.forensics.software.NVD_MIN_GAP_S", 0.0)


EOL = "https://endoflife.date/api/"
TODAY = date(2026, 12, 19)
WP_URL = "https://example.gov.in/"

WP_PAGE = """<html><head>
<meta name="generator" content="WordPress 5.0.3" />
<link rel='stylesheet' href='/wp-content/plugins/contact-form-7/includes/css/extra.css' />
<link rel='stylesheet' href='/wp-content/plugins/revslider/public/assets/css/settings.css?ver=4.6' />
<link rel='stylesheet' href='/wp-content/plugins/contact-form-7/includes/css/styles.css?ver=5.1.4' />
<link rel='stylesheet' href='/wp-content/themes/twentytwenty/style.css?ver=1.2' />
<script src='/wp-includes/js/jquery/jquery.js?ver=3.4.1'></script>
<script src='/wp-includes/js/jquery/jquery-migrate.min.js?ver=3.0.1'></script>
<script src='/wp-includes/js/wp-emoji-release.min.js?ver=5.0.3'></script>
</head><body>hello</body></html>"""
WP_HEADERS = {"X-Powered-By": "PHP/7.2.34", "Server": "Apache/2.4.29 (Ubuntu)"}

NVD_WP = {
    "vulnerabilities": [
        {
            "cve": {
                "id": "CVE-2019-0001",
                "published": "2019-02-01T10:00:00.000",
                "configurations": [{"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": "cpe:2.3:a:wordpress:wordpress:*:*:*:*:*:*:*:*", "versionEndExcluding": "5.0.1"}]}]}],
                "descriptions": [
                    {"lang": "es", "value": "Descripcion en espanol"},
                    {"lang": "en", "value": "WordPress before 5.0.1 allows remote code execution."},
                ],
                "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL"}}]},
            }
        },
        {
            "cve": {
                "id": "CVE-2020-0002",
                "published": "2020-05-05T00:00:00.000",
                "configurations": [{"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": "cpe:2.3:a:wordpress:wordpress:*:*:*:*:*:*:*:*", "versionStartIncluding": "5.0", "versionEndIncluding": "5.0"}]}]}],
                "descriptions": [{"lang": "en", "value": "Cross-site scripting in WordPress 5.0 core."}],
                "metrics": {"cvssMetricV2": [{"cvssData": {"baseScore": 4.3}, "baseSeverity": "MEDIUM"}]},
            }
        },
        {
            "cve": {
                "id": "CVE-2018-0003",
                "published": "2018-01-01T00:00:00.000",
                "descriptions": [{"lang": "en", "value": "** REJECT ** WordPress issue."}],
                "metrics": {},
            }
        },
    ]
}

NVD_PLUGIN = {
    "vulnerabilities": [
        {  # kept: "before 4.6" covers 4.5
            "cve": {
                "id": "CVE-2017-1111",
                "published": "2017-01-01T00:00:00.000",
                "descriptions": [
                    {"lang": "en", "value": "The revslider plugin for WordPress before 4.6 allows RFI."}
                ],
                "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 7.5, "baseSeverity": "HIGH"}}]},
            }
        },
        {  # kept with the unconfirmed suffix: no version range in the text
            "cve": {
                "id": "CVE-2018-2222",
                "published": "2018-01-01T00:00:00.000",
                "descriptions": [
                    {"lang": "en", "value": "The revslider plugin for WordPress has unauthenticated XSS."}
                ],
                "metrics": {"cvssMetricV2": [{"cvssData": {"baseScore": 5.0}, "baseSeverity": "MEDIUM"}]},
            }
        },
        {  # dropped: "through 4.0" does not cover 4.5
            "cve": {
                "id": "CVE-2016-3333",
                "published": "2016-01-01T00:00:00.000",
                "descriptions": [{"lang": "en", "value": "revslider through 4.0 allows SQL injection."}],
                "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.1, "baseSeverity": "CRITICAL"}}]},
            }
        },
        {  # dropped: does not name the slug
            "cve": {
                "id": "CVE-2019-4444",
                "published": "2019-01-01T00:00:00.000",
                "descriptions": [{"lang": "en", "value": "Some other plugin before 9.0 is broken."}],
                "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.9, "baseSeverity": "CRITICAL"}}]},
            }
        },
    ]
}


def _nvd_router(request: httpx.Request) -> httpx.Response:
    params = request.url.params
    if "virtualMatchString" in params:
        cpe = params["virtualMatchString"]
        return httpx.Response(200, json=NVD_WP if ":wordpress:wordpress:" in cpe else {"vulnerabilities": []})
    if params.get("keywordSearch", "").startswith("revslider "):
        return httpx.Response(200, json=NVD_PLUGIN)
    return httpx.Response(200, json={"vulnerabilities": []})


# --- components_from_page ----------------------------------------------------------------------------------------


def test_wordpress_page_detects_cms_plugins_themes_jquery_php_and_apache():
    comps = components_from_page(WP_PAGE, WP_HEADERS)
    by = {(c.kind, c.name): c for c in comps}

    assert by[("cms", "wordpress")].version == "5.0.3"
    assert by[("cms", "wordpress")].evidence == "meta generator: WordPress 5.0.3"
    assert by[("plugin", "revslider")].version == "4.6"
    assert by[("plugin", "revslider")].evidence.startswith("asset /wp-content/plugins/revslider/")
    # The versionless asset comes first in the page; the versioned one must still win.
    assert by[("plugin", "contact-form-7")].version == "5.1.4"
    assert by[("theme", "twentytwenty")].version == "1.2"
    assert by[("library", "jquery")].version == "3.4.1"
    assert by[("language", "php")].version == "7.2.34"
    assert by[("server", "apache")].version == "2.4.29"
    assert ("library", "jquery-migrate") not in by
    assert len(comps) == len(by)  # one component per (kind, name)


def test_wordpress_core_version_without_generator_ignores_bundled_jquery():
    html = (
        '<link rel="stylesheet" href="/wp-includes/css/dashicons.min.css?ver=6.4.2">'
        '<script src="/wp-includes/js/jquery/jquery.js?ver=3.7.1"></script>'
    )
    by = {(c.kind, c.name): c for c in components_from_page(html, {})}
    assert by[("cms", "wordpress")].version == "6.4.2"
    assert by[("cms", "wordpress")].evidence.startswith("core asset /wp-includes/css/dashicons")
    assert by[("library", "jquery")].version == "3.7.1"


def test_joomla_and_drupal_generators_and_asset_hints():
    joomla = components_from_page(
        '<meta name="generator" content="Joomla! - Open Source Content Management" />', {}
    )
    assert [(c.kind, c.name, c.version) for c in joomla] == [("cms", "joomla", None)]
    assert joomla[0].evidence == "meta generator: Joomla! - Open Source Content Management"

    joomla_versioned = components_from_page(
        '<meta name="generator" content="Joomla! 3.9.12 - Open Source" />', {}
    )
    assert joomla_versioned[0].version == "3.9.12"

    drupal = components_from_page('<meta name="Generator" content="Drupal 9 (https://www.drupal.org)" />', {})
    assert [(c.kind, c.name, c.version) for c in drupal] == [("cms", "drupal", "9")]

    drupal_assets = components_from_page('<script src="/sites/default/files/js/js_x.js"></script>', {})
    assert [(c.kind, c.name, c.version) for c in drupal_assets] == [("cms", "drupal", None)]


def test_plain_page_yields_no_components():
    assert components_from_page("<html><body>hello</body></html>", {}) == []


def test_header_lookups_are_case_insensitive():
    comps = components_from_page("", {"x-powered-by": "PHP/8.1.2", "SERVER": "nginx/1.14.0"})
    by = {(c.kind, c.name): c.version for c in comps}
    assert by == {("language", "php"): "8.1.2", ("server", "nginx"): "1.14.0"}

    iis = components_from_page("", {"Server": "Microsoft-IIS/8.5"})
    assert [(c.name, c.version) for c in iis] == [("microsoft-iis", "8.5")]

    lite = components_from_page("", {"Server": "LiteSpeed"})
    assert [(c.name, c.version) for c in lite] == [("litespeed", None)]


def test_aspnet_version_from_header():
    comps = components_from_page("", {"X-Powered-By": "ASP.NET", "X-AspNet-Version": "4.0.30319"})
    assert [(c.kind, c.name, c.version) for c in comps] == [("language", "asp.net", "4.0.30319")]


# --- eol_status -------------------------------------------------------------------------------------------------


async def test_eol_past_date_is_eol_and_future_date_is_not():
    rows = [
        {"cycle": "7.2", "eol": "2020-11-30", "latest": "7.2.34"},
        {"cycle": "8.1", "eol": "2026-12-31", "latest": "8.1.30"},
    ]
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(EOL + "php.json").mock(return_value=httpx.Response(200, json=rows))
        old = await eol_status("php", "7.2.34", today=TODAY)
        new = await eol_status("php", "8.1.2", today=TODAY)
    assert (old.cycle, old.eol, old.eol_date, old.latest) == ("7.2", True, "2020-11-30", "7.2.34")
    assert (new.cycle, new.eol, new.eol_date) == ("8.1", False, "2026-12-31")


async def test_eol_boolean_field_and_major_only_cycle():
    rows = [
        {"cycle": "9", "eol": True, "latest": "9.5.11"},
        {"cycle": "10", "eol": False, "latest": "10.1.0"},
    ]
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(EOL + "drupal.json").mock(return_value=httpx.Response(200, json=rows))
        nine = await eol_status("drupal", "9.5.11", today=TODAY)
        ten = await eol_status("drupal", "10.1.0", today=TODAY)
    assert (nine.cycle, nine.eol, nine.eol_date) == ("9", True, None)
    assert (ten.cycle, ten.eol) == ("10", False)


async def test_eol_maps_apache_to_apache_http_server_and_wordpress_minor_cycle():
    with respx.mock(assert_all_mocked=True) as rx:
        apache = rx.get(EOL + "apache-http-server.json").mock(
            return_value=httpx.Response(200, json=[{"cycle": "2.4", "eol": False, "latest": "2.4.62"}])
        )
        wp = rx.get(EOL + "wordpress.json").mock(
            return_value=httpx.Response(
                200,
                json=[
                    {"cycle": "6.4", "eol": "2027-06-01", "latest": "6.4.3"},
                    {"cycle": "6.3", "eol": "2025-01-01"},
                ],
            )
        )
        server = await eol_status("apache", "2.4.29", today=TODAY)
        cms = await eol_status("wordpress", "6.4.2", today=TODAY)
    assert apache.called and wp.called
    assert (server.product, server.cycle, server.eol) == ("apache", "2.4", False)
    assert (cms.cycle, cms.eol, cms.eol_date) == ("6.4", False, "2027-06-01")


async def test_eol_untracked_product_makes_no_request():
    with respx.mock(assert_all_mocked=True, assert_all_called=False):
        result = await eol_status("phpbb", "3.2", today=TODAY)
    assert result.error == "not tracked"
    assert result.eol is None


async def test_eol_results_are_cached_per_product():
    rows = [{"cycle": "7.2", "eol": "2020-11-30"}]
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(EOL + "php.json").mock(return_value=httpx.Response(200, json=rows))
        await eol_status("php", "7.2.1", today=TODAY)
        again = await eol_status("php", "7.2.1", today=TODAY)
    assert route.call_count == 1
    assert again.eol is True


async def test_eol_no_matching_cycle_and_http_error_are_reported_not_raised():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.get(EOL + "php.json").mock(
            return_value=httpx.Response(200, json=[{"cycle": "7.2", "eol": "2020-11-30"}])
        )
        rx.get(EOL + "nginx.json").mock(return_value=httpx.Response(404))
        no_cycle = await eol_status("php", "5.6.40", today=TODAY)
        missing = await eol_status("nginx", "1.14.0", today=TODAY)
    assert no_cycle.error == "no matching cycle"
    assert missing.error is not None and "404" in missing.error


async def test_eol_network_error_is_reported_not_raised():
    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.get(EOL + "php.json").mock(side_effect=httpx.ConnectError("unreachable"))
        result = await eol_status("php", "7.2.34", today=TODAY)
    assert route.call_count == 2  # one retry
    assert result.error is not None and "unreachable" in result.error


# --- affects ----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "version", "expected"),
    [
        ("Cross-site scripting before 4.6 allows attackers to inject script.", "4.5", True),
        ("Cross-site scripting before 4.6 allows attackers to inject script.", "4.6", False),
        ("Prior to 2.0.1 the plugin is vulnerable.", "2.0", True),
        ("Versions up to and including 1.2.3 are affected.", "1.2.3", True),
        ("Versions up to and including 1.2.3 are affected.", "1.2.4", False),
        ("Versions <= 3.1 are vulnerable.", "3.1.0", True),
        ("The plugin through 3.1 allows SQL injection.", "3.2", False),
        ("The plugin through 3.1 allows SQL injection.", "3.1", True),
        ("Versions from 3.0 through 3.5 are affected.", "2.0", False),
        ("Versions from 3.0 through 3.5 are affected.", "3.4", True),
        ("Versions 1.0 and earlier are affected.", "1.0.1", False),
        ("Versions 1.0 and earlier are affected.", "0.9", True),
        ("Stored XSS in the settings page.", "4.0", None),
        ("Before 4.0 there is a bug.", "x.y", None),
    ],
)
def test_affects_reads_version_ranges(text: str, version: str, expected: bool | None):
    assert affects(text, version) is expected


# --- known_cves -------------------------------------------------------------------------------------------------


async def test_known_cves_cpe_query_parses_nvd_and_drops_rejected():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["virtualMatchString"])
        return httpx.Response(200, json=NVD_WP)

    with respx.mock(assert_all_mocked=True) as rx:
        route = rx.route(host="services.nvd.nist.gov").mock(side_effect=handler)
        cves = await known_cves("cms", "wordpress", "5.0")
        again = await known_cves("cms", "wordpress", "5.0")
    assert seen == ["cpe:2.3:a:wordpress:wordpress:5.0"]
    assert route.call_count == 1  # second call served from the cache
    assert again == cves
    assert [c.id for c in cves] == ["CVE-2019-0001", "CVE-2020-0002"]  # highest CVSS first; REJECT dropped
    assert [c.cvss for c in cves] == [9.8, 4.3]
    assert [c.severity for c in cves] == ["CRITICAL", "MEDIUM"]
    assert cves[0].published == "2019-02-01T10:00:00.000"
    assert cves[0].summary == "WordPress before 5.0.1 allows remote code execution."


async def test_known_cves_limit_and_joomla_cpe_escaping():
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["virtualMatchString"])
        return httpx.Response(200, json=NVD_WP)

    with respx.mock(assert_all_mocked=True) as rx:
        rx.route(host="services.nvd.nist.gov").mock(side_effect=handler)
        top = await known_cves("cms", "wordpress", "5.0", limit=1)
        await known_cves("cms", "joomla", "3.9.12")
    assert [c.id for c in top] == ["CVE-2019-0001"]
    assert seen[1] == r"cpe:2.3:a:joomla:joomla\!:3.9.12"


async def test_known_cves_long_summary_is_capped_at_220_characters():
    long_item = {
        "cve": {
            "id": "CVE-2021-9999",
            "published": "2021-01-01T00:00:00.000",
            "configurations": [{"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": "cpe:2.3:a:apache:http_server:*:*:*:*:*:*:*:*", "versionEndExcluding": "2.4.30"}]}]}],
            "descriptions": [{"lang": "en", "value": "Long text. " * 60}],
            "metrics": {},
        }
    }
    with respx.mock(assert_all_mocked=True) as rx:
        rx.route(host="services.nvd.nist.gov").mock(
            return_value=httpx.Response(200, json={"vulnerabilities": [long_item]})
        )
        cves = await known_cves("server", "apache", "2.4.29")
    assert len(cves) == 1
    assert len(cves[0].summary) <= 220
    assert cves[0].summary.endswith("...")
    assert cves[0].cvss is None


async def test_known_cves_plugin_keeps_slug_matches_and_applies_version_ranges():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.route(host="services.nvd.nist.gov").mock(side_effect=_nvd_router)
        cves = await known_cves("plugin", "revslider", "4.5")
    ids = [c.id for c in cves]
    assert ids == ["CVE-2017-1111", "CVE-2018-2222"]  # 4.5 is inside "before 4.6"; "through 4.0" is not
    assert not cves[0].summary.endswith(UNCONFIRMED)
    assert cves[1].summary.endswith(UNCONFIRMED)  # no range in the text: kept, marked unconfirmed


async def test_known_cves_plugin_version_outside_range_drops_it():
    with respx.mock(assert_all_mocked=True) as rx:
        rx.route(host="services.nvd.nist.gov").mock(side_effect=_nvd_router)
        cves = await known_cves("plugin", "revslider", "4.7")
    assert [c.id for c in cves] == ["CVE-2018-2222"]


async def test_known_cves_hyphenated_slug_matches_spaced_name():
    item = {
        "cve": {
            "id": "CVE-2020-5555",
            "published": "2020-01-01T00:00:00.000",
            "descriptions": [
                {"lang": "en", "value": "Contact Form 7 before 5.1.5 allows file upload abuse."}
            ],
            "metrics": {},
        }
    }
    with respx.mock(assert_all_mocked=True) as rx:
        rx.route(host="services.nvd.nist.gov").mock(
            return_value=httpx.Response(200, json={"vulnerabilities": [item]})
        )
        cves = await known_cves("plugin", "contact-form-7", "5.1.4")
    assert [c.id for c in cves] == ["CVE-2020-5555"]
    assert not cves[0].summary.endswith(
        UNCONFIRMED
    )  # "before 5.1.5" covers 5.1.4, so the version is confirmed


async def test_known_cves_without_cpe_mapping_makes_no_request():
    with respx.mock(assert_all_mocked=True, assert_all_called=False):
        assert await known_cves("server", "microsoft-iis", "8.5") == []
        assert await known_cves("cms", "wordpress", "") == []


# --- assess -----------------------------------------------------------------------------------------------------


async def test_assess_end_to_end_with_mocked_apis_and_lookup_cap():
    with respx.mock(assert_all_mocked=True) as rx:
        wp_eol = rx.get(EOL + "wordpress.json").mock(
            return_value=httpx.Response(200, json=[{"cycle": "5.0", "eol": "2019-06-01", "latest": "5.0.22"}])
        )
        php_eol = rx.get(EOL + "php.json").mock(
            return_value=httpx.Response(200, json=[{"cycle": "7.2", "eol": "2020-11-30", "latest": "7.2.34"}])
        )
        apache_eol = rx.get(EOL + "apache-http-server.json").mock(
            return_value=httpx.Response(200, json=[{"cycle": "2.4", "eol": False, "latest": "2.4.62"}])
        )
        nvd = rx.route(host="services.nvd.nist.gov").mock(side_effect=_nvd_router)
        report = await assess(WP_URL, WP_PAGE, WP_HEADERS)

    assert wp_eol.called and php_eol.called and apache_eol.called
    # Six lookups fit the cap: wordpress, revslider, contact-form-7, php, apache, twentytwenty. jQuery is cut.
    assert nvd.call_count == 6
    assert any("jquery" in e and "skipped" in e for e in report.errors)
    assert not any("EOL" in e for e in report.errors)  # every EOL call succeeded

    by_name = {e.component.name: e for e in report.exposures}
    assert by_name["php"].eol is not None and by_name["php"].eol.eol is True
    assert by_name["apache"].eol is not None and by_name["apache"].eol.eol is False
    assert by_name["wordpress"].eol is not None and by_name["wordpress"].eol.cycle == "5.0"
    # WordPress 5.0.3: CVE-2019-0001 only affects versions before 5.0.1 and CVE-2020-0002 only 5.0, so neither
    # applies; NVD's loose CPE match returned them, and the range check correctly drops them.
    assert by_name["wordpress"].max_cvss is None
    # The page runs revslider 4.6: "before 4.6" does not cover it, so only the unconfirmed CVE remains.
    assert [c.id for c in by_name["revslider"].cves] == ["CVE-2018-2222"]
    assert by_name["revslider"].max_cvss == 5.0
    assert by_name["jquery"].cves == [] and by_name["jquery"].max_cvss is None
    assert by_name["revslider"].eol is None  # plugins have no EOL track
    assert len(report.exposures) == len(report.components)


async def test_assess_survives_network_failures_and_records_errors():
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as rx:
        rx.route(host="endoflife.date").mock(side_effect=httpx.ConnectError("unreachable"))
        rx.route(host="services.nvd.nist.gov").mock(side_effect=httpx.ConnectError("unreachable"))
        report = await assess(WP_URL, WP_PAGE, WP_HEADERS)
    assert report.components
    assert len(report.exposures) == len(report.components)
    assert any("endoflife.date" in e for e in report.errors)
    assert any("NVD" in e for e in report.errors)
    assert all(e.max_cvss is None for e in report.exposures)


async def test_assess_budget_exhaustion_keeps_components_and_reports_unfinished():
    with respx.mock(assert_all_mocked=True, assert_all_called=False) as rx:
        rx.route().mock(return_value=httpx.Response(200, json=[]))
        report = await assess(WP_URL, WP_PAGE, WP_HEADERS, budget_s=0)
    assert report.components
    assert len(report.exposures) == len(report.components)
    assert any("unfinished" in e for e in report.errors)


async def test_assess_without_versions_makes_no_requests():
    with respx.mock(assert_all_mocked=True, assert_all_called=False):
        report = await assess("https://example.gov.in/", "<html></html>", {})
    assert report.components == [] and report.exposures == [] and report.errors == []


def test_in_configured_range_uses_nvds_own_version_bounds():
    from tools.forensics.software import in_configured_range

    def item(**rng):
        crit = "cpe:2.3:a:jquery:jquery:*:*:*:*:*:*:*:*"
        return {"cve": {"configurations": [{"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": crit, **rng}]}]}]}}

    # CVE-2014-6071-style range (1.x only) must not match jQuery 3.6.0 (the Dec 2026 false alarm).
    assert in_configured_range(item(versionStartIncluding="1.4.2", versionEndIncluding="1.11.1"),
                               "jquery", "jquery", "3.6.0") is False
    assert in_configured_range(item(versionEndExcluding="3.5.0"), "jquery", "jquery", "3.4.1") is True
    assert in_configured_range(item(), "jquery", "jquery", "3.6.0") is False  # unbounded "*" is too vague
    assert in_configured_range({"cve": {}}, "jquery", "jquery", "3.6.0") is None
