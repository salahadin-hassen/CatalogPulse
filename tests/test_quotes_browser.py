"""Playwright connector tests. A real headless browser renders JavaScript pages;
all responses are served from local fixtures by intercepting requests for the
allowlisted host, so nothing touches the network and results are deterministic."""

import csv
import json
import os

import httpx
import pytest
from lxml import html as lxml_html

from catalogpulse import cli
from catalogpulse.browser.extractor import QuoteExtractor
from catalogpulse.browser.output import CSV_COLUMNS, write_csv, write_json
from catalogpulse.browser.quotes import normalize_quote_text, normalize_tags
from catalogpulse.config import Settings
from tests.conftest import ROOT

pytestmark = pytest.mark.browser

BASE = "https://quotes.toscrape.com"
REAL_PAGE = (ROOT / "tests/fixtures/quotes_toscrape/js-page-1.html").read_text(encoding="utf-8")
# Minimal stand-in for the jQuery the real page loads ($.map is all it uses).
JQUERY_SHIM = "window.$ = { map: function (a, f) { return a.map(f); } };"
SETTINGS = Settings(browser_channel=os.environ.get("CATALOGPULSE_BROWSER_CHANNEL") or None,
                    browser_nav_timeout_s=5, browser_render_timeout_s=1.5, backoff_base_s=0.01)


def js_page(quotes: list[dict], next_href: str | None, extra_head: str = "") -> str:
    """Same technique as the real site: data array + document.write after load."""
    nav = f'<li class="next"><a href="{next_href}">Next</a></li>' if next_href else ""
    return f"""<!DOCTYPE html><html><head><meta charset="UTF-8">{extra_head}</head><body>
<script src="/static/jquery.js"></script>
<script>
  var data = {json.dumps(quotes)};
  for (var i in data) {{
    var d = data[i];
    var tags = $.map(d['tags'] || [], function (t) {{ return "<a class='tag'>" + t + "</a>"; }}).join(" ");
    var author = d['author'] === null ? ""
      : "<span>by <small class='author'>" + d['author'] + "</small></span>";
    var text = d['text'] === null ? "" : "<span class='text'>" + d['text'] + "</span>";
    document.write("<div class='quote'>" + text + author + "<div class='tags'>Tags: " + tags + "</div></div>");
  }}
</script>
<nav><ul class="pager">{nav}</ul></nav></body></html>"""


def q(i: int, **kw) -> dict:
    base = {"text": f"“Quote number {i}.”", "author": f"Author {i % 3}", "tags": [f"t{i}", "shared"]}
    base.update(kw)
    return base


class Site:
    def __init__(self, pages: dict[str, tuple[int, str | bytes, dict]] | None = None):
        js = {"content-type": "application/javascript"}
        self.pages = {f"{BASE}/static/jquery.js": (200, JQUERY_SHIM, js)}
        self.pages.update(pages or {})
        self.hits: list[str] = []

    def add(self, path: str, body: str, status: int = 200, headers: dict | None = None):
        html = {"content-type": "text/html; charset=utf-8"}
        self.pages[BASE + path] = (status, body, {**html, **(headers or {})})

    def __call__(self, url: str):
        self.hits.append(url)
        return self.pages.get(url)


def paged_site(n_pages: int, per_page: int = 3) -> Site:
    site = Site()
    for p in range(1, n_pages + 1):
        path = "/js/" if p == 1 else f"/js/page/{p}/"
        nxt = f"/js/page/{p + 1}/" if p < n_pages else None
        site.add(path, js_page([q((p - 1) * per_page + i) for i in range(1, per_page + 1)], nxt))
    return site


async def no_sleep(_s: float) -> None:
    return None


def robots(status: int = 404, body: str = "") -> httpx.MockTransport:
    return httpx.MockTransport(lambda r: httpx.Response(status, text=body))


def extractor(site: Site, *, robots_transport=None, max_retries: int = 1) -> QuoteExtractor:
    return QuoteExtractor(SETTINGS, responder=site, robots_transport=robots_transport or robots(),
                          sleep=no_sleep, max_retries=max_retries)


# ---------------------------------------------------------------- pure helpers

