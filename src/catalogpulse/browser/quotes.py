"""Source definition, record schema and DOM extraction for quotes.toscrape.com/js/.

The /js/ pages ship quotes as a JavaScript array that is turned into
`div.quote` elements by `document.write` (using jQuery). The raw HTML contains
no quote elements at all, so extraction must run in a real browser and read the
*rendered* DOM, which is what this connector does.
"""

from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from catalogpulse.normalize import clean_text


@dataclass(frozen=True)
class BrowserSourceDefinition:
    """Code-reviewed, allowlisted configuration; never built from user input."""

    slug: str
    name: str
    start_url: str
    allowed_hosts: tuple[str, ...]
    item_selector: str
    min_interval_s: float = 1.0  # between page navigations
    default_max_pages: int = 10
    hard_max_pages: int = 100
    terms: str = ""


QUOTES_JS = BrowserSourceDefinition(
    slug="quotes_toscrape_js",
    name="Quotes to Scrape (JavaScript)",
    start_url="https://quotes.toscrape.com/js/",
    allowed_hosts=("quotes.toscrape.com",),
    item_selector="div.quote",
    min_interval_s=1.0,
    default_max_pages=10,
    terms="Zyte's practice site for scraping exercises; robots.txt returns 404 "
          "(no restrictions) as of 2026-11-28. Login pages are never visited.",
)

# Runs inside the page after rendering. Returns raw strings; Python validates.
EXTRACT_JS = """
(selector) => Array.from(document.querySelectorAll(selector)).map((q) => ({
  text: q.querySelector('.text') ? q.querySelector('.text').textContent : null,
  author: q.querySelector('.author') ? q.querySelector('.author').textContent : null,
  tags: Array.from(q.querySelectorAll('.tags .tag')).map((t) => t.textContent),
}))
"""
NEXT_JS = """
() => { const a = document.querySelector('li.next > a'); return a ? a.getAttribute('href') : null; }
"""

_QUOTE_MARKS = "“”\"‘’'"


class QuoteRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str = Field(min_length=1, max_length=5000)
    author: str = Field(min_length=1, max_length=200)
    tags: list[str] = Field(default_factory=list, max_length=50)
    page_url: HttpUrl
    page_number: int = Field(ge=1)
    position: int = Field(ge=1, description="1-based position on the page")
    extracted_at: datetime

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        if any(not t or len(t) > 100 for t in v):
            raise ValueError("tags must be 1-100 characters")
        return v

    @field_validator("extracted_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("extracted_at must be timezone-aware")
        return v


def normalize_quote_text(raw: str | None) -> str | None:
    """Collapse whitespace and drop the typographic quote marks the site wraps text in."""
    text = clean_text(raw)
    if not text:
        return None
    if len(text) >= 2 and text[0] in _QUOTE_MARKS and text[-1] in _QUOTE_MARKS:
        text = text[1:-1].strip()
    return text or None


def normalize_tags(raw: list[str] | None) -> list[str]:
    out: list[str] = []
    for t in raw or []:
        c = clean_text(t)
        if c and c not in out:
            out.append(c)
    return out
