from collections.abc import Iterator
from decimal import Decimal
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from catalogpulse.api.queries import (
    Availability,
    ChangeFilters,
    ChangeKind,
    Order,
    ProductFilters,
    ProductSort,
)
from catalogpulse.api.run_manager import RunManager


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_run_manager(request: Request) -> RunManager:
    return request.app.state.run_manager


DB = Annotated[Session, Depends(get_db)]
Manager = Annotated[RunManager, Depends(get_run_manager)]
PageNo = Annotated[int, Query(ge=1, le=100_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]


def product_filters(
    q: Annotated[str | None, Query(max_length=200, description="title contains / exact UPC")] = None,
    source: Annotated[str | None, Query(max_length=64)] = None,
    category: Annotated[str | None, Query(max_length=200)] = None,
    availability: Availability | None = None,
    min_price: Annotated[Decimal | None, Query(ge=0, le=10_000_000)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0, le=10_000_000)] = None,
    min_rating: Annotated[int | None, Query(ge=0, le=5)] = None,
    sort: ProductSort = "title",
    order: Order = "asc",
) -> ProductFilters:
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(422, "min_price must not exceed max_price")
    return ProductFilters(q=q or None, source=source, category=category,
                          availability=availability, min_price=min_price, max_price=max_price,
                          min_rating=min_rating, sort=sort, order=order)


def change_filters(
    kind: ChangeKind = "any",
    run_id: Annotated[int | None, Query(ge=1)] = None,
    product_id: Annotated[int | None, Query(ge=1)] = None,
    source: Annotated[str | None, Query(max_length=64)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> ChangeFilters:
    return ChangeFilters(kind=kind, run_id=run_id, product_id=product_id, source=source,
                         q=q or None)


ProductFiltersDep = Annotated[ProductFilters, Depends(product_filters)]
ChangeFiltersDep = Annotated[ChangeFilters, Depends(change_filters)]