def test_normalizers():
    assert normalize_quote_text("  “The world as we have created it.” ") == "The world as we have created it."
    assert normalize_quote_text("No marks") == "No marks"
    assert normalize_quote_text("“”") is None
    assert normalize_quote_text(None) is None
    assert normalize_tags([" life ", "life", "", "humor"]) == ["life", "humor"]


def test_saved_page_has_no_quotes_without_javascript():
    """Proves the connector is needed: static parsing finds zero quote elements."""
    doc = lxml_html.fromstring(REAL_PAGE)
    assert doc.xpath('//div[@class="quote"]') == []
    assert "document.write" in REAL_PAGE


# ---------------------------------------------------------------- browser runs

async def test_renders_real_saved_page():
    site = Site()
    site.add("/js/", REAL_PAGE)
    r = await extractor(site).run_async(max_pages=1)
    assert r.status == "succeeded", r.errors
    assert len(r.quotes) == 10 and r.stop_reason == "page_limit"
    first = r.quotes[0]
    assert first.author == "Albert Einstein"
    assert first.text.startswith("The world as we have created it is a process of our thinking.")
    assert first.tags == ["change", "deep-thoughts", "thinking", "world"]
    assert str(first.page_url) == f"{BASE}/js/" and first.position == 1 and first.page_number == 1
    assert first.extracted_at.tzinfo is not None
    assert r.quotes[1].author == "J.K. Rowling" and r.quotes[1].tags == ["abilities", "choices"]
    assert [x.position for x in r.quotes] == list(range(1, 11))
    assert r.robots == "absent"


async def test_pagination_multiple_quotes_per_page():
    site = paged_site(3, per_page=4)
    r = await extractor(site).run_async(max_pages=10)
    assert r.status == "succeeded" and r.stop_reason == "last_page"
    assert r.pages_visited == [f"{BASE}/js/", f"{BASE}/js/page/2/", f"{BASE}/js/page/3/"]
    assert len(r.quotes) == 12
    assert [(x.page_number, x.position) for x in r.quotes][:5] == [(1, 1), (1, 2), (1, 3), (1, 4), (2, 1)]
    assert r.quotes[4].text == "Quote number 5." and str(r.quotes[4].page_url) == f"{BASE}/js/page/2/"


async def test_page_limit_is_enforced():
    site = paged_site(5)
    r = await extractor(site).run_async(max_pages=2)
    assert r.stop_reason == "page_limit" and len(r.pages_visited) == 2 and len(r.quotes) == 6
    assert f"{BASE}/js/page/3/" not in site.hits
    with pytest.raises(ValueError):
        await extractor(site).run_async(max_pages=0)
    with pytest.raises(ValueError):
        await extractor(site).run_async(max_pages=101)


async def test_missing_fields_are_rejected_and_empty_tags_allowed():
    site = Site()
    site.add("/js/", js_page([q(1), q(2, author=None), q(3, text=None), q(4, tags=[]),
                              q(5, author="  ")], None))
    r = await extractor(site).run_async()
    assert r.status == "partial"
    assert [x.text for x in r.quotes] == ["Quote number 1.", "Quote number 4."]
    assert r.quotes[1].tags == []
    reasons = sorted((x["position"], x["reason"]) for x in r.rejected)
    assert reasons == [(2, "missing author"), (3, "missing text"), (5, "missing author")]
    assert r.rejected[0]["raw"]["text"] == "“Quote number 2.”"


async def test_duplicates_within_run_are_counted_once():
    site = Site()
    site.add("/js/", js_page([q(1), q(2)], "/js/page/2/"))
    site.add("/js/page/2/", js_page([q(2), q(3)], None))
    r = await extractor(site).run_async()
    assert len(r.quotes) == 3 and r.duplicates == 1 and r.status == "succeeded"


async def test_http_failure_after_retries_keeps_earlier_pages():
    site = paged_site(3)
    site.add("/js/page/2/", "oops", status=503)
    r = await extractor(site, max_retries=1).run_async()
    assert r.status == "partial" and r.stop_reason == "error"
    assert len(r.quotes) == 3 and r.navigation_retries == 1
    assert site.hits.count(f"{BASE}/js/page/2/") == 2
    assert r.errors[0]["kind"] == "http" and r.errors[0]["status"] == 503
    assert "after 2 attempts" in r.errors[0]["message"]


