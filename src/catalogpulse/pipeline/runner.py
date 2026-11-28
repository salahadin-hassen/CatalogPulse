"""Extraction orchestration for one run of one source.

    discover listing pages -> fetch product pages (bounded, rate-limited)
    -> parse -> normalise/validate -> de-duplicate -> persist in batches
    -> snapshots + change detection -> run metrics + status

Every counter on the run row is incremented from something that actually
happened in this process; nothing is estimated or defaulted to "success".
"""

import asyncio
import time
import traceback
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from catalogpulse.config import Settings
from catalogpulse.db import transaction
from catalogpulse.fetch import Fetcher, FetchError, FetchPolicy, FetchResult, UrlGuard
from catalogpulse.logging import get_logger
from catalogpulse.models import ExtractionRun, Source
from catalogpulse.pipeline.events import EventLog
from catalogpulse.pipeline.persist import BatchResult, persist_batch
from catalogpulse.schemas import ProductRecord, RecordRejected, normalize_product
from catalogpulse.sources.base import CatalogAdapter, ParseError

log = get_logger("runner")

PERSIST_BATCH_SIZE = 100


@dataclass
class RunCounters:
    expected_records: int | None = None
    pages_discovered: int = 0
    pages_fetched: int = 0
    parse_failures: int = 0
    records_extracted: int = 0
    records_valid: int = 0
    records_invalid: int = 0
    records_duplicate: int = 0
    records_inserted: int = 0
    records_updated: int = 0
    records_unchanged: int = 0
    records_failed_persist: int = 0
    price_changes: int = 0
    availability_changes: int = 0
    snapshots_created: int = 0
    listing_pages: int = 0
    unique_products_discovered: int = 0
    listing_incomplete: bool = False
    fatal: str | None = None
    seen_external_ids: set[str] = field(default_factory=set)

    def absorb(self, batch: BatchResult) -> None:
        for o in batch.outcomes:
            if o.kind == "inserted":
                self.records_inserted += 1
            elif o.kind == "updated":
                self.records_updated += 1
            else:
                self.records_unchanged += 1
            self.price_changes += int(o.price_changed)
            self.availability_changes += int(o.availability_changed)
        self.records_failed_persist += len(batch.failures)
        self.snapshots_created += batch.snapshots_created


def ensure_source(factory: sessionmaker[Session], adapter: CatalogAdapter) -> int:
    d = adapter.definition
    with transaction(factory) as s:
        src = s.execute(select(Source).where(Source.slug == d.slug)).scalar_one_or_none()
        if src is None:
            src = Source(slug=d.slug, name=d.name, base_url=d.base_url, source_type=d.source_type,
                         config=d.to_config(), status="active")
            s.add(src)
        else:
            src.name, src.base_url, src.source_type = d.name, d.base_url, d.source_type
            src.config = d.to_config()
        s.flush()
        if src.status != "active":
            raise RuntimeError(f"source {d.slug} is {src.status}; refusing to run")
        return src.id


def decide_status(c: RunCounters, requests_failed: int, limited: bool) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if c.fatal:
        return "failed", [c.fatal]
    if c.listing_pages == 0:
        return "failed", ["no listing page could be fetched"]
    if c.records_valid == 0:
        return "failed", ["no valid records extracted"]
    if c.records_inserted + c.records_updated + c.records_unchanged == 0:
        return "failed", ["no records persisted"]
    if requests_failed:
        reasons.append(f"{requests_failed} request(s) failed")
    if c.parse_failures:
        reasons.append(f"{c.parse_failures} page(s) failed to parse")
    if c.records_invalid:
        reasons.append(f"{c.records_invalid} record(s) rejected by validation")
    if c.records_failed_persist:
        reasons.append(f"{c.records_failed_persist} record(s) failed to persist")
    if c.listing_incomplete:
        reasons.append("pagination stopped before the last listing page")
    if (not limited and c.expected_records is not None
            and len(c.seen_external_ids) < c.expected_records):
        reasons.append(f"catalogue incomplete: {len(c.seen_external_ids)} of "
                       f"{c.expected_records} announced records")
    return ("partial" if reasons else "succeeded"), reasons


