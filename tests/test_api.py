"""API integration tests: real FastAPI app, real PostgreSQL test DB, offline MiniSite."""

import csv
import io
import threading
import time
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select

from catalogpulse.api.app import create_app
from catalogpulse.api.run_manager import RunManager
from catalogpulse.config import Settings
from catalogpulse.db import make_session_factory, transaction
from catalogpulse.models import ExtractionRun, Product, ProductSnapshot, Source
from catalogpulse.pipeline import runner as runner_mod
from catalogpulse.pipeline.locks import SourceRunLock
from tests.conftest import TEST_DB_URL
from tests.minisite import BASE, Book, MiniSite, no_sleep

pytestmark = pytest.mark.db
SETTINGS = Settings(database_url=TEST_DB_URL, max_retries=1, backoff_base_s=0.01)


class Harness:
    def __init__(self, factory, site: MiniSite):
        self.site = site
        self.factory = factory
        engine = factory.kw["bind"]
        self.manager = RunManager(engine, factory, SETTINGS,
                                  transport_factory=lambda: self.site.transport(), sleep=no_sleep)
        self.client = TestClient(create_app(SETTINGS, run_manager=self.manager,
                                            serve_frontend=False))

    def run(self, **body) -> dict:
        r = self.client.post("/api/sources/books_toscrape/runs", json=body or None)
        assert r.status_code == 202, r.text
        run_id = r.json()["run_id"]
        self.manager.wait(run_id, timeout=30)
        return self.client.get(f"/api/runs/{run_id}").json()


def catalogue() -> MiniSite:
    page1 = [Book("alpha_1", "upc0001", "Alpha Poems", "£10.00", "In stock (3 available)", "Five",
                  "Poetry"),
             Book("beta_2", "upc0002", "Beta 100% Facts", "£25.50", "In stock (1 available)",
                  "Two", "Science"),
             Book("gamma_3", "upc0003", "=HYPERLINK(evil)", "£40.00", "Out of stock", "One",
                  "Science")]
    page2 = [Book("delta_4", "upc0004", "Delta Delights", "£55.25", "In stock (9 available)",
                  "Four", "Poetry")]
    return MiniSite.catalogue([page1, page2])


@pytest.fixture
def h(factory):
    harness = Harness(factory, catalogue())
    with harness.client:
        yield harness
    harness.manager.wait_all(30)  # never leak a run thread into the next test's TRUNCATE


def test_empty_database_is_reported_honestly(h):
    ov = h.client.get("/api/overview").json()
    assert ov["products_total"] == 0 and ov["runs_total"] == 0 and ov["snapshots_total"] == 0
    assert ov["last_run"] is None and ov["avg_price"] is None and ov["recent_changes"] == []
    assert ov["trend"] == []
    src = h.client.get("/api/sources").json()
    assert [s["slug"] for s in src] == ["books_toscrape"]
    assert src[0]["registered"] is False and src[0]["last_run"] is None
    q = h.client.get("/api/quality").json()
    assert q["products_total"] == 0 and q["latest_full_run"] is None
    assert all(f["rate"] is None for f in q["field_completeness"])
    assert h.client.get("/api/products").json() == {"items": [], "total": 0, "page": 1,
                                                     "page_size": 25, "pages": 0}


def test_trigger_run_and_metrics_match_database(h):
    run = h.run()
    assert run["status"] == "succeeded", run["error_summary"]
    assert run["records_inserted"] == 4 and run["expected_records"] == 4
    assert run["completeness_rate"] == 1.0 and run["validation_success_rate"] == 1.0
    assert run["progress"] is None and run["sample"] is False
    with h.factory() as s:
        db_run = s.get(ExtractionRun, run["id"])
        assert db_run.records_inserted == run["records_inserted"]
        assert s.scalar(select(func.count()).select_from(Product)) == 4
        assert s.scalar(select(func.count()).select_from(ProductSnapshot)
                        .where(ProductSnapshot.run_id == run["id"])) == run["snapshots_created"]

    ov = h.client.get("/api/overview").json()
    assert ov["products_total"] == 4 and ov["products_in_stock"] == 3
    assert ov["categories_total"] == 2 and ov["avg_price"] == "32.69" and ov["currency"] == "GBP"
    assert ov["last_successful_run"]["id"] == run["id"] and len(ov["trend"]) == 1

    src = h.client.get("/api/sources").json()[0]
    assert src["registered"] and src["product_count"] == 4 and src["run_count"] == 1
    assert src["active_run_id"] is None and src["last_run"]["id"] == run["id"]