async def test_404_is_not_retried():
    site = paged_site(2)
    site.add("/js/page/2/", "gone", status=404)
    r = await extractor(site, max_retries=3).run_async()
    assert site.hits.count(f"{BASE}/js/page/2/") == 1 and r.errors[0]["status"] == 404


async def test_first_page_failure_fails_the_run():
    site = Site()
    site.add("/js/", "down", status=500)
    r = await extractor(site, max_retries=0).run_async()
    assert r.status == "failed" and r.quotes == [] and r.pages_visited == []


async def test_page_that_never_renders_quotes_is_a_render_error():
    site = paged_site(2)
    site.add("/js/page/2/", "<html><body><p>No quotes found!</p></body></html>")
    r = await extractor(site).run_async()
    assert r.status == "partial" and len(r.quotes) == 3
    assert r.errors[0]["kind"] == "render" and "no 'div.quote' elements rendered" in r.errors[0]["message"]


async def test_off_domain_requests_and_links_are_blocked():
    site = Site()
    evil = '<script src="https://evil.example/track.js"></script><img src="http://169.254.169.254/x.png">'
    site.add("/js/", js_page([q(1)], "https://evil.example/js/page/2/", extra_head=evil))
    r = await extractor(site).run_async()
    assert len(r.quotes) == 1
    assert "https://evil.example/track.js" in r.blocked_requests
    assert "http://169.254.169.254/x.png" in r.blocked_requests
    assert r.stop_reason == "error" and r.errors[0]["kind"] == "blocked"
    assert all(h.startswith(BASE) for h in site.hits)  # nothing else was ever served


async def test_redirect_chain_off_allowlist_is_blocked_at_the_bad_hop():
    site = paged_site(2)
    # allowed -> allowed -> internal address: the last hop must never be requested
    site.add("/js/page/2/", "", status=302, headers={"location": "/js/page/2b/"})
    site.add("/js/page/2b/", "", status=301, headers={"location": "http://127.0.0.1:5434/"})
    r = await extractor(site, max_retries=0).run_async()
    assert len(r.quotes) == 3 and r.status == "partial"
    assert r.blocked_requests == ["http://127.0.0.1:5434/"]
    assert r.errors[0]["kind"] == "blocked"
    assert site.hits[-2:] == [f"{BASE}/js/page/2/", f"{BASE}/js/page/2b/"]


async def test_redirect_within_allowlist_is_followed():
    site = paged_site(1)
    site.pages[f"{BASE}/js/"] = (301, "", {"location": "/js/page/1/"})
    site.add("/js/page/1/", js_page([q(1), q(2)], None))
    r = await extractor(site).run_async()
    assert r.status == "succeeded" and len(r.quotes) == 2
    assert r.pages_visited == [f"{BASE}/js/page/1/"] and str(r.quotes[0].page_url) == f"{BASE}/js/page/1/"


