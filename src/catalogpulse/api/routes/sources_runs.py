from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from catalogpulse.api.deps import DB, Manager, PageNo, PageSize
from catalogpulse.api.queries import count_and_page, run_detail, run_summary
from catalogpulse.api.run_manager import CoolingDown, SourceBusy, SourcePaused, UnknownSource
from catalogpulse.api.schemas import (
    ErrorOut,
    EventOut,
    Page,
    RunDetail,
    RunStatus,
    RunSummary,
    SourceOut,
    StartRunIn,
    StartRunOut,
)
from catalogpulse.models import ExtractionEvent, ExtractionRun, Product, Source
from catalogpulse.sources import REGISTRY

router = APIRouter(prefix="/api", tags=["sources & runs"])


@router.get("/sources", response_model=list[SourceOut])
def list_sources(db: DB) -> list[SourceOut]:
    """Allowlisted sources: the code registry, joined with their database state."""
    rows = {s.slug: s for s in db.scalars(select(Source))}
    out: list[SourceOut] = []
    for slug, cls in sorted(REGISTRY.items()):
        d = cls.definition
        src = rows.get(slug)
        product_count = run_count = 0
        last_run = active = None
        if src is not None:
            product_count = db.scalar(select(func.count()).select_from(Product)
                                      .where(Product.source_id == src.id)) or 0
            run_count = db.scalar(select(func.count()).select_from(ExtractionRun)
                                  .where(ExtractionRun.source_id == src.id)) or 0
            latest = db.scalar(select(ExtractionRun).where(ExtractionRun.source_id == src.id)
                               .order_by(ExtractionRun.id.desc()).limit(1))
            last_run = run_summary(latest, slug) if latest else None
            active = db.scalar(select(ExtractionRun.id).where(
                ExtractionRun.source_id == src.id, ExtractionRun.status == "running")
                .order_by(ExtractionRun.id.desc()).limit(1))
        out.append(SourceOut(
            slug=slug, name=d.name, base_url=d.base_url, source_type=d.source_type,
            status=src.status if src else "active", allowed_hosts=list(d.allowed_hosts),
            min_interval_s=d.min_interval_s, concurrency=d.concurrency,
            terms=d.extra.get("terms"), registered=src is not None, product_count=product_count,
            run_count=run_count, last_run=last_run, active_run_id=active))
    return out


@router.post("/sources/{slug}/runs", status_code=202, response_model=StartRunOut,
             responses={404: {"model": ErrorOut}, 409: {"model": ErrorOut}, 429: {"model": ErrorOut}})
def start_run(slug: str, manager: Manager, body: StartRunIn | None = None) -> StartRunOut:
    """Start an extraction in the background. Only registry sources can run; there is
    no way to pass a URL. Returns 409 if the source already has a run in progress."""
    try:
        run_id = manager.start(slug, (body or StartRunIn()).max_pages)
    except UnknownSource:
        raise HTTPException(404, f"unknown source {slug!r}") from None
    except SourceBusy:
        raise HTTPException(409, "an extraction for this source is already in progress") from None
    except CoolingDown as exc:
        raise HTTPException(429, str(exc), headers={"Retry-After": str(exc.retry_after_s)}) from None
    except SourcePaused as exc:
        raise HTTPException(409, str(exc)) from None
    return StartRunOut(run_id=run_id, status="running")


@router.get("/runs", response_model=Page[RunSummary])
def list_runs(db: DB, page: PageNo = 1, page_size: PageSize = 20,
              status: RunStatus | None = None,
              source: Annotated[str | None, Query(max_length=64)] = None) -> Page[RunSummary]:
    stmt = (select(ExtractionRun, Source.slug).join(Source, Source.id == ExtractionRun.source_id)
            .order_by(ExtractionRun.id.desc()))
    if status:
        stmt = stmt.where(ExtractionRun.status == status)
    if source:
        stmt = stmt.where(Source.slug == source)
    rows, total, pages = count_and_page(db, stmt, page, page_size)
    return Page(items=[run_summary(r, slug) for r, slug in rows], total=total, page=page,
                page_size=page_size, pages=pages)


def _get_run(db, run_id: int) -> tuple[ExtractionRun, Source]:
    row = db.execute(select(ExtractionRun, Source).join(Source, Source.id == ExtractionRun.source_id)
                     .where(ExtractionRun.id == run_id)).first()
    if row is None:
        raise HTTPException(404, f"run {run_id} not found")
    return row[0], row[1]


@router.get("/runs/{run_id}", response_model=RunDetail, responses={404: {"model": ErrorOut}})
def get_run(run_id: int, db: DB) -> RunDetail:
    run, src = _get_run(db, run_id)
    return run_detail(run, src)


@router.get("/runs/{run_id}/events", response_model=Page[EventOut],
            responses={404: {"model": ErrorOut}})
def run_events(run_id: int, db: DB, page: PageNo = 1, page_size: PageSize = 50,
               level: Literal["info", "warning", "error", "problems"] | None = None,
               event_type: Annotated[str | None, Query(max_length=48)] = None) -> Page[EventOut]:
    """`level=problems` returns warnings and errors together."""
    _get_run(db, run_id)
    stmt = (select(ExtractionEvent).where(ExtractionEvent.run_id == run_id)
            .order_by(ExtractionEvent.id.asc()))
    if level == "problems":
        stmt = stmt.where(ExtractionEvent.level != "info")
    elif level:
        stmt = stmt.where(ExtractionEvent.level == level)
    if event_type:
        stmt = stmt.where(ExtractionEvent.event_type == event_type)
    rows, total, pages = count_and_page(db, stmt, page, page_size)
    return Page(items=[EventOut.model_validate(r[0]) for r in rows], total=total, page=page,
                page_size=page_size, pages=pages)
