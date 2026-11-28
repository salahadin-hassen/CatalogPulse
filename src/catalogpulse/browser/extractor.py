"""Playwright connector: sequential, bounded, allowlisted browser extraction.

Separate from the httpx/lxml product pipeline on purpose: it renders pages in
headless Chromium, reads the rendered DOM, and returns validated QuoteRecords.
It does not write to the products database.

Reliability and safety:
- navigation timeout and render (selector) timeout, both configurable
- bounded retries for timeouts, network errors and 429/5xx; 4xx is final
- one page at a time, with a minimum interval between navigations
- hard page cap, visited-set loop detection
- every browser request (documents, scripts, styles, images, redirect hops)
  goes through a route handler that enforces the host allowlist; anything else
  is aborted and recorded
- robots.txt checked (via the existing httpx fetcher) before the browser starts
- the browser is always closed, including on errors and cancellation
- no stealth plugins, CAPTCHA handling, proxies or fingerprint changes
"""

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urljoin

import httpx
from pydantic import ValidationError

from catalogpulse.browser.quotes import (
    EXTRACT_JS,
    NEXT_JS,
    QUOTES_JS,
    BrowserSourceDefinition,
    QuoteRecord,
    normalize_quote_text,
    normalize_tags,
)
from catalogpulse.config import Settings
from catalogpulse.fetch import Fetcher, FetchPolicy, UrlGuard, UrlNotAllowed
from catalogpulse.logging import get_logger, redact
from catalogpulse.normalize import clean_text

log = get_logger("browser")

# A responder lets tests serve pages from local fixtures *through the real
# browser*: (url) -> (status, body, headers) or None for "not found".
Responder = Callable[[str], tuple[int, str | bytes, dict[str, str]] | None]
ErrorKind = Literal["timeout", "network", "http", "blocked", "render", "robots", "browser"]
Status = Literal["succeeded", "partial", "failed"]
MAX_REDIRECTS = 5


