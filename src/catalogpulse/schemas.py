"""The internal, source-independent record schema (the extraction/persistence contract).

Source adapters emit `RawProduct` (strings exactly as found on the page plus
provenance). `normalize_product` turns it into a validated `ProductRecord`;
persistence only ever sees `ProductRecord`.
"""

from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator

from catalogpulse.normalize import (
    NormalizationError,
    clean_text,
    parse_availability,
    parse_price,
    parse_rating,
)


@dataclass
class RawProduct:
    """Unprocessed field values from one product page (all optional)."""

    source_url: str
    fetched_at: datetime
    external_id: str | None = None
    title: str | None = None
    description: str | None = None
    price: str | None = None
    availability: str | None = None
    rating: str | None = None
    product_url: str | None = None
    image_url: str | None = None
    category: str | None = None

    def as_dict(self) -> dict:
        d = asdict(self)
        d["fetched_at"] = self.fetched_at.isoformat()
        return d


class ProductRecord(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    external_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    title: str = Field(min_length=1, max_length=1000)
    description: str | None = Field(default=None, max_length=20000)
    price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    availability: Literal["in_stock", "out_of_stock", "unknown"]
    stock_quantity: int | None = Field(default=None, ge=0)
    rating: int | None = Field(default=None, ge=0, le=5)
    product_url: HttpUrl
    image_url: HttpUrl | None = None
    category: str | None = Field(default=None, max_length=200)
    source_url: HttpUrl
    extracted_at: datetime

    @field_validator("extracted_at")
    @classmethod
    def _tz_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("extracted_at must be timezone-aware")
        return v


class RecordRejected(Exception):
    """A raw record could not be normalised or failed validation."""

    def __init__(self, stage: Literal["normalization", "validation"], errors: list[dict],
                 raw: RawProduct):
        super().__init__(f"{stage} failed: {errors}")
        self.stage = stage
        self.errors = errors
        self.raw = raw


def normalize_product(raw: RawProduct) -> ProductRecord:
    errors: list[dict] = []
    price = currency = None
    availability, qty = "unknown", None
    rating = None
    try:
        price, currency = parse_price(raw.price)
    except NormalizationError as e:
        errors.append({"field": e.field, "reason": e.reason})
    try:
        availability, qty = parse_availability(raw.availability)
    except NormalizationError as e:  # pragma: no cover - parse_availability never raises today
        errors.append({"field": e.field, "reason": e.reason})
    try:
        rating = parse_rating(raw.rating)
    except NormalizationError as e:
        errors.append({"field": e.field, "reason": e.reason})
    if errors:
        raise RecordRejected("normalization", errors, raw)

    try:
        return ProductRecord(
            external_id=clean_text(raw.external_id) or "",
            title=clean_text(raw.title) or "",
            description=clean_text(raw.description),
            price=price,
            currency=currency,
            availability=availability,
            stock_quantity=qty,
            rating=rating,
            product_url=raw.product_url or raw.source_url,
            image_url=raw.image_url,
            category=clean_text(raw.category),
            source_url=raw.source_url,
            extracted_at=raw.fetched_at,
        )
    except ValidationError as exc:
        raise RecordRejected(
            "validation",
            [{"field": ".".join(map(str, e["loc"])), "reason": e["msg"]} for e in exc.errors()],
            raw,
        ) from exc
