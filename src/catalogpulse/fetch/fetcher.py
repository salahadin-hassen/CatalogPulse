"""Polite, bounded, observable HTTP fetching.

Responsibilities (and nothing else):
- per-request timeouts
- bounded retries with exponential backoff + full jitter
- honouring Retry-After (seconds or HTTP-date), capped
- per-host minimum interval between request starts (rate limit)
- bounded concurrency (semaphore)
- manual redirect following with allowlist validation of every hop
- classified failures: transport / http / disallowed
- counters for run metrics

Why httpx instead of Scrapy: Scrapy's Twisted reactor cannot be restarted
inside one process, which makes it awkward to call from tests, a CLI and (in
Milestone 3) an RQ worker; its retry/Retry-After behaviour would also need
custom middleware to match the requirements here. A ~200-line fetcher over
httpx is easier to reason about and to test deterministically with
httpx.MockTransport. Revisit if sources grow to need Scrapy's broader crawl
features.
"""

import asyncio
import email.utils
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

import httpx

from catalogpulse.fetch.guard import RobotsPolicy, UrlGuard, UrlNotAllowed
from catalogpulse.logging import get_logger

log = get_logger("fetch")

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
MAX_REDIRECTS = 5


class FetchErrorKind(StrEnum):
    TRANSPORT = "transport"  # timeouts, DNS, connection resets
    HTTP = "http"  # non-2xx final status
    DISALLOWED = "disallowed"  # allowlist / robots / redirect policy


class FetchError(Exception):
    def __init__(self, kind: FetchErrorKind, url: str, message: str, *, status: int | None = None,
                 attempts: int = 0):
        super().__init__(message)
        self.kind = kind
        self.url = url
        self.status = status
        self.attempts = attempts


@dataclass(frozen=True)
class FetchPolicy:
    timeout_s: float = 15.0
    max_retries: int = 3  # retries after the first attempt
    backoff_base_s: float = 0.5
    backoff_cap_s: float = 20.0
    max_retry_after_s: float = 60.0
    min_interval_s: float = 0.25  # per host, between request starts
    concurrency: int = 4


@dataclass
class FetchResult:
    url: str  # final URL after redirects
    requested_url: str
    status: int
    text: str
    elapsed_ms: float
    attempts: int
    fetched_at: datetime


@dataclass
class FetchStats:
    requests: int = 0  # HTTP attempts actually sent
    succeeded: int = 0  # URLs that ended in 2xx
    failed: int = 0  # URLs that ended in FetchError
    retries: int = 0
    total_request_ms: float = 0.0
    by_status: dict[int, int] = field(default_factory=dict)

    @property
    def avg_request_ms(self) -> float | None:
        return self.total_request_ms / self.requests if self.requests else None


def parse_retry_after(value: str | None, now: float | None = None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        dt = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    delta = dt.timestamp() - (now if now is not None else time.time())
    return max(0.0, delta)


class _HostRateLimiter:
    def __init__(self, min_interval_s: float, clock: Callable[[], float], sleep):
        self.min_interval_s = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._next_slot: dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def wait(self, host: str) -> None:
        async with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot.get(host, now))
            self._next_slot[host] = slot + self.min_interval_s
        delay = slot - now
        if delay > 0:
            await self._sleep(delay)

    def push_back(self, host: str, seconds: float) -> None:
        """After a 429/Retry-After, slow the whole host down, not just one request."""
        self._next_slot[host] = max(self._next_slot.get(host, 0.0), self._clock() + seconds)


