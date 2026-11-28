"""End-to-end pipeline runs against the offline MiniSite, asserting exact metrics."""

import httpx
import pytest
from sqlalchemy import func, select

from catalogpulse.config import Settings
from catalogpulse.models import ExtractionEvent, ExtractionRun, Product, ProductSnapshot
from catalogpulse.pipeline.runner import ExtractionRunner
from catalogpulse.sources import get_adapter
from tests.minisite import BASE, MiniSite, books, no_sleep

pytestmark = pytest.mark.db
SETTINGS = Settings(max_retries=2, backoff_base_s=0.01)


def run(factory, site: MiniSite, **kw) -> ExtractionRun:
    runner = ExtractionRunner(get_adapter("books_toscrape"), factory, SETTINGS,
                              transport=site.transport(), sleep=no_sleep, **kw)
    run_id = runner.run()
    with factory() as s:
        return s.get(ExtractionRun, run_id)


def events(factory, run_id, event_type=None):
    with factory() as s:
        q = select(ExtractionEvent).where(ExtractionEvent.run_id == run_id)
        if event_type:
            q = q.where(ExtractionEvent.event_type == event_type)
        return s.scalars(q.order_by(ExtractionEvent.id)).all()


def n(factory, model):
    with factory() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_full_run_then_repeat_run(factory):
    site = MiniSite.catalogue([books(3), books(2, start=4)])
    r1 = run(factory, site)
    assert r1.status == "succeeded", r1.error_summary
    assert r1.expected_records == 5
    assert (r1.pages_discovered, r1.pages_fetched) == (7, 7)  # 2 listing + 5 product
    assert r1.requests_made == 8  # + robots.txt (404 here, not a failure)
    assert (r1.requests_failed, r1.retries) == (0, 0)
    assert (r1.records_extracted, r1.records_valid, r1.records_invalid) == (5, 5, 0)
    assert (r1.records_inserted, r1.records_updated, r1.records_unchanged) == (5, 0, 0)
    assert (r1.snapshots_created, r1.price_changes, r1.records_duplicate) == (5, 0, 0)
    assert r1.duration_ms is not None and r1.finished_at is not None
    assert r1.avg_request_ms is not None
    assert n(factory, Product) == 5

    with factory() as s:
        p = s.scalar(select(Product).where(Product.external_id == "upc0004"))
        assert p.title == "Book 4" and str(p.price) == "14.50" and p.category == "Poetry"
        assert p.product_url == f"{BASE}catalogue/book-4_4/index.html"
        assert p.source_url == p.product_url and p.image_url == f"{BASE}media/upc0004.jpg"

    # Second run, nothing changed on the site: no duplicates, one more snapshot each.
    r2 = run(factory, site)
    assert r2.status == "succeeded"
    assert (r2.records_inserted, r2.records_updated, r2.records_unchanged) == (0, 0, 5)
    assert r2.snapshots_created == 5 and r2.price_changes == 0
    assert n(factory, Product) == 5 and n(factory, ProductSnapshot) == 10

    # Third run: the site changes one price and sells out another.
    b = books(3)
    b[1].price = "£99.99"
    site.set_book(b[1])
    b[2].availability = "Out of stock"
    site.set_book(b[2])
    r3 = run(factory, site)
    assert r3.status == "succeeded"
    assert (r3.records_updated, r3.records_unchanged) == (2, 3)
    assert (r3.price_changes, r3.availability_changes) == (1, 1)
    with factory() as s:
        changed = s.scalars(select(ProductSnapshot).where(ProductSnapshot.run_id == r3.id,
                                                          ProductSnapshot.changed_fields != [])).all()
        assert sorted(tuple(sorted(c.changed_fields)) for c in changed) == [
            ("availability", "stock_quantity"), ("price",)]


def test_failed_product_page_makes_run_partial_and_is_logged(factory):
    site = MiniSite.catalogue([books(3)])
    bad_url = f"{BASE}catalogue/book-2_2/index.html"
    site.pages[bad_url] = (500, "oops", {})
    r = run(factory, site)
    assert r.status == "partial"
    assert r.requests_failed == 1 and r.retries == 2  # max_retries=2
    assert site.hits[bad_url] == 3
    assert r.records_inserted == 2 and r.pages_fetched == 3 and r.pages_discovered == 4
    assert "1 request(s) failed" in r.error_summary
    assert "catalogue incomplete: 2 of 3" in r.error_summary
    ev = events(factory, r.id, "fetch_failed_http")
    assert len(ev) == 1 and ev[0].url == bad_url and ev[0].context["status"] == 500


