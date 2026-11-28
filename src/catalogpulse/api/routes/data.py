"""Read endpoints over the extracted data: overview, products, changes, quality."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from catalogpulse.api.deps import DB, ChangeFiltersDep, PageNo, PageSize, ProductFiltersDep
from catalogpulse.api.queries import (
    ChangeFilters,
    change_out,
    changes_query,
    count_and_page,
    product_out,
    products_query,
    run_quality,
    run_summary,
)
from catalogpulse.api.schemas import (
    ChangeOut,
    CountBy,
    ErrorOut,
    EventOut,
    FieldCompleteness,
    Overview,
    Page,
    ProductDetail,
    ProductOut,
    Quality,
    SnapshotOut,
    TrendPoint,
)
from catalogpulse.models import ExtractionEvent, ExtractionRun, Product, ProductSnapshot, Source

router = APIRouter(prefix="/api", tags=["data"])


def _runs_with_slug(db, stmt):
    return [run_summary(r, slug) for r, slug in db.execute(stmt).all()]


def _run_select():
    return select(ExtractionRun, Source.slug).join(Source, Source.id == ExtractionRun.source_id)


@router.get("/overview", response_model=Overview)
def overview(db: DB) -> Overview:
    products_total = db.scalar(select(func.count()).select_from(Product)) or 0
    in_stock = db.scalar(select(func.count()).select_from(Product)
                         .where(Product.availability == "in_stock")) or 0
    categories = db.scalar(select(func.count(func.distinct(Product.category)))) or 0
    currencies = db.scalars(select(Product.currency).distinct()).all()
    avg_price = db.scalar(select(func.round(func.avg(Product.price), 2))) if len(currencies) == 1 else None
    by_status = db.execute(select(ExtractionRun.status, func.count())
                           .group_by(ExtractionRun.status)).all()

    def change_count(field: str) -> int:
        return db.scalar(select(func.count()).select_from(ProductSnapshot)
                         .where(ProductSnapshot.changed_fields.any(field))) or 0

    recent = _runs_with_slug(db, _run_select().order_by(ExtractionRun.id.desc()).limit(6))
    last_ok = _runs_with_slug(db, _run_select().where(ExtractionRun.status == "succeeded")
                              .order_by(ExtractionRun.id.desc()).limit(1))
    active = _runs_with_slug(db, _run_select().where(ExtractionRun.status == "running")
                             .order_by(ExtractionRun.id.desc()))
    trend_rows = db.execute(_run_select().where(ExtractionRun.status != "running")
                            .order_by(ExtractionRun.id.desc()).limit(20)).all()
    trend = [TrendPoint(run_id=r.id, started_at=r.started_at, status=r.status,
                        duration_ms=r.duration_ms, records_valid=r.records_valid,
                        records_inserted=r.records_inserted, records_updated=r.records_updated,
                        price_changes=r.price_changes, availability_changes=r.availability_changes,
                        sample=bool((r.config_snapshot or {}).get("max_listing_pages")))
             for r, _ in reversed(trend_rows)]
    changes = [change_out(s, p) for s, p in
               db.execute(changes_query(ChangeFilters()).limit(6)).all()]
    return Overview(
        products_total=products_total, products_in_stock=in_stock, categories_total=categories,
        sources_total=db.scalar(select(func.count()).select_from(Source)) or 0,
        snapshots_total=db.scalar(select(func.count()).select_from(ProductSnapshot)) or 0,
        avg_price=avg_price, currency=currencies[0] if len(currencies) == 1 else None,
        runs_total=sum(n for _, n in by_status),
        runs_by_status=[CountBy(key=k, count=n) for k, n in sorted(by_status)],
        price_changes_total=change_count("price"),
        availability_changes_total=change_count("availability"),
        last_run=recent[0] if recent else None,
        last_successful_run=last_ok[0] if last_ok else None,
        active_runs=active, recent_runs=recent, recent_changes=changes, trend=trend)


@router.get("/products", response_model=Page[ProductOut])
def list_products(db: DB, filters: ProductFiltersDep, page: PageNo = 1,
                  page_size: PageSize = 25) -> Page[ProductOut]:
    rows, total, pages = count_and_page(db, products_query(filters), page, page_size)
    return Page(items=[product_out(p, slug) for p, slug in rows], total=total, page=page,
                page_size=page_size, pages=pages)


@router.get("/products/categories", response_model=list[CountBy])
def categories(db: DB) -> list[CountBy]:
    rows = db.execute(select(Product.category, func.count()).where(Product.category.is_not(None))
                      .group_by(Product.category).order_by(Product.category)).all()
    return [CountBy(key=c, count=n) for c, n in rows]


@router.get("/products/{product_id}", response_model=ProductDetail,
            responses={404: {"model": ErrorOut}})
def get_product(product_id: int, db: DB) -> ProductDetail:
    row = db.execute(select(Product, Source.slug).join(Source, Source.id == Product.source_id)
                     .where(Product.id == product_id)).first()
    if row is None:
        raise HTTPException(404, f"product {product_id} not found")
    p, slug = row
    history = db.scalars(select(ProductSnapshot).where(ProductSnapshot.product_id == p.id)
                         .order_by(ProductSnapshot.observed_at.asc(), ProductSnapshot.id.asc())).all()
    return ProductDetail(**product_out(p, slug).model_dump(), description=p.description,
                         source_url=p.source_url, first_seen_run_id=p.first_seen_run_id,
                         last_seen_run_id=p.last_seen_run_id,
                         history=[SnapshotOut.model_validate(h) for h in history])


@router.get("/changes", response_model=Page[ChangeOut])
def list_changes(db: DB, filters: ChangeFiltersDep, page: PageNo = 1,
                 page_size: PageSize = 25) -> Page[ChangeOut]:
    """Snapshots whose price and/or availability differ from the previous observation."""
    rows, total, pages = count_and_page(db, changes_query(filters), page, page_size)
    return Page(items=[change_out(s, p) for s, p in rows], total=total, page=page,
                page_size=page_size, pages=pages)


_QUALITY_FIELDS = ("external_id", "title", "price", "currency", "availability", "stock_quantity",
                   "rating", "category", "description", "image_url", "product_url")


@router.get("/quality", response_model=Quality)
def quality(db: DB) -> Quality:
    total = db.scalar(select(func.count()).select_from(Product)) or 0
    present_exprs = []
    for name in _QUALITY_FIELDS:
        col = getattr(Product, name)
        expr = col.is_not(None)
        if name in ("title", "description", "category", "image_url", "external_id"):
            expr = expr & (func.length(func.trim(col)) > 0)
        present_exprs.append(func.count().filter(expr))
    counts = db.execute(select(*present_exprs)).one() if total else [0] * len(_QUALITY_FIELDS)
    completeness = [FieldCompleteness(field=f, present=n, total=total,
                                      rate=round(n / total, 4) if total else None)
                    for f, n in zip(_QUALITY_FIELDS, counts, strict=True)]
    dup_urls = db.scalar(select(func.count() - func.count(func.distinct(Product.product_url)))) or 0

    runs = db.scalars(select(ExtractionRun).where(ExtractionRun.status != "running")
                      .order_by(ExtractionRun.id.desc()).limit(20)).all()
    run_q = [run_quality(r) for r in reversed(runs)]
    latest_full = next((q for q in reversed(run_q) if not q.sample), None)

    rejection_types = ("parse_failed", "normalization_failed", "validation_failed",
                       "persist_failed")
    by_type = db.execute(select(ExtractionEvent.event_type, func.count())
                         .where(ExtractionEvent.event_type.in_(rejection_types)
                                | ExtractionEvent.event_type.like("fetch_failed_%"))
                         .group_by(ExtractionEvent.event_type)
                         .order_by(func.count().desc())).all()
    recent = db.scalars(select(ExtractionEvent).where(ExtractionEvent.level == "error")
                        .order_by(ExtractionEvent.id.desc()).limit(10)).all()
    return Quality(products_total=total, field_completeness=completeness,
                   duplicate_product_urls=dup_urls, latest_full_run=latest_full, runs=run_q,
                   rejections_by_type=[CountBy(key=k, count=n) for k, n in by_type],
                   recent_rejections=[EventOut.model_validate(e) for e in recent])
