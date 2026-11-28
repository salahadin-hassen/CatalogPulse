"""Parser tests against pages saved verbatim from books.toscrape.com (2026-11-28)."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from catalogpulse.schemas import RawProduct, RecordRejected, normalize_product
from catalogpulse.sources import ParseError, get_adapter
from tests.conftest import fixture_html
from tests.minisite import Book, detail_html

ADAPTER = get_adapter("books_toscrape")
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
DETAIL_URL = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"


def test_first_listing_page():
    page = ADAPTER.parse_listing("https://books.toscrape.com/index.html", fixture_html("index.html"))
    assert len(page.product_urls) == 20
    assert page.product_urls[0] == DETAIL_URL
    assert page.next_url == "https://books.toscrape.com/catalogue/page-2.html"
    assert page.expected_total == 1000
    assert len(set(page.product_urls)) == 20


def test_middle_listing_page_resolves_relative_links():
    page = ADAPTER.parse_listing("https://books.toscrape.com/catalogue/page-2.html",
                                 fixture_html("page-2.html"))
    assert len(page.product_urls) == 20
    assert all(u.startswith("https://books.toscrape.com/catalogue/") for u in page.product_urls)
    assert page.next_url == "https://books.toscrape.com/catalogue/page-3.html"


def test_last_listing_page_has_no_next():
    page = ADAPTER.parse_listing("https://books.toscrape.com/catalogue/page-50.html",
                                 fixture_html("page-50.html"))
    assert len(page.product_urls) == 20
    assert page.next_url is None


def test_listing_without_products_is_a_parse_error():
    with pytest.raises(ParseError, match="no product_pod"):
        ADAPTER.parse_listing("https://books.toscrape.com/x", "<html><body>maintenance</body></html>")


def test_product_page_full_extraction():
    raw = ADAPTER.parse_product(DETAIL_URL, fixture_html("detail-a-light-in-the-attic.html"), NOW)
    rec = normalize_product(raw)
    assert rec.external_id == "a897fe39b1053632"
    assert rec.title == "A Light in the Attic"
    assert rec.price == Decimal("51.77")
    assert rec.currency == "GBP"
    assert rec.availability == "in_stock"
    assert rec.stock_quantity == 22
    assert rec.rating == 3
    assert rec.category == "Poetry"
    assert str(rec.image_url) == (
        "https://books.toscrape.com/media/cache/fe/72/fe72f0532301ec28892ae79a629a293c.jpg")
    assert str(rec.product_url) == DETAIL_URL
    assert str(rec.source_url) == DETAIL_URL
    assert rec.extracted_at == NOW
    assert rec.description.startswith("It's hard to imagine a world without A Light in the Attic")
    assert not rec.description.endswith("...more")


def test_product_page_without_main_block_is_a_parse_error():
    with pytest.raises(ParseError, match="product_main"):
        ADAPTER.parse_product(DETAIL_URL, "<html><body><h1>Oops</h1></body></html>", NOW)


def test_missing_upc_is_rejected_by_validation():
    html = detail_html(Book("b_1", "u1", "T"), include_upc=False)
    raw = ADAPTER.parse_product(DETAIL_URL, html, NOW)
    assert raw.external_id is None
    with pytest.raises(RecordRejected) as exc:
        normalize_product(raw)
    assert exc.value.stage == "validation"
    assert exc.value.errors[0]["field"] == "external_id"


def test_missing_price_is_rejected_by_normalization_and_keeps_raw():
    html = detail_html(Book("b_1", "u1", "T"), include_price=False)
    raw = ADAPTER.parse_product(DETAIL_URL, html, NOW)
    with pytest.raises(RecordRejected) as exc:
        normalize_product(raw)
    assert exc.value.stage == "normalization"
    assert {"field": "price", "reason": "missing"} in exc.value.errors
    assert exc.value.raw.as_dict()["title"] == "T"


def test_validation_rejects_naive_timestamp_and_bad_ids():
    raw = RawProduct(source_url=DETAIL_URL, fetched_at=datetime(2026, 1, 1), external_id="bad id!",
                     title="T", price="£1.00", availability="In stock", rating="star-rating One",
                     product_url=DETAIL_URL)
    with pytest.raises(RecordRejected) as exc:
        normalize_product(raw)
    fields = {e["field"] for e in exc.value.errors}
    assert {"external_id", "extracted_at"} <= fields


def test_validation_rejects_empty_title():
    raw = RawProduct(source_url=DETAIL_URL, fetched_at=NOW, external_id="abc", title="  ",
                     price="£1.00", availability="In stock", product_url=DETAIL_URL)
    with pytest.raises(RecordRejected) as exc:
        normalize_product(raw)
    assert exc.value.errors[0]["field"] == "title"
