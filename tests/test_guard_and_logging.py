import pytest

from catalogpulse.fetch.guard import RobotsPolicy, UrlGuard, UrlNotAllowed
from catalogpulse.logging import redact

GUARD = UrlGuard(["books.toscrape.com"])


@pytest.mark.parametrize("url", [
    "https://books.toscrape.com/index.html",
    "http://books.toscrape.com/catalogue/page-2.html",
    "https://BOOKS.toscrape.com./x",
])
def test_allowlisted_urls_pass(url):
    assert GUARD.check(url) == url


@pytest.mark.parametrize(("url", "reason"), [
    ("https://evil.example/", "host not allowlisted"),
    ("https://books.toscrape.com.evil.example/", "host not allowlisted"),
    ("http://169.254.169.254/latest/meta-data/", "host not allowlisted"),
    ("http://127.0.0.1:5434/", "host not allowlisted"),
    ("file:///etc/passwd", "scheme"),
    ("ftp://books.toscrape.com/", "scheme"),
    ("https://user:pw@books.toscrape.com/", "credentials"),
    ("https://books.toscrape.com:8443/", "port"),
])
def test_disallowed_urls_rejected(url, reason):
    with pytest.raises(UrlNotAllowed, match=reason):
        GUARD.check(url)


def test_redirect_hop_is_validated():
    assert GUARD.resolve_redirect("https://books.toscrape.com/a", "/b") == "https://books.toscrape.com/b"
    with pytest.raises(UrlNotAllowed):
        GUARD.resolve_redirect("https://books.toscrape.com/a", "http://localhost/admin")


def test_empty_allowlist_refused():
    with pytest.raises(ValueError):
        UrlGuard([])


def test_robots_states():
    p = RobotsPolicy("CatalogPulse/0.1")
    p.load(404, None)
    assert p.state == "absent" and p.allows("https://books.toscrape.com/anything")

    p.load(200, "User-agent: *\nDisallow: /private/\nCrawl-delay: 2\n")
    assert p.state == "parsed"
    assert p.allows("https://books.toscrape.com/catalogue/x")
    assert not p.allows("https://books.toscrape.com/private/x")
    assert p.crawl_delay() == 2.0

    p.load(503, None)
    assert p.state == "unreachable" and not p.allows("https://books.toscrape.com/")
    p.load(None, None)  # transport failure
    assert not p.allows("https://books.toscrape.com/")


def test_redaction():
    assert redact("postgresql://app:s3cr3t@db/x") == "postgresql://app:***@db/x"
    assert redact("Authorization: Bearer abc.def-ghi") == "Authorization: ***"
    assert redact("Bearer abc.def") == "Bearer ***"
    assert redact("url?token=abcd&page=2") == "url?token=***&page=2"
    assert redact({"api_key": "zzz", "nested": ["password=hunter2"], "n": 3}) == {
        "api_key": "***", "nested": ["password=***"], "n": 3}
    assert redact("price £51.77, page 2") == "price £51.77, page 2"
