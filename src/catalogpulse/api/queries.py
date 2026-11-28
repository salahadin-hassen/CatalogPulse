"""Query builders and row mappers shared by list endpoints and exports.

All filters are bound parameters; sort columns come from a fixed whitelist.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import Select, and_, func, select
from sqlalchemy.orm import Session

from catalogpulse.api.schemas import ChangeOut, ProductOut, RunDetail, RunQuality, RunSummary
from catalogpulse.models import ExtractionRun, Product, ProductSnapshot, Source

ProductSort = Literal["title", "price", "rating", "category", "stock_quantity", "last_seen_at",
                      "first_seen_at"]
Order = Literal["asc", "desc"]
Availability = Literal["in_stock", "out_of_stock", "unknown"]
ChangeKind = Literal["any", "price", "availability"]

_SORT_COLUMNS = {
    "title": Product.title,
    "price": Product.price,
    "rating": Product.rating,
    "category": Product.category,
    "stock_quantity": Product.stock_quantity,
    "last_seen_at": Product.last_seen_at,
    "first_seen_at": Product.first_seen_at,
}


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@dataclass
class ProductFilters:
    q: str | None = None
    source: str | None = None
    category: str | None = None
    availability: Availability | None = None
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    min_rating: int | None = None
    sort: ProductSort = "title"
    order: Order = "asc"


def products_query(f: ProductFilters) -> Select:
    stmt = select(Product, Source.slug).join(Source, Source.id == Product.source_id)
    conds = []
    if f.q:
        conds.append(Product.title.ilike(_like(f.q), escape="\\")
                     | (Product.external_id == f.q.strip()))
    if f.source:
        conds.append(Source.slug == f.source)
    if f.category:
        conds.append(Product.category == f.category)
    if f.availability:
        conds.append(Product.availability == f.availability)
    if f.min_price is not None:
        conds.append(Product.price >= f.min_price)
    if f.max_price is not None:
        conds.append(Product.price <= f.max_price)
    if f.min_rating is not None:
        conds.append(Product.rating >= f.min_rating)
    if conds:
        stmt = stmt.where(and_(*conds))
    col = _SORT_COLUMNS[f.sort]
    primary = col.asc().nulls_last() if f.order == "asc" else col.desc().nulls_last()
    return stmt.order_by(primary, Product.id.asc())


def product_out(p: Product, slug: str) -> ProductOut:
    return ProductOut(id=p.id, source_slug=slug, external_id=p.external_id, title=p.title,
                      price=p.price, currency=p.currency, availability=p.availability,
                      stock_quantity=p.stock_quantity, rating=p.rating, category=p.category,
                      product_url=p.product_url, image_url=p.image_url,
                      first_seen_at=p.first_seen_at, last_seen_at=p.last_seen_at)


@dataclass
class ChangeFilters:
    kind: ChangeKind = "any"
    run_id: int | None = None
    product_id: int | None = None
    source: str | None = None
    q: str | None = None


def changes_query(f: ChangeFilters) -> Select:
    fields = {"any": ["price", "availability"], "price": ["price"],
              "availability": ["availability"]}[f.kind]
    stmt = (select(ProductSnapshot, Product)
            .join(Product, Product.id == ProductSnapshot.product_id)
            .where(ProductSnapshot.changed_fields.overlap(fields)))
    if f.run_id is not None:
        stmt = stmt.where(ProductSnapshot.run_id == f.run_id)
    if f.product_id is not None:
        stmt = stmt.where(ProductSnapshot.product_id == f.product_id)
    if f.source:
        stmt = stmt.join(Source, Source.id == Product.source_id).where(Source.slug == f.source)
    if f.q:
        stmt = stmt.where(Product.title.ilike(_like(f.q), escape="\\"))
    return stmt.order_by(ProductSnapshot.observed_at.desc(), ProductSnapshot.id.desc())


def change_out(s: ProductSnapshot, p: Product) -> ChangeOut:
    delta = (s.price - s.previous_price) if s.previous_price is not None else None
    return ChangeOut(snapshot_id=s.id, run_id=s.run_id, observed_at=s.observed_at,
                     product_id=p.id, external_id=p.external_id, title=p.title,
                     category=p.category, changed_fields=list(s.changed_fields), price=s.price,
                     previous_price=s.previous_price, price_delta=delta, currency=s.currency,
                     availability=s.availability, previous_availability=s.previous_availability)


def count_and_page(session: Session, stmt: Select, page: int, page_size: int):
    total = session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = session.execute(stmt.limit(page_size).offset((page - 1) * page_size)).all()
    pages = (total + page_size - 1) // page_size if total else 0
    return rows, total, pages


def _rate(num: int, den: int | None) -> float | None:
    return round(num / den, 4) if den else None


def is_sample(run: ExtractionRun) -> bool:
    return bool((run.config_snapshot or {}).get("max_listing_pages"))


def run_summary(run: ExtractionRun, slug: str) -> RunSummary:
    return RunSummary(
        id=run.id, source_slug=slug, status=run.status, started_at=run.started_at,
        finished_at=run.finished_at, duration_ms=run.duration_ms,
        expected_records=run.expected_records, pages_discovered=run.pages_discovered,
        pages_fetched=run.pages_fetched, records_valid=run.records_valid,
        records_invalid=run.records_invalid, records_inserted=run.records_inserted,
        records_updated=run.records_updated, records_unchanged=run.records_unchanged,
        requests_failed=run.requests_failed, price_changes=run.price_changes,
        availability_changes=run.availability_changes, sample=is_sample(run),
        error_summary=run.error_summary)


def _completeness(run: ExtractionRun) -> float | None:
    if is_sample(run) or not run.expected_records:
        return None
    persisted = run.records_inserted + run.records_updated + run.records_unchanged
    return _rate(persisted, run.expected_records)


def run_detail(run: ExtractionRun, source: Source) -> RunDetail:
    base = run_summary(run, source.slug).model_dump()
    end = run.finished_at or datetime.now(UTC)
    return RunDetail(
        **base, source_name=source.name, config_snapshot=run.config_snapshot or {},
        requests_made=run.requests_made, retries=run.retries, avg_request_ms=run.avg_request_ms,
        parse_failures=run.parse_failures, records_extracted=run.records_extracted,
        records_duplicate=run.records_duplicate,
        records_failed_persist=run.records_failed_persist,
        snapshots_created=run.snapshots_created,
        extraction_success_rate=_rate(run.pages_fetched, run.pages_discovered),
        validation_success_rate=_rate(run.records_valid, run.records_extracted),
        completeness_rate=_completeness(run),
        progress=_rate(run.pages_fetched, run.pages_discovered) if run.status == "running" else None,
        elapsed_ms=int((end - run.started_at).total_seconds() * 1000),
    )


def run_quality(run: ExtractionRun) -> RunQuality:
    return RunQuality(
        run_id=run.id, started_at=run.started_at, status=run.status, sample=is_sample(run),
        records_extracted=run.records_extracted, records_valid=run.records_valid,
        records_invalid=run.records_invalid, parse_failures=run.parse_failures,
        requests_failed=run.requests_failed, expected_records=run.expected_records,
        validation_success_rate=_rate(run.records_valid, run.records_extracted),
        extraction_success_rate=_rate(run.pages_fetched, run.pages_discovered),
        completeness_rate=_completeness(run))
