"""API response models (these drive the OpenAPI document)."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["running", "succeeded", "partial", "failed"]


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RunSummary(_ORM):
    id: int
    source_slug: str
    status: RunStatus
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    expected_records: int | None
    pages_discovered: int
    pages_fetched: int
    records_valid: int
    records_invalid: int
    records_inserted: int
    records_updated: int
    records_unchanged: int
    requests_failed: int
    price_changes: int
    availability_changes: int
    sample: bool = Field(description="True when the run was limited to N listing pages")
    error_summary: str | None


class RunDetail(RunSummary):
    source_name: str
    config_snapshot: dict[str, Any]
    requests_made: int
    retries: int
    avg_request_ms: int | None
    parse_failures: int
    records_extracted: int
    records_duplicate: int
    records_failed_persist: int
    snapshots_created: int
    extraction_success_rate: float | None
    validation_success_rate: float | None
    completeness_rate: float | None = Field(
        description="valid unique records / records announced by the source (full runs only)")
    progress: float | None = Field(description="pages fetched / discovered while running")
    elapsed_ms: int


class EventOut(_ORM):
    id: int
    occurred_at: datetime
    event_type: str
    level: str
    url: str | None
    message: str
    context: dict[str, Any]


class SourceOut(BaseModel):
    slug: str
    name: str
    base_url: str
    source_type: str
    status: str
    allowed_hosts: list[str]
    min_interval_s: float
    concurrency: int
    terms: str | None
    registered: bool = Field(description="False until the first run creates its DB row")
    product_count: int
    run_count: int
    last_run: RunSummary | None
    active_run_id: int | None


class StartRunIn(BaseModel):
    max_pages: int | None = Field(default=None, ge=1, le=100,
                                  description="Sample run: stop after N listing pages")


class StartRunOut(BaseModel):
    run_id: int
    status: RunStatus


class ProductOut(_ORM):
    id: int
    source_slug: str
    external_id: str
    title: str
    price: Decimal
    currency: str
    availability: str
    stock_quantity: int | None
    rating: int | None
    category: str | None
    product_url: str
    image_url: str | None
    first_seen_at: datetime
    last_seen_at: datetime


class SnapshotOut(_ORM):
    run_id: int
    observed_at: datetime
    price: Decimal
    currency: str
    availability: str
    stock_quantity: int | None
    changed_fields: list[str]
    previous_price: Decimal | None
    previous_availability: str | None


class ProductDetail(ProductOut):
    description: str | None
    source_url: str
    first_seen_run_id: int | None
    last_seen_run_id: int | None
    history: list[SnapshotOut]


class ChangeOut(BaseModel):
    snapshot_id: int
    run_id: int
    observed_at: datetime
    product_id: int
    external_id: str
    title: str
    category: str | None
    changed_fields: list[str]
    price: Decimal
    previous_price: Decimal | None
    price_delta: Decimal | None
    currency: str
    availability: str
    previous_availability: str | None


class CountBy(BaseModel):
    key: str
    count: int


class TrendPoint(BaseModel):
    run_id: int
    started_at: datetime
    status: RunStatus
    duration_ms: int | None
    records_valid: int
    records_inserted: int
    records_updated: int
    price_changes: int
    availability_changes: int
    sample: bool


class Overview(BaseModel):
    products_total: int
    products_in_stock: int
    categories_total: int
    sources_total: int
    snapshots_total: int
    avg_price: Decimal | None
    currency: str | None
    runs_total: int
    runs_by_status: list[CountBy]
    price_changes_total: int
    availability_changes_total: int
    last_run: RunSummary | None
    last_successful_run: RunSummary | None
    active_runs: list[RunSummary]
    recent_runs: list[RunSummary]
    recent_changes: list[ChangeOut]
    trend: list[TrendPoint]


class FieldCompleteness(BaseModel):
    field: str
    present: int
    total: int
    rate: float | None


class RunQuality(BaseModel):
    run_id: int
    started_at: datetime
    status: RunStatus
    sample: bool
    records_extracted: int
    records_valid: int
    records_invalid: int
    parse_failures: int
    requests_failed: int
    expected_records: int | None
    validation_success_rate: float | None
    extraction_success_rate: float | None
    completeness_rate: float | None


class Quality(BaseModel):
    products_total: int
    field_completeness: list[FieldCompleteness]
    duplicate_product_urls: int
    latest_full_run: RunQuality | None
    runs: list[RunQuality]
    rejections_by_type: list[CountBy]
    recent_rejections: list[EventOut]


class ErrorOut(BaseModel):
    detail: str