def test_repeat_run_and_changes_feed(h):
    first = h.run()
    changed = Book("beta_2", "upc0002", "Beta 100% Facts", "£19.99", "Out of stock", "Two",
                   "Science")
    h.site.set_book(changed)
    second = h.run()
    assert (second["records_inserted"], second["records_updated"]) == (0, 1)
    assert second["price_changes"] == 1 and second["availability_changes"] == 1

    ch = h.client.get("/api/changes").json()
    assert ch["total"] == 1
    item = ch["items"][0]
    assert item["run_id"] == second["id"] and item["external_id"] == "upc0002"
    assert (item["previous_price"], item["price"], item["price_delta"]) == ("25.50", "19.99", "-5.51")
    assert (item["previous_availability"], item["availability"]) == ("in_stock", "out_of_stock")
    assert h.client.get("/api/changes", params={"kind": "price", "run_id": first["id"]}).json()[
        "total"] == 0
    assert h.client.get("/api/changes", params={"kind": "availability"}).json()["total"] == 1

    pid = item["product_id"]
    detail = h.client.get(f"/api/products/{pid}").json()
    assert [x["price"] for x in detail["history"]] == ["25.50", "19.99"]
    assert detail["history"][0]["changed_fields"] == ["__new__"]
    assert detail["first_seen_run_id"] == first["id"] and detail["last_seen_run_id"] == second["id"]
    assert h.client.get("/api/overview").json()["price_changes_total"] == 1


def test_duplicate_run_is_rejected_while_one_is_in_progress(h, monkeypatch):
    monkeypatch.setattr(runner_mod._ProgressWriter, "interval_s", 0)
    gate = threading.Event()
    slow_url = f"{BASE}catalogue/delta_4/index.html"
    inner = h.site.handler

    def handler(request):
        if str(request.url) == slow_url:
            gate.wait(10)
        return inner(request)

    h.site.handler = handler
    r = h.client.post("/api/sources/books_toscrape/runs")
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    try:
        again = h.client.post("/api/sources/books_toscrape/runs")
        assert again.status_code == 409
        assert "already in progress" in again.json()["detail"]
        # Live progress is visible while the run is blocked.
        deadline = time.time() + 10
        while time.time() < deadline:
            live = h.client.get(f"/api/runs/{run_id}").json()
            if live["pages_fetched"] >= 4:
                break
            time.sleep(0.05)
        assert live["status"] == "running" and live["finished_at"] is None
        assert live["progress"] is not None and 0 < live["progress"] < 1
        assert h.client.get("/api/sources").json()[0]["active_run_id"] == run_id
        assert [r["id"] for r in h.client.get("/api/overview").json()["active_runs"]] == [run_id]
    finally:
        gate.set()
        h.manager.wait(run_id, timeout=30)
    assert h.client.get(f"/api/runs/{run_id}").json()["status"] == "succeeded"
    assert h.client.post("/api/sources/books_toscrape/runs").status_code == 202  # lock released


def test_cli_and_api_share_the_lock(h):
    h.run()  # registers the source
    with h.factory() as s:
        source_id = s.scalar(select(Source.id))
    lock = SourceRunLock(h.factory.kw["bind"], source_id).acquire_or_raise()
    try:
        assert h.client.post("/api/sources/books_toscrape/runs").status_code == 409
        assert not SourceRunLock(h.factory.kw["bind"], source_id).try_acquire()
    finally:
        lock.release()


def test_only_allowlisted_sources_can_run(h):
    assert h.client.post("/api/sources/example_com/runs").status_code == 404
    r = h.client.post("/api/sources/books_toscrape/runs", json={"url": "http://169.254.169.254/"})
    assert r.status_code == 202  # unknown fields are ignored: there is no URL input at all
    h.manager.wait(r.json()["run_id"], 30)
    for bad in ({"max_pages": 0}, {"max_pages": 101}, {"max_pages": "x"}):
        assert h.client.post("/api/sources/books_toscrape/runs", json=bad).status_code == 422


def test_sample_run_flagged(h):
    run = h.run(max_pages=1)
    assert run["sample"] is True and run["records_inserted"] == 3
    assert run["completeness_rate"] is None  # not judged against the full catalogue


