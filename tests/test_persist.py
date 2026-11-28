from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from catalogpulse.db import transaction
from catalogpulse.models import ExtractionRun, Product, ProductSnapshot, Source
from catalogpulse.pipeline.persist import persist_batch
from catalogpulse.schemas import ProductRecord

pytestmark = pytest.mark.db
T0 = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


def rec(ext="upc1", price="10.00", availability="in_stock", qty=5, at=T0, **kw) -> ProductRecord:
    url = f"https://books.toscrape.com/catalogue/{ext}/index.html"
    return ProductRecord(external_id=ext, title=kw.pop("title", f"Title {ext}"), price=Decimal(price),
                         currency="GBP", availability=availability, stock_quantity=qty, rating=3,
                         product_url=url, source_url=url, extracted_at=at, category="Poetry", **kw)


def setup_source_and_runs(factory, n_runs=3):
    with transaction(factory) as s:
        src = Source(slug="books_toscrape", name="B", base_url="https://books.toscrape.com/",
                     source_type="static_html", config={})
        s.add(src)
        s.flush()
        runs = [ExtractionRun(source_id=src.id, started_at=T0) for _ in range(n_runs)]
        s.add_all(runs)
        s.flush()
        return src.id, [r.id for r in runs]


def count(factory, model) -> int:
    with factory() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_insert_then_rerun_is_idempotent(factory):
    src, (r1, r2, _) = setup_source_and_runs(factory)
    res = persist_batch(factory, src, r1, [rec("a"), rec("b")])
    assert [o.kind for o in res.outcomes] == ["inserted", "inserted"]
    assert res.snapshots_created == 2

    # Same run persisted again (e.g. a retried batch): no new rows at all.
    res = persist_batch(factory, src, r1, [rec("a"), rec("b")])
    assert [o.kind for o in res.outcomes] == ["unchanged", "unchanged"]
    assert res.snapshots_created == 0
    assert count(factory, Product) == 2 and count(factory, ProductSnapshot) == 2

    # Next run, same data: still 2 products, one new observation each, nothing changed.
    res = persist_batch(factory, src, r2, [rec("a", at=T0 + timedelta(hours=1)), rec("b")])
    assert [o.kind for o in res.outcomes] == ["unchanged", "unchanged"]
    assert res.snapshots_created == 2
    assert count(factory, Product) == 2 and count(factory, ProductSnapshot) == 4
    with factory() as s:
        a = s.scalar(select(Product).where(Product.external_id == "a"))
        assert a.first_seen_at == T0 and a.last_seen_at == T0 + timedelta(hours=1)
        assert a.first_seen_run_id == r1 and a.last_seen_run_id == r2
        snaps = s.scalars(select(ProductSnapshot).where(ProductSnapshot.product_id == a.id)
                          .order_by(ProductSnapshot.run_id)).all()
        assert [sn.changed_fields for sn in snaps] == [["__new__"], []]


def test_price_and_availability_change_detection(factory):
    src, (r1, r2, r3) = setup_source_and_runs(factory)
    persist_batch(factory, src, r1, [rec("a", price="10.00")])
    res = persist_batch(factory, src, r2, [rec("a", price="12.50")])
    o = res.outcomes[0]
    assert o.kind == "updated" and o.price_changed and not o.availability_changed
    assert o.changed_fields == ["price"]

    res = persist_batch(factory, src, r3, [rec("a", price="12.50", availability="out_of_stock", qty=0)])
    o = res.outcomes[0]
    assert o.availability_changed and not o.price_changed
    assert set(o.changed_fields) == {"availability", "stock_quantity"}

    with factory() as s:
        product = s.scalar(select(Product))
        assert product.price == Decimal("12.50") and product.availability == "out_of_stock"
        snaps = s.scalars(select(ProductSnapshot).order_by(ProductSnapshot.run_id)).all()
        assert [(sn.price, sn.previous_price) for sn in snaps] == [
            (Decimal("10.00"), None), (Decimal("12.50"), Decimal("10.00")), (Decimal("12.50"), None)]
        assert snaps[2].previous_availability == "in_stock"


def test_non_price_field_change_is_an_update(factory):
    src, (r1, r2, _) = setup_source_and_runs(factory)
    persist_batch(factory, src, r1, [rec("a")])
    res = persist_batch(factory, src, r2, [rec("a", title="Retitled")])
    assert res.outcomes[0].kind == "updated" and res.outcomes[0].changed_fields == ["title"]


def test_one_bad_record_is_rolled_back_alone(factory):
    src, (r1, _, _) = setup_source_and_runs(factory)
    # Bypass validation to simulate a value the database rejects (currency > 3 chars).
    bad = rec("bad").model_copy(update={"currency": "GBPX"})
    res = persist_batch(factory, src, r1, [rec("a"), bad, rec("c")])
    assert [o.external_id for o in res.outcomes] == ["a", "c"]
    assert len(res.failures) == 1 and res.failures[0].external_id == "bad"
    assert "StringDataRightTruncation" in res.failures[0].error or "DataError" in res.failures[0].error
    assert count(factory, Product) == 2 and count(factory, ProductSnapshot) == 2


def test_failed_commit_rolls_back_the_whole_batch(factory, monkeypatch):
    src, (r1, _, _) = setup_source_and_runs(factory)

    def boom(self):
        raise OperationalError("COMMIT", {}, Exception("connection lost"))

    monkeypatch.setattr(Session, "commit", boom)
    res = persist_batch(factory, src, r1, [rec("a"), rec("b")])
    monkeypatch.undo()
    assert res.outcomes == [] and len(res.failures) == 2
    assert all("batch rollback" in f.error for f in res.failures)
    assert count(factory, Product) == 0 and count(factory, ProductSnapshot) == 0


def test_database_enforces_uniqueness(factory):
    src, (r1, _, _) = setup_source_and_runs(factory)
    persist_batch(factory, src, r1, [rec("a")])
    with pytest.raises(Exception, match="uq_products_source_external"), transaction(factory) as s:
        s.add(Product(source_id=src, external_id="a", title="dup", price=1, currency="GBP",
                      availability="in_stock", product_url="u", source_url="u",
                      first_seen_at=T0, last_seen_at=T0))
