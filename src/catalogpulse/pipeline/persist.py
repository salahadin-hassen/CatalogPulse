"""Idempotent persistence of validated records + snapshot/change detection.

Contract: input is `ProductRecord`s for one (source, run). For each record:
- products row is inserted or updated in place (unique on source_id+external_id)
- exactly one snapshot per (product, run) is written; re-persisting the same
  record in the same run is a no-op (ON CONFLICT DO NOTHING)
- the outcome says what changed relative to the stored state

Each record runs inside a SAVEPOINT so one failing row is rolled back on its
own and reported, while the rest of the batch commits. Any failure of the
outer commit rolls back the whole batch and every record in it is reported.
"""

from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from catalogpulse.models import Product, ProductSnapshot
from catalogpulse.schemas import ProductRecord

# Fields compared against stored state to decide "updated" vs "unchanged".
TRACKED_FIELDS = ("title", "description", "price", "currency", "availability", "stock_quantity",
                  "rating", "product_url", "image_url", "category")


@dataclass
class UpsertOutcome:
    external_id: str
    kind: Literal["inserted", "updated", "unchanged"]
    changed_fields: list[str] = field(default_factory=list)

    @property
    def price_changed(self) -> bool:
        return "price" in self.changed_fields

    @property
    def availability_changed(self) -> bool:
        return "availability" in self.changed_fields


@dataclass
class PersistFailure:
    external_id: str
    source_url: str
    error: str


@dataclass
class BatchResult:
    outcomes: list[UpsertOutcome] = field(default_factory=list)
    failures: list[PersistFailure] = field(default_factory=list)
    snapshots_created: int = 0


def _values(rec: ProductRecord) -> dict:
    return {
        "title": rec.title,
        "description": rec.description,
        "price": rec.price,
        "currency": rec.currency,
        "availability": rec.availability,
        "stock_quantity": rec.stock_quantity,
        "rating": rec.rating,
        "product_url": str(rec.product_url),
        "image_url": str(rec.image_url) if rec.image_url else None,
        "category": rec.category,
        "source_url": str(rec.source_url),
    }


def upsert_product(session: Session, source_id: int, run_id: int, rec: ProductRecord
                   ) -> tuple[UpsertOutcome, bool]:
    """Returns (outcome, snapshot_created). Caller owns the transaction."""
    values = _values(rec)
    existing = session.execute(
        select(Product)
        .where(Product.source_id == source_id, Product.external_id == rec.external_id)
        .with_for_update()
    ).scalar_one_or_none()

    if existing is None:
        stmt = (
            pg_insert(Product)
            .values(source_id=source_id, external_id=rec.external_id, first_seen_at=rec.extracted_at,
                    last_seen_at=rec.extracted_at, first_seen_run_id=run_id,
                    last_seen_run_id=run_id, **values)
            .on_conflict_do_nothing(constraint="uq_products_source_external")
            .returning(Product.id)
        )
        new_id = session.execute(stmt).scalar_one_or_none()
        if new_id is not None:
            created = _snapshot(session, new_id, run_id, rec, ["__new__"], None, None)
            return UpsertOutcome(rec.external_id, "inserted"), created
        # Lost a race with a concurrent writer: fall through to the update path.
        existing = session.execute(
            select(Product)
            .where(Product.source_id == source_id, Product.external_id == rec.external_id)
            .with_for_update()
        ).scalar_one()

    changed = [f for f in TRACKED_FIELDS if getattr(existing, f) != values[f]]
    prev_price, prev_avail = existing.price, existing.availability
    for key, val in values.items():
        setattr(existing, key, val)
    if rec.extracted_at > existing.last_seen_at:
        existing.last_seen_at = rec.extracted_at
    existing.last_seen_run_id = run_id
    session.flush()
    created = _snapshot(session, existing.id, run_id, rec, changed, prev_price, prev_avail)
    return UpsertOutcome(rec.external_id, "updated" if changed else "unchanged", changed), created


def _snapshot(session: Session, product_id: int, run_id: int, rec: ProductRecord,
              changed: list[str], prev_price, prev_avail) -> bool:
    stmt = (
        pg_insert(ProductSnapshot)
        .values(product_id=product_id, run_id=run_id, observed_at=rec.extracted_at,
                price=rec.price, currency=rec.currency, availability=rec.availability,
                stock_quantity=rec.stock_quantity, changed_fields=changed,
                previous_price=prev_price if "price" in changed else None,
                previous_availability=prev_avail if "availability" in changed else None)
        .on_conflict_do_nothing(constraint="uq_snapshots_product_run")
        .returning(ProductSnapshot.id)
    )
    return session.execute(stmt).scalar_one_or_none() is not None


def persist_batch(factory: sessionmaker[Session], source_id: int, run_id: int,
                  records: list[ProductRecord]) -> BatchResult:
    result = BatchResult()
    session = factory()
    try:
        for rec in records:
            savepoint = session.begin_nested()
            try:
                outcome, created = upsert_product(session, source_id, run_id, rec)
                savepoint.commit()
            except SQLAlchemyError as exc:
                savepoint.rollback()
                result.failures.append(PersistFailure(rec.external_id, str(rec.source_url),
                                                      _short(exc)))
                continue
            result.outcomes.append(outcome)
            result.snapshots_created += int(created)
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        # Nothing in this batch was stored: report every record as failed.
        return BatchResult(failures=[PersistFailure(r.external_id, str(r.source_url),
                                                    f"batch rollback: {_short(exc)}")
                                     for r in records])
    finally:
        session.close()
    return result


def _short(exc: Exception) -> str:
    text = str(getattr(exc, "orig", None) or exc).strip().splitlines()
    return f"{type(exc).__name__}: {text[0] if text else ''}"[:500]