def test_failed_requests_surface_in_run_and_events(h):
    h.site.pages[f"{BASE}catalogue/delta_4/index.html"] = (503, "down", {})
    run = h.run()
    assert run["status"] == "partial" and run["requests_failed"] == 1
    ev = h.client.get(f"/api/runs/{run['id']}/events", params={"level": "problems"}).json()
    types = [e["event_type"] for e in ev["items"]]
    assert "fetch_failed_http" in types
    assert h.client.get(f"/api/runs/{run['id']}/events",
                        params={"event_type": "fetch_failed_http"}).json()["total"] == 1
    q = h.client.get("/api/quality").json()
    assert {"key": "fetch_failed_http", "count": 1} in q["rejections_by_type"]
    assert q["latest_full_run"]["completeness_rate"] == 0.75


def test_runs_pagination_and_filters(h):
    for _ in range(3):
        h.run()
    page = h.client.get("/api/runs", params={"page_size": 2}).json()
    assert page["total"] == 3 and page["pages"] == 2 and len(page["items"]) == 2
    assert page["items"][0]["id"] > page["items"][1]["id"]  # newest first
    assert len(h.client.get("/api/runs", params={"page": 2, "page_size": 2}).json()["items"]) == 1
    assert h.client.get("/api/runs", params={"status": "failed"}).json()["total"] == 0
    assert h.client.get("/api/runs", params={"status": "bogus"}).status_code == 422
    assert h.client.get("/api/runs", params={"page": 0}).status_code == 422
    assert h.client.get("/api/runs/99999").status_code == 404


def test_product_search_filter_sort_paginate(h):
    h.run()
    get = lambda **p: h.client.get("/api/products", params=p)  # noqa: E731
    titles = lambda **p: [i["title"] for i in get(**p).json()["items"]]  # noqa: E731

    assert titles(sort="price", order="desc")[0] == "Delta Delights"
    assert titles(sort="price") == ["Alpha Poems", "Beta 100% Facts", "=HYPERLINK(evil)",
                                    "Delta Delights"]
    assert titles(q="delta") == ["Delta Delights"]
    assert titles(q="upc0002") == ["Beta 100% Facts"]  # exact external id
    assert titles(q="100%") == ["Beta 100% Facts"]
    assert titles(q="%") == ["Beta 100% Facts"]  # LIKE wildcards are literal characters
    assert titles(q="_") == []
    assert titles(category="Poetry", sort="title") == ["Alpha Poems", "Delta Delights"]
    assert titles(availability="out_of_stock") == ["=HYPERLINK(evil)"]
    assert titles(min_price="20", max_price="45", sort="price") == ["Beta 100% Facts",
                                                                    "=HYPERLINK(evil)"]
    assert titles(min_rating=4, sort="rating", order="desc") == ["Alpha Poems", "Delta Delights"]
    p = get(page_size=3, page=2, sort="price").json()
    assert p["total"] == 4 and p["pages"] == 2 and [i["title"] for i in p["items"]] == [
        "Delta Delights"]
    for bad in ({"sort": "id; drop table products"}, {"order": "sideways"}, {"page_size": 101},
                {"min_price": -1}, {"min_rating": 6}, {"min_price": 50, "max_price": 10},
                {"availability": "maybe"}):
        assert get(**bad).status_code == 422, bad
    cats = h.client.get("/api/products/categories").json()
    assert cats == [{"key": "Poetry", "count": 2}, {"key": "Science", "count": 2}]
    assert h.client.get("/api/products/999999").status_code == 404


def test_quality_reflects_actual_data(h):
    h.run()
    with transaction(h.factory) as s:  # make one field genuinely missing
        s.execute(Product.__table__.update().where(Product.external_id == "upc0001")
                  .values(rating=None, description=None))
    q = h.client.get("/api/quality").json()
    fc = {f["field"]: f for f in q["field_completeness"]}
    assert fc["rating"] == {"field": "rating", "present": 3, "total": 4, "rate": 0.75}
    assert fc["description"]["present"] == 3 and fc["title"]["rate"] == 1.0
    assert q["duplicate_product_urls"] == 0
    assert q["latest_full_run"]["validation_success_rate"] == 1.0


