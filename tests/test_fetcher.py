import asyncio
import random
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from catalogpulse.fetch import Fetcher, FetchError, FetchErrorKind, FetchPolicy, UrlGuard
from catalogpulse.fetch.fetcher import parse_retry_after

URL = "https://books.toscrape.com/index.html"
GUARD = UrlGuard(["books.toscrape.com"])


class Recorder:
    def __init__(self):
        self.sleeps: list[float] = []

    async def __call__(self, s: float) -> None:
        self.sleeps.append(s)


def make(handler, *, policy: FetchPolicy | None = None, sleep=None, clock=None):
    return Fetcher(GUARD, policy or FetchPolicy(min_interval_s=0, max_retries=3), "TestAgent/1",
                   transport=httpx.MockTransport(handler), sleep=sleep or Recorder(),
                   clock=clock or (lambda: 0.0), rng=random.Random(7))


def seq_handler(responses):
    calls = []

    def handler(request):
        calls.append(request)
        item = responses[min(len(calls) - 1, len(responses) - 1)]
        if isinstance(item, Exception):
            raise item
        return item

    handler.calls = calls
    return handler


async def test_success_decodes_utf8_without_charset_and_sends_user_agent():
    h = seq_handler([httpx.Response(200, content="£51.77".encode(), headers={"content-type": "text/html"})])
    async with make(h) as f:
        r = await f.fetch(URL)
    assert r.text == "£51.77" and r.status == 200 and r.attempts == 1
    assert h.calls[0].headers["user-agent"] == "TestAgent/1"
    assert f.stats.requests == 1 and f.stats.succeeded == 1 and f.stats.retries == 0


async def test_timeout_is_retried_then_reported_as_transport_failure():
    sleep = Recorder()
    h = seq_handler([httpx.ReadTimeout("slow")])
    async with make(h, sleep=sleep) as f:
        with pytest.raises(FetchError) as exc:
            await f.fetch(URL)
    assert exc.value.kind is FetchErrorKind.TRANSPORT
    assert exc.value.attempts == 4  # 1 + max_retries
    assert len(h.calls) == 4
    assert f.stats.retries == 3 and f.stats.failed == 1
    assert len(sleep.sleeps) == 3


async def test_timeout_configuration_reaches_httpx():
    async with make(seq_handler([httpx.Response(200)]),
                    policy=FetchPolicy(timeout_s=2.5, min_interval_s=0)) as f:
        assert f._client.timeout.read == 2.5 and f._client.timeout.connect == 2.5


async def test_5xx_then_success():
    h = seq_handler([httpx.Response(503), httpx.Response(500), httpx.Response(200, text="ok")])
    async with make(h) as f:
        r = await f.fetch(URL)
    assert r.text == "ok" and r.attempts == 3
    assert f.stats.retries == 2 and f.stats.by_status == {503: 1, 500: 1, 200: 1}


async def test_retry_limit_on_persistent_5xx():
    h = seq_handler([httpx.Response(502)])
    async with make(h, policy=FetchPolicy(max_retries=2, min_interval_s=0)) as f:
        with pytest.raises(FetchError) as exc:
            await f.fetch(URL)
    assert exc.value.kind is FetchErrorKind.HTTP and exc.value.status == 502
    assert len(h.calls) == 3


@pytest.mark.parametrize("status", [400, 403, 404, 410])
async def test_client_errors_are_not_retried(status):
    h = seq_handler([httpx.Response(status)])
    async with make(h) as f:
        with pytest.raises(FetchError) as exc:
            await f.fetch(URL)
    assert exc.value.status == status and len(h.calls) == 1 and f.stats.retries == 0


async def test_retry_after_seconds_is_honoured():
    sleep = Recorder()
    h = seq_handler([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200)])
    async with make(h, sleep=sleep) as f:
        await f.fetch(URL)
    assert 7.0 in sleep.sleeps