def test_transient_failure_recovers_and_counts_retry(factory):
    site = MiniSite.catalogue([books(2)])
    url = f"{BASE}catalogue/book-1_1/index.html"
    site.sequences[url] = [httpx.ConnectTimeout("t"), (429, "", {"Retry-After": "1"})]
    r = run(factory, site)
    assert r.status == "succeeded"
    assert r.retries == 2 and r.requests_failed == 0 and r.records_inserted == 2


def test_invalid_record_is_rejected_kept_and_reported(factory):
    site = MiniSite.catalogue([books(3)])
    site.set_book(books(3)[0], include_price=False)
    r = run(factory, site)
    assert r.status == "partial"
    assert (r.records_extracted, r.records_valid, r.records_invalid) == (3, 2, 1)
    assert n(factory, Product) == 2
    ev = events(factory, r.id, "normalization_failed")
    assert len(ev) == 1
    assert ev[0].context["errors"] == [{"field": "price", "reason": "missing"}]
    assert ev[0].context["raw"]["title"] == "Book 1"  # raw payload preserved


def test_parse_failure_is_distinguished(factory):
    site = MiniSite.catalogue([books(2)])
    site.pages[f"{BASE}catalogue/book-1_1/index.html"] = (200, "<html><body>nope</body></html>", {})
    r = run(factory, site)
    assert r.status == "partial" and r.parse_failures == 1 and r.records_invalid == 0
    assert len(events(factory, r.id, "parse_failed")) == 1


def test_duplicate_listing_entries_are_skipped(factory):
    site = MiniSite.catalogue([books(2), books(1, start=1)], total=2)  # page 2 repeats book 1
    r = run(factory, site)
    assert r.status == "succeeded"
    assert r.records_duplicate == 1 and r.records_inserted == 2
    assert site.hits[f"{BASE}catalogue/book-1_1/index.html"] == 1  # never fetched twice


def test_same_upc_under_two_urls_is_deduplicated(factory):
    twin = books(1)[0]
    twin.slug = "book-1-copy_9"  # different URL, same UPC
    site = MiniSite.catalogue([books(2), [twin]], total=2)
    r = run(factory, site)
    assert r.records_duplicate == 1 and r.records_inserted == 2 and n(factory, Product) == 2


def test_first_listing_page_failure_fails_the_run(factory):
    site = MiniSite.catalogue([books(2)])
    site.pages[f"{BASE}index.html"] = (503, "down", {})
    r = run(factory, site)
    assert r.status == "failed"
    assert r.records_valid == 0 and r.pages_fetched == 0
    assert "no listing page could be fetched" in r.error_summary


def test_pagination_break_midway_is_partial(factory):
    site = MiniSite.catalogue([books(2), books(2, start=3), books(2, start=5)])
    site.pages[f"{BASE}catalogue/page-2.html"] = (404, "gone", {})
    r = run(factory, site)
    assert r.status == "partial"
    assert r.records_inserted == 2
    assert "pagination stopped" in r.error_summary


def test_robots_disallow_is_respected_and_reported(factory):
    site = MiniSite.catalogue([books(2)])
    site.pages[f"{BASE}robots.txt"] = (200, "User-agent: *\nDisallow: /catalogue/book-2_2/", {})
    r = run(factory, site)
    assert f"{BASE}catalogue/book-2_2/index.html" not in site.hits
    assert r.status == "partial" and r.requests_failed == 1
    assert len(events(factory, r.id, "fetch_failed_disallowed")) == 1


def test_page_limit_sample_run(factory):
    site = MiniSite.catalogue([books(2), books(2, start=3)])
    r = run(factory, site, max_listing_pages=1)
    assert r.status == "succeeded"  # a sample is not judged against the full catalogue
    assert r.records_inserted == 2 and r.config_snapshot["max_listing_pages"] == 1


def test_crash_is_recorded_as_failed_not_success(factory, monkeypatch):
    site = MiniSite.catalogue([books(2)])
    adapter = get_adapter("books_toscrape")

    def explode(*a, **k):
        raise RuntimeError("adapter bug")

    monkeypatch.setattr(adapter, "parse_listing", explode)
    runner = ExtractionRunner(adapter, factory, SETTINGS, transport=site.transport(),
                              sleep=no_sleep)
    with factory() as s:
        r = s.get(ExtractionRun, runner.run())
    assert r.status == "failed" and "adapter bug" in r.error_summary
    assert len(events(factory, r.id, "run_crashed")) == 1