def test_exports_csv_and_json_respect_filters(h):
    first = h.run()
    h.site.set_book(Book("alpha_1", "upc0001", "Alpha Poems", "£12.00", "In stock (3 available)",
                         "Five", "Poetry"))
    h.run()
    r = h.client.get("/api/exports/products.csv", params={"category": "Science", "sort": "price"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and r.headers["x-record-count"] == "2"
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert [row["external_id"] for row in rows] == ["upc0002", "upc0003"]
    assert rows[1]["title"] == "'=HYPERLINK(evil)"  # formula injection neutralised
    assert rows[0]["price"] == "25.50"

    j = h.client.get("/api/exports/products.json").json()
    assert len(j) == 4 and {p["external_id"] for p in j} == {"upc0001", "upc0002", "upc0003",
                                                             "upc0004"}
    changes = h.client.get("/api/exports/changes.json").json()
    assert len(changes) == 1 and changes[0]["price_delta"] == "2.00"
    assert changes[0]["changed_fields"] == ["price"] and changes[0]["run_id"] != first["id"]
    c_csv = list(csv.DictReader(io.StringIO(h.client.get("/api/exports/changes.csv").text)))
    assert c_csv[0]["previous_price"] == "10.00" and c_csv[0]["changed_fields"] == "price"
    assert h.client.get("/api/exports/products.xml").status_code == 422


def test_stale_running_rows_are_reaped(h):
    h.run()
    with transaction(h.factory) as s:
        src = s.scalar(select(Source.id))
        stale = ExtractionRun(source_id=src, status="running",
                              started_at=datetime(2026, 11, 1, tzinfo=UTC))
        s.add(stale)
        s.flush()
        stale_id = stale.id
    assert h.manager.reap_stale_runs() == [stale_id]
    run = h.client.get(f"/api/runs/{stale_id}").json()
    assert run["status"] == "failed" and "interrupted" in run["error_summary"]
    assert run["duration_ms"] is None and run["finished_at"] is not None


def test_database_outage_returns_503(factory):
    bad = Settings(database_url="postgresql+psycopg://nobody@127.0.0.1:1/none")
    engine = create_engine(bad.database_url)
    manager = RunManager(engine, make_session_factory(engine), bad)
    with TestClient(create_app(bad, run_manager=manager, serve_frontend=False),
                    raise_server_exceptions=False) as c:
        r = c.get("/api/overview")
        assert r.status_code == 503 and r.json() == {"detail": "database unavailable"}
        assert "nobody" not in r.text


def test_cors_and_openapi(h):
    r = h.client.options("/api/overview", headers={"Origin": "http://localhost:5180",
                                                    "Access-Control-Request-Method": "GET"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5180"
    r = h.client.get("/api/overview", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    spec = h.client.get("/openapi.json").json()
    assert "/api/sources/{slug}/runs" in spec["paths"] and "/api/exports/products.{fmt}" in spec[
        "paths"]
    assert h.client.get("/docs").status_code == 200


def test_transport_failure_during_api_run_is_recorded(h):
    url = f"{BASE}catalogue/alpha_1/index.html"
    h.site.sequences[url] = [httpx.ConnectError("boom"), httpx.ConnectError("boom")]
    run = h.run()
    assert run["status"] == "partial" and run["retries"] >= 1 and run["requests_failed"] == 1


def test_run_cooldown_blocks_back_to_back_runs(factory):
    settings = Settings(database_url=TEST_DB_URL, max_retries=0, run_cooldown_s=600)
    site = catalogue()
    manager = RunManager(factory.kw["bind"], factory, settings,
                         transport_factory=site.transport, sleep=no_sleep)
    with TestClient(create_app(settings, run_manager=manager, serve_frontend=False)) as client:
        first = client.post("/api/sources/books_toscrape/runs")
        assert first.status_code == 202
        manager.wait_all(30)
        again = client.post("/api/sources/books_toscrape/runs")
        assert again.status_code == 429
        assert "try again in" in again.json()["detail"]
        assert 0 < int(again.headers["retry-after"]) <= 600


def test_platform_database_urls_use_psycopg():
    for given in ("postgres://u:p@db:5432/x", "postgresql://u:p@db:5432/x"):
        assert Settings(database_url=given).database_url == "postgresql+psycopg://u:p@db:5432/x"
    assert Settings(database_url="postgresql+psycopg://u@h/x").database_url == "postgresql+psycopg://u@h/x"