async def test_retry_after_above_cap_fails_instead_of_hammering_or_hanging():
    h = seq_handler([httpx.Response(503, headers={"Retry-After": "3600"})])
    async with make(h, policy=FetchPolicy(max_retry_after_s=60, min_interval_s=0)) as f:
        with pytest.raises(FetchError, match="exceeds cap"):
            await f.fetch(URL)
    assert len(h.calls) == 1


def test_parse_retry_after_http_date():
    now = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
    value = format_datetime(now + timedelta(seconds=30), usegmt=True)
    assert parse_retry_after(value, now=now.timestamp()) == pytest.approx(30)
    assert parse_retry_after("garbage") is None
    assert parse_retry_after(None) is None
    assert parse_retry_after(format_datetime(now - timedelta(seconds=30), usegmt=True),
                             now=now.timestamp()) == 0


def test_backoff_is_exponential_with_full_jitter_and_capped():
    f = make(seq_handler([httpx.Response(200)]),
             policy=FetchPolicy(backoff_base_s=0.5, backoff_cap_s=4))
    for n, ceiling in [(0, 0.5), (1, 1.0), (2, 2.0), (3, 4.0), (8, 4.0)]:
        samples = [f.backoff_delay(n) for _ in range(200)]
        assert all(0 <= s <= ceiling for s in samples)
        assert max(samples) > ceiling * 0.8  # jitter actually spreads across the range


async def test_redirect_to_other_host_is_blocked():
    h = seq_handler([httpx.Response(302, headers={"Location": "http://169.254.169.254/"})])
    async with make(h) as f:
        with pytest.raises(FetchError) as exc:
            await f.fetch(URL)
    assert exc.value.kind is FetchErrorKind.DISALLOWED
    assert len(h.calls) == 1


async def test_redirect_within_allowlist_is_followed():
    h = seq_handler([httpx.Response(301, headers={"Location": "/catalogue/page-1.html"}),
                     httpx.Response(200, text="ok")])
    async with make(h) as f:
        r = await f.fetch(URL)
    assert r.url == "https://books.toscrape.com/catalogue/page-1.html"
    assert r.requested_url == URL


async def test_disallowed_url_never_hits_the_network():
    h = seq_handler([httpx.Response(200)])
    async with make(h) as f:
        with pytest.raises(FetchError) as exc:
            await f.fetch("https://example.com/")
    assert exc.value.kind is FetchErrorKind.DISALLOWED and h.calls == []


async def test_robots_disallow_is_enforced():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/")
        return httpx.Response(200, text="ok")

    async with make(handler) as f:
        await f.load_robots("https://books.toscrape.com/robots.txt")
        assert (await f.fetch(URL)).text == "ok"
        with pytest.raises(FetchError, match="robots"):
            await f.fetch("https://books.toscrape.com/private/x")
    # an absent robots.txt is not a failed page
    async with make(lambda r: httpx.Response(404)) as f2:
        policy = await f2.load_robots("https://books.toscrape.com/robots.txt")
        assert policy.state == "absent" and f2.stats.failed == 0


async def test_per_host_rate_limit_spaces_request_starts():
    sleep = Recorder()
    async with make(lambda r: httpx.Response(200), sleep=sleep,
                    policy=FetchPolicy(min_interval_s=0.5, concurrency=1), clock=lambda: 100.0) as f:
        for _ in range(4):
            await f.fetch(URL)
    # frozen clock: each request must wait one more interval than the previous one
    assert sleep.sleeps == [0.5, 1.0, 1.5]


async def test_concurrency_is_bounded():
    in_flight = 0
    peak = 0

    class SlowTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            nonlocal in_flight, peak
            in_flight += 1
            peak = max(peak, in_flight)
            await asyncio.sleep(0.01)
            in_flight -= 1
            return httpx.Response(200)

    f = Fetcher(GUARD, FetchPolicy(min_interval_s=0, concurrency=3), "T", transport=SlowTransport())
    async with f:
        await asyncio.gather(*(f.fetch(f"{URL}?p={i}") for i in range(12)))
    assert peak == 3