class ExtractionRunner:
    def __init__(self, adapter: CatalogAdapter, factory: sessionmaker[Session], settings: Settings,
                 *, transport: httpx.AsyncBaseTransport | None = None, sleep=asyncio.sleep,
                 max_listing_pages: int | None = None):
        self.adapter = adapter
        self.factory = factory
        self.settings = settings
        self.transport = transport
        self.sleep = sleep
        self.max_listing_pages = max_listing_pages
        d = adapter.definition
        self.policy = FetchPolicy(
            timeout_s=settings.request_timeout_s,
            max_retries=settings.max_retries,
            backoff_base_s=settings.backoff_base_s,
            backoff_cap_s=settings.backoff_cap_s,
            max_retry_after_s=settings.max_retry_after_s,
            min_interval_s=d.min_interval_s,
            concurrency=d.concurrency,
        )

    def run(self) -> int:
        return asyncio.run(self.run_async())

    async def run_async(self) -> int:
        return await self.execute(self.create_run())

    def create_run(self) -> int:
        """Register the source and insert a `running` run row; returns its id.

        Split from `execute` so an API can hand the id back before work starts."""
        source_id = ensure_source(self.factory, self.adapter)
        with transaction(self.factory) as s:
            run = ExtractionRun(
                source_id=source_id, status="running", started_at=datetime.now(UTC),
                config_snapshot={
                    **self.adapter.definition.to_config(),
                    "user_agent": self.settings.user_agent,
                    "timeout_s": self.policy.timeout_s,
                    "max_retries": self.policy.max_retries,
                    "max_listing_pages": self.max_listing_pages,
                },
            )
            s.add(run)
            s.flush()
            return run.id

    async def execute(self, run_id: int) -> int:
        with self.factory() as s:
            run = s.get(ExtractionRun, run_id)
            source_id = run.source_id
        t0 = time.perf_counter()
        events = EventLog(self.factory, run_id)
        events.emit("run_started", f"extraction of {self.adapter.definition.slug} started")

        c = RunCounters()
        guard = UrlGuard(list(self.adapter.definition.allowed_hosts))
        fetcher = Fetcher(guard, self.policy, self.settings.user_agent,
                          transport=self.transport, sleep=self.sleep)
        self._progress = _ProgressWriter(self, run_id, c, fetcher)
        try:
            async with fetcher:
                await self._crawl(fetcher, events, c, source_id, run_id)
        except Exception as exc:  # recorded, then the run is closed as failed
            c.fatal = f"{type(exc).__name__}: {exc}"
            events.emit("run_crashed", c.fatal, level="error",
                        context={"traceback": traceback.format_exc()[-4000:]})

        status, reasons = decide_status(c, fetcher.stats.failed, self.max_listing_pages is not None)
        with transaction(self.factory) as s:
            run = s.get(ExtractionRun, run_id)
            _apply_counters(run, c, fetcher)
            run.status = status
            run.finished_at = datetime.now(UTC)
            run.duration_ms = int((time.perf_counter() - t0) * 1000)
            run.error_summary = "; ".join(reasons) or None
        events.emit("run_finished", f"run finished with status {status}",
                    level="info" if status == "succeeded" else "warning",
                    context={"reasons": reasons, "event_counts": events.counts})
        return run_id

    async def _crawl(self, fetcher: Fetcher, events: EventLog, c: RunCounters, source_id: int,
                     run_id: int) -> None:
        d = self.adapter.definition
        robots = await fetcher.load_robots(str(httpx.URL(d.base_url).join("/robots.txt")))
        events.emit("robots_checked", f"robots.txt {robots.state}",
                    context={"state": robots.state, "crawl_delay": robots.crawl_delay()})
        delay = robots.crawl_delay()
        if delay and delay > fetcher.policy.min_interval_s:
            fetcher.slow_down_to(delay)  # never crawl faster than robots.txt asks

        # 1. Pagination discovery: follow `next` links (sequential by nature).
        product_urls: list[str] = []
        seen_urls: set[str] = set()
        visited_listing: set[str] = set()
        url: str | None = d.start_url
        while url:
            if url in visited_listing:
                events.emit("pagination_loop", "listing page revisited; stopping", level="warning",
                            url=url)
                c.listing_incomplete = True
                break
            if self.max_listing_pages is not None and len(visited_listing) >= self.max_listing_pages:
                events.emit("page_limit_reached", f"stopped after {self.max_listing_pages} listing "
                            "page(s) by request", context={"limit": self.max_listing_pages})
                break
            visited_listing.add(url)
            c.pages_discovered += 1
            page = await self._fetch(fetcher, events, url, "listing")
            if page is None:
                c.listing_incomplete = True
                break
            c.pages_fetched += 1
            try:
                listing = self.adapter.parse_listing(page.url, page.text)
            except ParseError as exc:
                c.parse_failures += 1
                c.listing_incomplete = True
                events.emit("parse_failed", exc.reason, level="error", url=url,
                            context={"page_kind": "listing"})
                break
            c.listing_pages += 1
            if listing.expected_total is not None and c.expected_records is None:
                c.expected_records = listing.expected_total
            for purl in listing.product_urls:
                if purl in seen_urls:
                    c.records_duplicate += 1
                    events.emit("duplicate_skipped", "product URL listed twice", url=purl,
                                context={"reason": "url"})
                    continue
                seen_urls.add(purl)
                product_urls.append(purl)
            url = listing.next_url
            await self._progress.maybe_write()
        c.unique_products_discovered = len(product_urls)
        c.pages_discovered += len(product_urls)
        events.emit("discovery_finished",
                    f"{c.listing_pages} listing page(s), {len(product_urls)} product page(s)",
                    context={"expected_records": c.expected_records})
        await self._progress.maybe_write(force=True)

        # 2. Product pages: concurrent (bounded by the fetcher), persisted in batches.
        pending: list[ProductRecord] = []

        async def flush() -> None:
            if not pending:
                return
            batch = list(pending)
            pending.clear()
            result = await asyncio.to_thread(persist_batch, self.factory, source_id, run_id, batch)
            c.absorb(result)
            for f in result.failures:
                events.emit("persist_failed", f.error, level="error", url=f.source_url,
                            context={"external_id": f.external_id})

        tasks = [asyncio.create_task(self._fetch(fetcher, events, u, "product"))
                 for u in product_urls]
        try:
            for fut in asyncio.as_completed(tasks):
                page = await fut
                if page is None:
                    continue
                c.pages_fetched += 1
                await self._progress.maybe_write()
                record = self._extract(page, events, c)
                if record is None:
                    continue
                if record.external_id in c.seen_external_ids:
                    c.records_duplicate += 1
                    events.emit("duplicate_skipped", "same external id seen twice in this run",
                                url=page.url, context={"external_id": record.external_id,
                                                       "reason": "external_id"})
                    continue
                c.seen_external_ids.add(record.external_id)
                pending.append(record)
                if len(pending) >= PERSIST_BATCH_SIZE:
                    await flush()
            await flush()
        finally:
            for t in tasks:
                t.cancel()

    def _extract(self, page: FetchResult, events: EventLog, c: RunCounters) -> ProductRecord | None:
        try:
            raw = self.adapter.parse_product(page.url, page.text, page.fetched_at)
        except ParseError as exc:
            c.parse_failures += 1
            events.emit("parse_failed", exc.reason, level="error", url=page.url,
                        context={"page_kind": "product"})
            return None
        c.records_extracted += 1
        try:
            record = normalize_product(raw)
        except RecordRejected as exc:
            c.records_invalid += 1
            events.emit(f"{exc.stage}_failed", "record rejected", level="error", url=page.url,
                        context={"errors": exc.errors, "raw": exc.raw.as_dict()})
            return None
        c.records_valid += 1
        return record

    async def _fetch(self, fetcher: Fetcher, events: EventLog, url: str, kind: str
                     ) -> FetchResult | None:
        try:
            return await fetcher.fetch(url)
        except FetchError as exc:
            events.emit(f"fetch_failed_{exc.kind.value}", str(exc), level="error", url=url,
                        context={"page_kind": kind, "status": exc.status, "attempts": exc.attempts})
            return None


