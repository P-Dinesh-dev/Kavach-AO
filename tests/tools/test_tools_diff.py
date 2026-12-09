"""tools.diff: visible text, outbound domains, hidden spam blocks (Banpur pattern), compare. Offline."""

from __future__ import annotations

from tools.diff import compare, hidden_spam_blocks, outbound_domains, visible_text
from tools.models import FetchResult

BANPUR_HTML = """
<html><head><title>Sujog Portal - Banpur</title></head>
<body>
  <h1>Sujog Portal</h1>
  <p>Welcome to the Banpur municipal portal.</p>
  <div class="sponsor" style="position:absolute;left:-9999px">
    <a href="https://slot-gacor.example.com/">togel slot</a>
  </div>
</body></html>
"""


def test_banpur_hidden_sponsor_block_is_detected():
    blocks = hidden_spam_blocks(BANPUR_HTML)
    assert len(blocks) == 1
    assert "left:-9999px" in blocks[0]
    assert "togel slot" in blocks[0]


def test_visible_text_excludes_hidden_spam_and_scripts():
    html = BANPUR_HTML + "<script>var x = 'gacor';</script><style>p{color:red}</style>"
    text = visible_text(html)
    assert "Welcome to the Banpur municipal portal." in text
    assert "togel" not in text
    assert "gacor" not in text
    assert "color:red" not in text


def test_ordinary_hidden_menu_is_not_flagged():
    html = '<html><body><div style="display:none">Main menu and login links</div></body></html>'
    assert hidden_spam_blocks(html) == []


def test_hidden_block_with_five_external_links_is_flagged_even_without_spam_words():
    links = "".join(f'<a href="https://site{i}.example.org/">site {i}</a>' for i in range(5))
    html = f'<html><body><div style="visibility:hidden">{links}</div></body></html>'
    blocks = hidden_spam_blocks(html)
    assert len(blocks) == 1


def test_visible_sponsor_block_needs_spam_content_to_be_flagged():
    plain = '<html><body><div class="sponsor"><a href="https://brand.example.com/">Our sponsor</a></div></body></html>'
    assert hidden_spam_blocks(plain) == []
    spam = '<html><body><div class="sponsor"><a href="https://x.example.com/">rummy bonus</a></div></body></html>'
    assert len(hidden_spam_blocks(spam)) == 1


def test_nested_hidden_elements_are_reported_once_at_the_outer_level():
    html = (
        '<html><body><div style="display:none"><div style="display:none">'
        '<a href="https://x.example.com/">togel</a></div></div></body></html>'
    )
    assert len(hidden_spam_blocks(html)) == 1


def test_outbound_domains_are_registrable_and_exclude_own_domain():
    html = """
    <a href="/about">about</a>
    <a href="https://www.health.wb.gov.in/x">same site</a>
    <a href="https://casino-site.example.org/play">play</a>
    <a href="//cdn.other.net/x.js">protocol relative</a>
    <a href="mailto:a@b.c">mail</a>
    <script src="https://tracker.example.org/t.js"></script>
    """
    domains = outbound_domains(html, "https://health.wb.gov.in/")
    assert domains == ["example.org", "other.net"]


def _fetch(url: str, html: str, title: str = "") -> FetchResult:
    return FetchResult(url=url, profile="desktop", final_url=url, status=200, html=html, title=title)


def test_compare_identical_pages_are_similar_and_report_no_new_links():
    a = _fetch("https://health.wb.gov.in/", "<html><body><p>Notice board for staff</p></body></html>", "Home")
    b = _fetch("https://health.wb.gov.in/", "<html><body><p>Notice board for staff</p></body></html>", "Home")
    result = compare(a, b)
    assert result.similarity == 1.0
    assert result.new_link_domains_b == []
    assert result.final_host_a == result.final_host_b == "health.wb.gov.in"


def test_compare_reports_hidden_spam_and_new_outbound_domains_in_b():
    a = _fetch("https://sujogportal.odisha.gov.in/banpur", "<html><body><p>Welcome to Banpur</p></body></html>")
    b = _fetch("https://sujogportal.odisha.gov.in/banpur", BANPUR_HTML, "Sujog Portal - Banpur")
    result = compare(a, b)
    assert "togel" in result.spam_terms_b
    assert result.spam_terms_a == []
    assert "example.com" in result.new_link_domains_b
    assert result.title_b == "Sujog Portal - Banpur"
    assert "spam terms in B" in result.summary


def test_compare_one_side_empty_gives_zero_similarity():
    a = _fetch("https://a.gov.in/", "")
    b = _fetch("https://a.gov.in/", "<html><body>Hello there</body></html>")
    assert compare(a, b).similarity == 0.0


def test_hidden_menu_with_own_links_is_not_a_link_farm():
    """rbi.org.in: a collapsed accordion menu (display:none) full of the site's own links."""
    from tools.diff import hidden_spam_blocks

    links = "".join(f'<li><a href="https://www.rbi.org.in/scripts/p{i}.aspx">Page {i}</a></li>' for i in range(12))
    official = "".join(f'<li><a href="https://dea.gov.in/p{i}">Ministry {i}</a></li>' for i in range(6))
    html = f'<html><body><div class="accordionContent" style="display: none;"><ul>{links}{official}</ul></div></body></html>'
    assert hidden_spam_blocks(html, "https://www.rbi.org.in/") == []


def test_hidden_block_of_foreign_links_is_still_flagged():
    from tools.diff import hidden_spam_blocks

    links = "".join(f'<a href="https://site{i}.example/">x</a>' for i in range(6))
    html = f'<html><body><div style="position:absolute;left:-9999px">{links}</div></body></html>'
    assert len(hidden_spam_blocks(html, "https://college.ac.in/")) == 1


def test_hidden_menu_linking_own_subdomains_is_not_a_link_farm():
    """rbi.org.in: hidden menus link to rbidocs.rbi.org.in, the site's own document subdomain."""
    from tools.diff import hidden_spam_blocks

    links = "".join(f'<a href="https://rbidocs.rbi.org.in/rdocs/{i}.pdf">doc</a>' for i in range(8))
    html = f'<html><body><div style="display:none">{links}</div></body></html>'
    assert hidden_spam_blocks(html, "https://www.rbi.org.in/") == []
