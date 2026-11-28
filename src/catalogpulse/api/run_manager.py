"""Background execution of extraction runs for the API.

Why a thread and not Redis/RQ: one machine, one allowlisted source, runs of a
few minutes. A daemon thread with its own event loop and its own DB sessions
keeps requests responsive with no extra infrastructure. The advisory lock makes
duplicate runs impossible even across processes; if the API process dies
mid-run, the lock is dropped by PostgreSQL and `reap_stale_runs` marks the
orphaned row `failed` on the next start.
"""

import asyncio
import threading
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from catalogpulse.config import Settings
from catalogpulse.db import transaction
from catalogpulse.logging import get_logger
from catalogpulse.models import ExtractionEvent, ExtractionRun, Source
from catalogpulse.pipeline.locks import SourceBusy, SourceRunLock
from catalogpulse.pipeline.runner import ExtractionRunner, ensure_source
from catalogpulse.sources import get_adapter

log = get_logger("api.runs")


class UnknownSource(KeyError):
    pass


class SourcePaused(RuntimeError):
    pass


class CoolingDown(RuntimeError):
    def __init__(self, retry_after_s: int):
        super().__init__(f"the last run started recently; try again in {retry_after_s} s")
        self.retry_after_s = retry_after_s


class RunManager:
    def __init__(self, engine: Engine, factory: sessionmaker[Session], settings: Settings, *,
                 transport_factory: Callable[[], httpx.AsyncBaseTransport] | None = None,
                 sleep=None):
        self.engine = engine
        self.factory = factory
        self.settings = settings
        self._transport_factory = transport_factory
        self._sleep = sleep
        self._threads: dict[int, threading.Thread] = {}

    def start(self, slug: str, max_listing_pages: int | None = None) -> int:
        try:
            adapter = get_adapter(slug)
        except KeyError as exc:
            raise UnknownSource(slug) from exc
        try:
            source_id = ensure_source(self.factory, adapter)
        except RuntimeError as exc:
            raise SourcePaused(str(exc)) from exc

        self._check_cooldown(source_id)
        lock = SourceRunLock(self.engine, source_id).acquire_or_raise()  # may raise SourceBusy
        try:
            kwargs = {"max_listing_pages": max_listing_pages}
            if self._transport_factory:
                kwargs["transport"] = self._transport_factory()
            if self._sleep:
                kwargs["sleep"] = self._sleep
            runner = ExtractionRunner(adapter, self.factory, self.settings, **kwargs)
            run_id = runner.create_run()
        except BaseException:
            lock.release()
            raise
        thread = threading.Thread(target=self._work, args=(runner, run_id, lock),
                                  name=f"extraction-run-{run_id}", daemon=True)
        self._threads[run_id] = thread
        thread.start()
        log.info("extraction run started", extra={"ctx": {"run_id": run_id, "source": slug}})
        return run_id

    def _work(self, runner: ExtractionRunner, run_id: int, lock: SourceRunLock) -> None:
        try:
            asyncio.run(runner.execute(run_id))
        except Exception as exc:  # execute() records its own crashes; this is a last resort
            log.exception("run thread crashed", extra={"ctx": {"run_id": run_id}})
            self._mark_failed(run_id, f"worker crashed: {type(exc).__name__}: {exc}")
        finally:
            lock.release()
            self._threads.pop(run_id, None)

    def is_active(self, run_id: int) -> bool:
        t = self._threads.get(run_id)
        return bool(t and t.is_alive())

    def wait(self, run_id: int, timeout: float | None = None) -> None:
        t = self._threads.get(run_id)
        if t:
            t.join(timeout)

    def _check_cooldown(self, source_id: int) -> None:
        cooldown = self.settings.run_cooldown_s
        if cooldown <= 0:
            return
        with self.factory() as s:
            last = s.scalar(select(ExtractionRun.started_at).where(ExtractionRun.source_id == source_id)
                            .order_by(ExtractionRun.started_at.desc()).limit(1))
        if last is None:
            return
        waited = (datetime.now(UTC) - last).total_seconds()
        if waited < cooldown:
            raise CoolingDown(int(cooldown - waited) + 1)

    def wait_all(self, timeout: float | None = None) -> None:
        for t in list(self._threads.values()):
            t.join(timeout)

    def reap_stale_runs(self) -> list[int]:
        """Mark `running` rows that no live process holds a lock for as failed."""
        reaped: list[int] = []
        with self.factory() as s:
            rows = s.execute(select(ExtractionRun.id, ExtractionRun.source_id)
                             .where(ExtractionRun.status == "running")).all()
        for run_id, source_id in rows:
            if self.is_active(run_id):
                continue
            lock = SourceRunLock(self.engine, source_id)
            if not lock.try_acquire():
                continue  # another process is genuinely running this source
            try:
                self._mark_failed(run_id, "interrupted: process stopped before the run finished")
                reaped.append(run_id)
            finally:
                lock.release()
        return reaped

    def _mark_failed(self, run_id: int, reason: str) -> None:
        now = datetime.now(UTC)
        with transaction(self.factory) as s:
            run = s.get(ExtractionRun, run_id)
            if run is None or run.status != "running":
                return
            run.status = "failed"
            run.finished_at = now
            # When the work actually stopped is unknown, so no duration is invented.
            run.duration_ms = None
            run.error_summary = reason
            s.add(ExtractionEvent(run_id=run_id, occurred_at=now, event_type="run_interrupted",
                                  level="error", message=reason, context={}))


__all__ = ["CoolingDown", "RunManager", "SourceBusy", "SourcePaused", "Source", "UnknownSource"]