async def test_relative_links_resolve_against_final_redirect_url():
    site = Site()
    site.pages[f"{BASE}/js/"] = (302, "", {"location": "/js/v2/"})
    # relative next link: correct target is /js/v2/page/2/, the bug would give /js/page/2/
    site.add("/js/v2/", js_page([q(1), q(2)], "page/2/"))
    site.add("/js/page/2/", js_page([q(99)], None))  # trap: only reachable via the bug
    site.pages[f"{BASE}/js/v2/page/2/"] = (301, "", {"location": "/js/v2/page/2/final/"})
    site.add("/js/v2/page/2/final/", js_page([q(3)], "page/3/"))
    # every hop is still checked: this one leaves the allowlist
    site.pages[f"{BASE}/js/v2/page/2/final/page/3/"] = (302, "", {"location": "https://evil.example/p3"})

    r = await extractor(site, max_retries=0).run_async(max_pages=10)

    assert r.pages_visited == [f"{BASE}/js/v2/", f"{BASE}/js/v2/page/2/final/"]
    assert [x.text for x in r.quotes] == ["Quote number 1.", "Quote number 2.", "Quote number 3."]
    assert f"{BASE}/js/page/2/" not in site.hits  # relative link did not resolve against /js/
    # provenance: records point at the page the content actually came from
    assert {str(x.page_url) for x in r.quotes[:2]} == {f"{BASE}/js/v2/"}
    assert str(r.quotes[2].page_url) == f"{BASE}/js/v2/page/2/final/"
    assert r.redirects == [{"from": f"{BASE}/js/", "to": f"{BASE}/js/v2/"},
                           {"from": f"{BASE}/js/v2/page/2/", "to": f"{BASE}/js/v2/page/2/final/"}]
    # the off-allowlist hop was refused and never requested
    assert r.blocked_requests == ["https://evil.example/p3"]
    assert not any("evil.example" in h for h in site.hits)
    assert r.errors[-1]["kind"] == "blocked" and r.status == "partial"
    # each permitted hop was fetched once (the final response is reused, not re-requested)
    assert site.hits.count(f"{BASE}/js/v2/") == 1 and site.hits.count(f"{BASE}/js/") == 1


async def test_pagination_loop_stops():
    site = Site()
    site.add("/js/", js_page([q(1)], "/js/page/2/"))
    site.add("/js/page/2/", js_page([q(2)], "/js/"))
    r = await extractor(site).run_async(max_pages=10)
    assert r.stop_reason == "loop" and len(r.pages_visited) == 2 and len(r.quotes) == 2


async def test_robots_disallow_prevents_any_navigation():
    site = paged_site(2)
    r = await extractor(site, robots_transport=robots(200, "User-agent: *\nDisallow: /js/")).run_async()
    assert r.status == "failed" and r.stop_reason == "robots" and r.errors[0]["kind"] == "robots"
    assert site.hits == [] and r.pages_visited == []


async def test_browser_is_closed_even_when_extraction_crashes(monkeypatch):
    site = paged_site(2)
    ex = extractor(site)

    def boom(*a, **k):
        raise RuntimeError("bug in collector")

    monkeypatch.setattr(ex, "_collect", boom)
    r = await ex.run_async()
    assert r.status == "failed" and r.errors[0]["kind"] == "browser"
    assert "bug in collector" in r.errors[0]["message"]
    assert ex.browser is not None and not ex.browser.is_connected()


async def test_json_and_csv_output(tmp_path):
    site = Site()
    site.add("/js/", js_page([q(1, text="=HYPERLINK(\\\"x\\\")", tags=["a", "b"]), q(2, tags=[])], None))
    r = await extractor(site).run_async()
    j = json.loads(write_json(r, tmp_path / "q.json").read_text(encoding="utf-8"))
    assert j["run"]["quotes"] == 2 and j["run"]["status"] == "succeeded"
    assert j["run"]["pages_visited"] == 1 and j["run"]["duration_ms"] >= 0
    assert j["quotes"][0]["tags"] == ["a", "b"] and j["quotes"][1]["tags"] == []
    assert set(j["quotes"][0]) == set(CSV_COLUMNS)

    rows = list(csv.DictReader((write_csv(r, tmp_path / "q.csv")).open(encoding="utf-8")))
    assert [row["tags"] for row in rows] == ["a|b", ""]
    assert rows[0]["text"].startswith("'=HYPERLINK")  # formula injection neutralised
    assert rows[1]["page_url"] == f"{BASE}/js/" and rows[1]["position"] == "2"


def test_cli_quotes_command(tmp_path, monkeypatch, capsys):
    site = paged_site(2)
    monkeypatch.setattr(cli, "build_quote_extractor", lambda settings: extractor(site))
    code = cli.main(["quotes", "--max-pages", "5", "--out-dir", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "status: SUCCEEDED" in out and "quotes 6" in out and "stopped: last_page" in out
    files = sorted(p.suffix for p in tmp_path.iterdir())
    assert files == [".csv", ".json"]
    assert cli.main(["quotes", "--max-pages", "0", "--out-dir", str(tmp_path)]) == 2
