"""URL allowlisting (SSRF boundary) and robots.txt policy.

Only hosts explicitly configured for a source may be fetched, over http(s), on
default ports, with no embedded credentials. This is checked for the initial
URL *and* every redirect hop, so a redirect cannot steer the crawler to an
internal address or a third-party site.
"""

from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser


class UrlNotAllowed(ValueError):
    pass


class UrlGuard:
    def __init__(self, allowed_hosts: list[str], allowed_schemes: tuple[str, ...] = ("https", "http")):
        if not allowed_hosts:
            raise ValueError("at least one allowed host is required")
        self.allowed_hosts = frozenset(h.lower().rstrip(".") for h in allowed_hosts)
        self.allowed_schemes = allowed_schemes

    def check(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in self.allowed_schemes:
            raise UrlNotAllowed(f"scheme not allowed: {parts.scheme!r}")
        if parts.username or parts.password:
            raise UrlNotAllowed("credentials in URL are not allowed")
        host = (parts.hostname or "").lower().rstrip(".")
        if host not in self.allowed_hosts:
            raise UrlNotAllowed(f"host not allowlisted: {host!r}")
        try:
            port = parts.port
        except ValueError as exc:
            raise UrlNotAllowed("invalid port") from exc
        if port not in (None, 80, 443):
            raise UrlNotAllowed(f"non-default port not allowed: {port}")
        return url

    def resolve_redirect(self, current_url: str, location: str) -> str:
        return self.check(urljoin(current_url, location))


class RobotsPolicy:
    """Wraps urllib's parser. A missing robots.txt (4xx) means no restrictions;
    an unreachable one (5xx/transport) is treated as disallow-all, the
    conservative reading of RFC 9309 section 2.3.1."""

    def __init__(self, user_agent: str):
        self.user_agent = user_agent
        self._parser = RobotFileParser()
        self.state = "unchecked"

    def load(self, status: int | None, text: str | None) -> None:
        self._parser = RobotFileParser()  # parse() appends, so always start fresh
        if status is not None and 200 <= status < 300 and text is not None:
            self._parser.parse(text.splitlines())
            self.state = "parsed"
        elif status is not None and 400 <= status < 500:
            self._parser.parse([])
            self.state = "absent"
        else:
            self._parser.parse(["User-agent: *", "Disallow: /"])
            self.state = "unreachable"

    def allows(self, url: str) -> bool:
        return self._parser.can_fetch(self.user_agent, url)

    def crawl_delay(self) -> float | None:
        delay = self._parser.crawl_delay(self.user_agent)
        return float(delay) if delay is not None else None