class NavigationError(Exception):
    def __init__(self, kind: ErrorKind, url: str, message: str, status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.url = url
        self.status = status


@dataclass
class QuoteRunResult:
    source: str
    start_url: str
    max_pages: int
    started_at: datetime
    finished_at: datetime | None = None
    status: Status = "failed"
    stop_reason: str = ""
    robots: str = "unchecked"
    pages_visited: list[str] = field(default_factory=list)
    quotes: list[QuoteRecord] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    duplicates: int = 0
    errors: list[dict] = field(default_factory=list)
    blocked_requests: list[str] = field(default_factory=list)
    navigation_retries: int = 0
    redirects: list[dict] = field(default_factory=list)  # {"from", "to"} for page navigations

    @property
    def duration_ms(self) -> int | None:
        if not self.finished_at:
            return None
        return int((self.finished_at - self.started_at).total_seconds() * 1000)

    def summary(self) -> dict:
        return {
            "source": self.source,
            "start_url": self.start_url,
            "status": self.status,
            "stop_reason": self.stop_reason,
            "robots": self.robots,
            "max_pages": self.max_pages,
            "pages_visited": len(self.pages_visited),
            "quotes": len(self.quotes),
            "rejected": len(self.rejected),
            "duplicates": self.duplicates,
            "errors": len(self.errors),
            "blocked_requests": len(self.blocked_requests),
            "navigation_retries": self.navigation_retries,
            "redirects": len(self.redirects),
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "duration_ms": self.duration_ms,
        }


class QuoteExtractor:
    def __init__(
        self,
        settings: Settings,
        definition: BrowserSourceDefinition = QUOTES_JS,
        *,
        responder: Responder | None = None,
        robots_transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        max_retries: int = 2,
    ):
        self.settings = settings
        self.definition = definition
        self.guard = UrlGuard(list(definition.allowed_hosts))
        self.responder = responder
        self.robots_transport = robots_transport
        self.sleep = sleep
        self.max_retries = max_retries
        self.nav_timeout_ms = settings.browser_nav_timeout_s * 1000
        self.render_timeout_ms = settings.browser_render_timeout_s * 1000
        self.browser = None  # exposed so tests can assert cleanup
        # Page navigations that redirected: original URL -> final URL, and the final
        # response already fetched (served once when the browser navigates to it).
        self._nav_redirects: dict[str, str] = {}
        self._prefetched: dict[str, tuple[int, dict, object]] = {}

    def run(self, max_pages: int | None = None) -> QuoteRunResult:
        return asyncio.run(self.run_async(max_pages))

    async def run_async(self, max_pages: int | None = None) -> QuoteRunResult:
        d = self.definition
        limit = d.default_max_pages if max_pages is None else max_pages
        if not 1 <= limit <= d.hard_max_pages:
            raise ValueError(f"max_pages must be between 1 and {d.hard_max_pages}")
        result = QuoteRunResult(source=d.slug, start_url=d.start_url, max_pages=limit,
                                started_at=datetime.now(UTC))
        try:
            robots = await self._check_robots(result)
            if robots is not None:
                await self._crawl(result, limit, robots)
        except NavigationError as exc:
            self._record_error(result, exc)
            result.stop_reason = result.stop_reason or "error"
        except Exception as exc:  # browser launch failures etc.: reported, never swallowed silently
            self._record_error(result, NavigationError("browser", d.start_url,
                                                       f"{type(exc).__name__}: {exc}"))
            result.stop_reason = "error"
        finally:
            result.finished_at = datetime.now(UTC)
        result.status = _decide_status(result)
        log.info("quote extraction finished", extra={"ctx": result.summary()})
        return result

    async def _check_robots(self, result: QuoteRunResult):
        robots_url = urljoin(self.definition.start_url, "/robots.txt")
        policy = FetchPolicy(timeout_s=self.settings.request_timeout_s, max_retries=1,
                             min_interval_s=0, concurrency=1)
        async with Fetcher(self.guard, policy, self.settings.user_agent,
                           transport=self.robots_transport, sleep=self.sleep) as fetcher:
            robots = await fetcher.load_robots(robots_url)
        result.robots = robots.state
        if not robots.allows(self.definition.start_url):
            result.stop_reason = "robots"
            self._record_error(result, NavigationError(
                "robots", self.definition.start_url,
                f"robots.txt ({robots.state}) disallows the start URL; not crawling"))
            return None
        return robots

    async def _crawl(self, result: QuoteRunResult, limit: int, robots) -> None:
        from playwright.async_api import async_playwright

        d = self.definition
        seen: set[tuple[str, str]] = set()
        async with async_playwright() as pw:
            self.browser = await pw.chromium.launch(headless=True,
                                                    channel=self.settings.browser_channel)
            try:
                context = await self.browser.new_context(
                    user_agent=self.settings.user_agent, java_script_enabled=True,
                    service_workers="block", accept_downloads=False)
                context.set_default_timeout(self.nav_timeout_ms)
                await context.route("**/*", lambda route: self._route(route, result))
                page = await context.new_page()

                url: str | None = d.start_url
                visited: set[str] = set()
                while url:
                    if len(result.pages_visited) >= limit:
                        result.stop_reason = "page_limit"
                        break
                    if url in visited:
                        result.stop_reason = "loop"
                        self._record_error(result, NavigationError(
                            "blocked", url, "pagination revisits a page; stopping"))
                        break
                    if not robots.allows(url):
                        result.stop_reason = "robots"
                        self._record_error(result, NavigationError("robots", url,
                                                                   "disallowed by robots.txt"))
                        break
                    visited.add(url)
                    if result.pages_visited:
                        await self.sleep(d.min_interval_s)  # conservative, sequential
                    try:
                        final_url = await self._goto(page, url, result)
                        raw_items, next_href = await self._extract(page, final_url)
                    except NavigationError as exc:
                        self._record_error(result, exc)
                        result.stop_reason = "error"
                        break
                    visited.add(final_url)
                    result.pages_visited.append(final_url)
                    self._collect(result, raw_items, final_url, len(result.pages_visited), seen)

                    if not next_href:
                        result.stop_reason = "last_page"
                        break
                    nxt = urljoin(final_url, next_href)  # relative to where the page really is
                    try:
                        self.guard.check(nxt)
                    except UrlNotAllowed as exc:
                        result.stop_reason = "error"
                        self._record_error(result, NavigationError(
                            "blocked", nxt, f"next link leaves the allowlist: {exc}"))
                        break
                    url = nxt
            finally:
                await self.browser.close()  # also closes contexts and pages

    async def _route(self, route, result: QuoteRunResult) -> None:
        """Allowlist gate for every browser request.

        Redirects are resolved here, hop by hop, and the browser is never handed a
        3xx: Playwright does not route redirect hops the browser follows itself, so
        passing one through would let a redirect chain reach an arbitrary host.
        For page navigations the request is aborted and `_goto` navigates to the
        checked final URL (served from the response fetched here), so the page's
        URL, relative links and provenance all reflect the final location. For
        subresources the final response is served in place."""
        url = route.request.url
        if url.startswith(("data:", "blob:")):
            await route.continue_()
            return
        if url in self._prefetched:  # navigation to an already-resolved redirect target
            await self._fulfill(route, *self._prefetched.pop(url))
            return
        hop = url
        for _ in range(MAX_REDIRECTS + 1):
            try:
                self.guard.check(hop)
            except UrlNotAllowed:
                result.blocked_requests.append(redact(hop))
                await route.abort("blockedbyclient")
                return
            try:
                status, headers, payload = await self._fetch_hop(route, hop)
            except Exception:
                await route.abort("failed")
                return
            location = headers.get("location")
            if 300 <= status < 400 and location:
                hop = urljoin(hop, location)
                continue
            if hop != url and route.request.is_navigation_request():
                self._nav_redirects[url] = hop
                self._prefetched[hop] = (status, headers, payload)
                await route.abort("aborted")
                return
            await self._fulfill(route, status, headers, payload)
            return
        result.blocked_requests.append(redact(hop))
        await route.abort("blockedbyclient")  # too many redirects

    @staticmethod
    async def _fulfill(route, status: int, _headers: dict, payload) -> None:
        if isinstance(payload, tuple):  # responder: (body, headers)
            body, raw_headers = payload
            await route.fulfill(status=status, body=body, headers=raw_headers)
        else:
            await route.fulfill(response=payload)

    async def _fetch_hop(self, route, url: str):
        """One request, never following redirects. Returns (status, lower-cased headers, payload)."""
        if self.responder is not None:  # offline fixtures, served through the browser
            served = self.responder(url)
            if served is None:
                served = (404, "not found", {"content-type": "text/plain"})
            status, body, headers = served
            return status, {k.lower(): v for k, v in headers.items()}, (body, headers)
        response = await route.fetch(url=url, max_redirects=0, timeout=self.nav_timeout_ms)
        return response.status, {k.lower(): v for k, v in response.headers.items()}, response

    async def _goto(self, page, url: str, result: QuoteRunResult) -> str:
        """Navigate to `url`; returns the final URL after any (allowlisted) redirects."""
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import TimeoutError as PlaywrightTimeout

        attempt = 0
        redirects = 0
        while True:
            attempt += 1
            retry_reason: NavigationError | None = None
            try:
                response = await page.goto(url, wait_until="domcontentloaded",
                                           timeout=self.nav_timeout_ms)
            except PlaywrightTimeout:
                retry_reason = NavigationError("timeout", url,
                                               f"navigation timed out after {self.nav_timeout_ms:.0f} ms")
            except PlaywrightError as exc:
                target = self._nav_redirects.pop(url, None)
                if target is not None:  # redirect resolved and checked in _route
                    redirects += 1
                    if redirects > MAX_REDIRECTS:
                        raise NavigationError("blocked", url, "too many redirects") from None
                    result.redirects.append({"from": redact(url), "to": redact(target)})
                    url, attempt = target, 0
                    continue
                msg = str(exc).splitlines()[0]
                kind: ErrorKind = "blocked" if "ERR_BLOCKED_BY_CLIENT" in msg else "network"
                err = NavigationError(kind, url, f"navigation failed: {msg}")
                if kind == "blocked":
                    raise err from None
                retry_reason = err
            else:
                if response is None:
                    raise NavigationError("network", url, "navigation produced no response")
                status = response.status
                if status == 429 or status >= 500:
                    retry_reason = NavigationError("http", url, f"HTTP {status}", status)
                elif status >= 400:
                    raise NavigationError("http", url, f"HTTP {status}", status)
                else:
                    try:
                        self.guard.check(page.url)  # final URL after any redirects
                    except UrlNotAllowed as exc:
                        raise NavigationError("blocked", page.url, f"redirected off-allowlist: {exc}") from None
                    return page.url
            if attempt > self.max_retries:
                retry_reason.args = (f"{retry_reason} (after {attempt} attempts)",)
                raise retry_reason
            result.navigation_retries += 1
            delay = random.uniform(0, min(self.settings.backoff_cap_s,
                                          self.settings.backoff_base_s * 2 ** (attempt - 1)))
            log.warning("navigation retry", extra={"ctx": {"url": url, "reason": str(retry_reason),
                                                           "attempt": attempt}})
            await self.sleep(delay)

    async def _extract(self, page, url: str) -> tuple[list[dict], str | None]:
        from playwright.async_api import TimeoutError as PlaywrightTimeout

        try:
            await page.wait_for_selector(self.definition.item_selector, state="attached",
                                         timeout=self.render_timeout_ms)
        except PlaywrightTimeout:
            raise NavigationError(
                "render", url,
                f"no '{self.definition.item_selector}' elements rendered within "
                f"{self.render_timeout_ms:.0f} ms") from None
        items = await page.evaluate(EXTRACT_JS, self.definition.item_selector)
        next_href = await page.evaluate(NEXT_JS)
        return items, next_href

    def _collect(self, result: QuoteRunResult, raw_items: list[dict], url: str, page_no: int,
                 seen: set[tuple[str, str]]) -> None:
        now = datetime.now(UTC)
        for pos, raw in enumerate(raw_items, start=1):
            text = normalize_quote_text(raw.get("text"))
            author = clean_text(raw.get("author"))
            missing = [f for f, v in (("text", text), ("author", author)) if not v]
            if missing:
                result.rejected.append({"page_url": url, "position": pos,
                                        "reason": f"missing {', '.join(missing)}", "raw": raw})
                continue
            try:
                rec = QuoteRecord(text=text, author=author, tags=normalize_tags(raw.get("tags")),
                                  page_url=url, page_number=page_no, position=pos, extracted_at=now)
            except ValidationError as exc:
                result.rejected.append({
                    "page_url": url, "position": pos, "raw": raw,
                    "reason": "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
                                        for e in exc.errors())})
                continue
            key = (rec.text, rec.author)
            if key in seen:
                result.duplicates += 1
                continue
            seen.add(key)
            result.quotes.append(rec)

    @staticmethod
    def _record_error(result: QuoteRunResult, exc: NavigationError) -> None:
        result.errors.append({"kind": exc.kind, "url": redact(exc.url), "status": exc.status,
                              "message": redact(str(exc))})
        log.error("quote extraction error", extra={"ctx": result.errors[-1]})


def _decide_status(r: QuoteRunResult) -> Status:
    if not r.quotes:
        return "failed"
    if r.errors or r.rejected:
        return "partial"
    return "succeeded"