_COUNTER_FIELDS = ("parse_failures", "records_extracted", "records_valid", "records_invalid",
                   "records_duplicate", "records_inserted", "records_updated", "records_unchanged",
                   "records_failed_persist", "price_changes", "availability_changes",
                   "snapshots_created")


def _apply_counters(run: ExtractionRun, c: RunCounters, fetcher: Fetcher) -> None:
    stats = fetcher.stats
    run.expected_records = c.expected_records
    run.pages_discovered = c.pages_discovered
    run.pages_fetched = c.pages_fetched
    run.requests_made = stats.requests
    run.requests_failed = stats.failed
    run.retries = stats.retries
    run.avg_request_ms = round(stats.avg_request_ms) if stats.avg_request_ms else None
    for name in _COUNTER_FIELDS:
        setattr(run, name, getattr(c, name))


class _ProgressWriter:
    """Writes in-flight counters to the run row at most every `interval_s`, so a
    dashboard can show live progress. Status stays `running` until the end."""

    interval_s = 1.5

    def __init__(self, runner: "ExtractionRunner", run_id: int, c: RunCounters, fetcher: Fetcher):
        self._runner, self._run_id, self._c, self._fetcher = runner, run_id, c, fetcher
        self._last = 0.0

    async def maybe_write(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last < self.interval_s:
            return
        self._last = now
        await asyncio.to_thread(self._write)

    def _write(self) -> None:
        try:
            with transaction(self._runner.factory) as s:
                run = s.get(ExtractionRun, self._run_id)
                if run is not None and run.status == "running":
                    _apply_counters(run, self._c, self._fetcher)
        except Exception:  # progress is best-effort; final counters are written regardless
            log.exception("progress write failed", extra={"ctx": {"run_id": self._run_id}})
