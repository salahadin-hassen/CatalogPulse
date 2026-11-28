"""Run event log. Writes in its own short transaction so events survive a
rollback of the data they describe (that is exactly when they matter)."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from catalogpulse.db import transaction
from catalogpulse.logging import get_logger, redact
from catalogpulse.models import ExtractionEvent

log = get_logger("events")

_LOG_LEVELS = {"info": 20, "warning": 30, "error": 40}


class EventLog:
    def __init__(self, factory: sessionmaker[Session], run_id: int):
        self._factory = factory
        self.run_id = run_id
        self.counts: dict[str, int] = {}
        self.samples: dict[str, list[str]] = {}

    def emit(self, event_type: str, message: str, *, level: str = "info", url: str | None = None,
             context: dict[str, Any] | None = None) -> None:
        message = redact(message)
        context = redact(context or {})
        url = redact(url) if url else None
        self.counts[event_type] = self.counts.get(event_type, 0) + 1
        if level != "info":
            self.samples.setdefault(event_type, [])
            if len(self.samples[event_type]) < 3:
                self.samples[event_type].append(f"{message}" + (f" [{url}]" if url else ""))
        log.log(_LOG_LEVELS.get(level, 20), f"{event_type}: {message}",
                extra={"ctx": {"run_id": self.run_id, "url": url, **context}})
        try:
            with transaction(self._factory) as s:
                s.add(ExtractionEvent(run_id=self.run_id, occurred_at=datetime.now(UTC),
                                      event_type=event_type, level=level, url=url,
                                      message=message, context=context))
        except Exception:  # never let audit logging crash a run; the log line above survives
            log.exception("failed to persist extraction event", extra={"ctx": {"run_id": self.run_id}})
