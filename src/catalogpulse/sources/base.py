"""The adapter contract every catalogue source implements.

An adapter only turns HTML into `ListingPage` / `RawProduct`. It never fetches,
never touches the database and knows nothing about presentation; the
orchestrator (`catalogpulse.pipeline.runner`) wires fetching, normalisation and
persistence around it.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from catalogpulse.schemas import RawProduct


class ParseError(Exception):
    """The page did not have the structure the adapter expects."""

    def __init__(self, url: str, reason: str):
        super().__init__(f"{reason} ({url})")
        self.url = url
        self.reason = reason


@dataclass
class ListingPage:
    url: str
    product_urls: list[str]
    next_url: str | None
    expected_total: int | None = None  # total records the source says it has


@dataclass(frozen=True)
class SourceDefinition:
    """Static, code-reviewed configuration. Never built from user input."""

    slug: str
    name: str
    base_url: str
    source_type: str
    start_url: str
    allowed_hosts: tuple[str, ...]
    min_interval_s: float = 0.25
    concurrency: int = 4
    extra: dict[str, Any] = field(default_factory=dict)

    def to_config(self) -> dict[str, Any]:
        return {
            "start_url": self.start_url,
            "allowed_hosts": list(self.allowed_hosts),
            "min_interval_s": self.min_interval_s,
            "concurrency": self.concurrency,
            **self.extra,
        }


class CatalogAdapter(ABC):
    definition: SourceDefinition

    @abstractmethod
    def parse_listing(self, url: str, html: str) -> ListingPage: ...

    @abstractmethod
    def parse_product(self, url: str, html: str, fetched_at: datetime) -> RawProduct: ...
