"""CSV / JSON downloads. Same filters as the list endpoints, no pagination
(capped), rows read fully before streaming so the DB session is closed early."""

import csv
import io
import json
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from catalogpulse.api.deps import DB, ChangeFiltersDep, ProductFiltersDep
from catalogpulse.api.queries import change_out, changes_query, product_out, products_query
from catalogpulse.csvsafe import safe_cell

router = APIRouter(prefix="/api/exports", tags=["exports"])
EXPORT_LIMIT = 50_000
Fmt = Literal["csv", "json"]

PRODUCT_COLUMNS = ["id", "source_slug", "external_id", "title", "price", "currency",
                   "availability", "stock_quantity", "rating", "category", "product_url",
                   "image_url", "first_seen_at", "last_seen_at"]
CHANGE_COLUMNS = ["snapshot_id", "run_id", "observed_at", "product_id", "external_id", "title",
                  "category", "changed_fields", "previous_price", "price", "price_delta",
                  "currency", "previous_availability", "availability"]


def _scalar(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, list):
        return "|".join(v)
    return v


def _csv(rows: list[dict], columns: list[str]) -> Iterator[str]:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    yield buf.getvalue()
    for row in rows:
        buf.seek(0)
        buf.truncate()
        # Neutralise spreadsheet formula injection in text cells.
        writer.writerow([safe_cell(_scalar(row[c])) for c in columns])
        yield buf.getvalue()


def _json(rows: list[dict]) -> Iterator[str]:
    yield "["
    for i, row in enumerate(rows):
        yield ("," if i else "") + json.dumps({k: _scalar(v) if not isinstance(v, list) else v
                                               for k, v in row.items()})
    yield "]"


def _respond(rows: Iterable[dict], columns: list[str], fmt: Fmt, name: str) -> StreamingResponse:
    rows = list(rows)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    filename = f"catalogpulse-{name}-{stamp}.{fmt}"
    body = _csv(rows, columns) if fmt == "csv" else _json(rows)
    media = "text/csv; charset=utf-8" if fmt == "csv" else "application/json"
    return StreamingResponse(body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Record-Count": str(len(rows))})


@router.get("/products.{fmt}", response_class=StreamingResponse)
def export_products(fmt: Fmt, db: DB, filters: ProductFiltersDep) -> StreamingResponse:
    rows = db.execute(products_query(filters).limit(EXPORT_LIMIT)).all()
    return _respond((product_out(p, slug).model_dump() for p, slug in rows), PRODUCT_COLUMNS,
                    fmt, "products")


@router.get("/changes.{fmt}", response_class=StreamingResponse)
def export_changes(fmt: Fmt, db: DB, filters: ChangeFiltersDep) -> StreamingResponse:
    rows = db.execute(changes_query(filters).limit(EXPORT_LIMIT)).all()
    return _respond((change_out(s, p).model_dump() for s, p in rows), CHANGE_COLUMNS, fmt,
                    "changes")