class Fetcher:
    def __init__(
        self,
        guard: UrlGuard,
        policy: FetchPolicy,
        user_agent: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep=asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        rng: random.Random | None = None,
    ):
        self.guard = guard
        self.policy = policy
        self.user_agent = user_agent
        self.stats = FetchStats()
        self.robots: RobotsPolicy | None = None
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._sem = asyncio.Semaphore(policy.concurrency)
        self._limiter = _HostRateLimiter(policy.min_interval_s, clock, sleep)
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(policy.timeout_s),
            follow_redirects=False,
            headers={"User-Agent": user_agent, "Accept": "text/html,*/*;q=0.5"},
        )

    async def __aenter__(self) -> "Fetcher":
        return self

    async def __aexit__(self, *exc) -> None:
        await self._client.aclose()

    def slow_down_to(self, min_interval_s: float) -> None:
        self._limiter.min_interval_s = max(self._limiter.min_interval_s, min_interval_s)

    def backoff_delay(self, retry_number: int) -> float:
        """Full jitter: uniform(0, min(cap, base * 2**n))."""
        ceiling = min(self.policy.backoff_cap_s, self.policy.backoff_base_s * (2**retry_number))
        return self._rng.uniform(0, ceiling)

    async def load_robots(self, robots_url: str) -> RobotsPolicy:
        # Bypasses fetch() so an absent robots.txt (404) is not counted as a failed page.
        self.guard.check(robots_url)
        policy = RobotsPolicy(self.user_agent)
        try:
            async with self._sem:
                result = await self._fetch_with_retries(robots_url)
            policy.load(result.status, result.text)
        except FetchError as exc:
            policy.load(exc.status, None)
        self.robots = policy
        return policy

    async def fetch(self, url: str, *, check_robots: bool = True) -> FetchResult:
        try:
            self.guard.check(url)
        except UrlNotAllowed as exc:
            self.stats.failed += 1
            raise FetchError(FetchErrorKind.DISALLOWED, url, str(exc)) from exc
        if check_robots and self.robots is not None and not self.robots.allows(url):
            self.stats.failed += 1
            raise FetchError(FetchErrorKind.DISALLOWED, url, "disallowed by robots.txt")

        async with self._sem:
            try:
                result = await self._fetch_with_retries(url)
            except FetchError:
                self.stats.failed += 1
                raise
        self.stats.succeeded += 1
        return result

    async def _fetch_with_retries(self, url: str) -> FetchResult:
        attempt = 0
        while True:
            attempt += 1
            host = httpx.URL(url).host
            await self._limiter.wait(host)
            try:
                response, final_url, elapsed_ms = await self._send_following_redirects(url)
            except UrlNotAllowed as exc:
                raise FetchError(FetchErrorKind.DISALLOWED, url, f"redirect blocked: {exc}",
                                 attempts=attempt) from exc
            except httpx.TransportError as exc:  # includes all timeouts
                if attempt > self.policy.max_retries:
                    raise FetchError(FetchErrorKind.TRANSPORT, url,
                                     f"{type(exc).__name__} after {attempt} attempts",
                                     attempts=attempt) from exc
                delay = self.backoff_delay(attempt - 1)
                log.warning("transport error, retrying", extra={"ctx": {
                    "url": url, "error": type(exc).__name__, "attempt": attempt,
                    "delay_s": round(delay, 2)}})
                self.stats.retries += 1
                await self._sleep(delay)
                continue

            status = response.status_code
            if 200 <= status < 300:
                return FetchResult(
                    url=final_url, requested_url=url, status=status,
                    text=_decode(response), elapsed_ms=elapsed_ms, attempts=attempt,
                    fetched_at=datetime.now(UTC),
                )
            if status in RETRYABLE_STATUS and attempt <= self.policy.max_retries:
                retry_after = parse_retry_after(response.headers.get("Retry-After"))
                if retry_after is not None:
                    if retry_after > self.policy.max_retry_after_s:
                        raise FetchError(FetchErrorKind.HTTP, url,
                                         f"HTTP {status}; Retry-After {retry_after:.0f}s exceeds cap",
                                         status=status, attempts=attempt)
                    delay = retry_after
                    self._limiter.push_back(host, retry_after)
                else:
                    delay = self.backoff_delay(attempt - 1)
                log.warning("retryable HTTP status", extra={"ctx": {
                    "url": url, "status": status, "attempt": attempt, "delay_s": round(delay, 2)}})
                self.stats.retries += 1
                await self._sleep(delay)
                continue
            raise FetchError(FetchErrorKind.HTTP, url, f"HTTP {status}", status=status,
                             attempts=attempt)

    async def _send_following_redirects(self, url: str) -> tuple[httpx.Response, str, float]:
        current = url
        total_ms = 0.0
        for _ in range(MAX_REDIRECTS + 1):
            started = time.perf_counter()
            try:
                response = await self._client.get(current)
                await response.aread()
            finally:
                elapsed = (time.perf_counter() - started) * 1000
                total_ms += elapsed
                self.stats.requests += 1
                self.stats.total_request_ms += elapsed
            self.stats.by_status[response.status_code] = (
                self.stats.by_status.get(response.status_code, 0) + 1)
            if response.is_redirect and "location" in response.headers:
                current = self.guard.resolve_redirect(current, response.headers["location"])
                continue
            return response, current, total_ms
        raise UrlNotAllowed(f"more than {MAX_REDIRECTS} redirects")


def _decode(response: httpx.Response) -> str:
    """Decode with the declared charset, else UTF-8.

    books.toscrape.com sends `Content-Type: text/html` without a charset while
    the document is UTF-8; falling back to latin-1 would turn '£' into 'Â£'.
    """
    if response.charset_encoding:
        return response.text
    return response.content.decode("utf-8", errors="replace")
