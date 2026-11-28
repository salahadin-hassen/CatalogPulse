"""SQLAlchemy 2.x ORM models.

Design notes
- `products` holds the *current* state of each product; uniqueness is
  (source_id, external_id) so repeat runs update rather than duplicate.
- `product_snapshots` holds one observation per product per run (price,
  availability, stock) plus the list of fields that changed versus the previous
  observation. History is append-only.
- `extraction_runs` stores counters computed from actual execution.
- `extraction_events` is the audit trail: fetch failures, parse/validation
  rejections (with the redacted raw payload, so nothing is silently dropped),
  persistence failures and run lifecycle markers.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(32))  # e.g. "static_html"
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint("status IN ('active','paused')", name="ck_sources_status"),)


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"))
    external_id: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    availability: Mapped[str] = mapped_column(String(16))
    stock_quantity: Mapped[int | None] = mapped_column(Integer)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    product_url: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str] = mapped_column(Text)  # page the record was extracted from
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_seen_run_id: Mapped[int | None] = mapped_column(ForeignKey("extraction_runs.id"))
    last_seen_run_id: Mapped[int | None] = mapped_column(ForeignKey("extraction_runs.id"))

    snapshots: Mapped[list["ProductSnapshot"]] = relationship(back_populates="product")

    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_products_source_external"),
        CheckConstraint("price >= 0", name="ck_products_price_nonneg"),
        CheckConstraint("rating IS NULL OR rating BETWEEN 0 AND 5", name="ck_products_rating"),
        CheckConstraint(
            "availability IN ('in_stock','out_of_stock','unknown')", name="ck_products_avail"
        ),
        Index("ix_products_source_category", "source_id", "category"),
    )


class ProductSnapshot(Base):
    __tablename__ = "product_snapshots"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    run_id: Mapped[int] = mapped_column(ForeignKey("extraction_runs.id", ondelete="CASCADE"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))
    availability: Mapped[str] = mapped_column(String(16))
    stock_quantity: Mapped[int | None] = mapped_column(Integer)
    # Fields that differ from the previous observation; empty for an unchanged
    # re-observation; ["__new__"] for the first observation of a product.
    changed_fields: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list)
    previous_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    previous_availability: Mapped[str | None] = mapped_column(String(16))

    product: Mapped[Product] = relationship(back_populates="snapshots")

    __table_args__ = (
        UniqueConstraint("product_id", "run_id", name="uq_snapshots_product_run"),
        Index("ix_snapshots_product_observed", "product_id", "observed_at"),
    )


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(16), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    expected_records: Mapped[int | None] = mapped_column(Integer)  # as announced by the source
    pages_discovered: Mapped[int] = mapped_column(Integer, default=0)
    pages_fetched: Mapped[int] = mapped_column(Integer, default=0)
    requests_made: Mapped[int] = mapped_column(Integer, default=0)
    requests_failed: Mapped[int] = mapped_column(Integer, default=0)
    retries: Mapped[int] = mapped_column(Integer, default=0)
    avg_request_ms: Mapped[int | None] = mapped_column(Integer)
    parse_failures: Mapped[int] = mapped_column(Integer, default=0)
    records_extracted: Mapped[int] = mapped_column(Integer, default=0)
    records_valid: Mapped[int] = mapped_column(Integer, default=0)
    records_invalid: Mapped[int] = mapped_column(Integer, default=0)
    records_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    records_inserted: Mapped[int] = mapped_column(Integer, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, default=0)
    records_unchanged: Mapped[int] = mapped_column(Integer, default=0)
    records_failed_persist: Mapped[int] = mapped_column(Integer, default=0)
    price_changes: Mapped[int] = mapped_column(Integer, default=0)
    availability_changes: Mapped[int] = mapped_column(Integer, default=0)
    snapshots_created: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "status IN ('running','succeeded','partial','failed')", name="ck_runs_status"
        ),
        Index("ix_runs_source_started", "source_id", "started_at"),
    )


class ExtractionEvent(Base):
    __tablename__ = "extraction_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("extraction_runs.id", ondelete="CASCADE"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    event_type: Mapped[str] = mapped_column(String(48))
    level: Mapped[str] = mapped_column(String(8), default="info")
    url: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    __table_args__ = (Index("ix_events_run_type", "run_id", "event_type"),)
