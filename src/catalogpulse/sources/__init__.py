"""Allowlisted source registry. Adding a source means adding reviewed code here;
there is deliberately no way to register an arbitrary URL at runtime."""

from catalogpulse.sources.base import CatalogAdapter, ListingPage, ParseError, SourceDefinition
from catalogpulse.sources.books_toscrape import BooksToScrapeAdapter

REGISTRY: dict[str, type[CatalogAdapter]] = {
    BooksToScrapeAdapter.definition.slug: BooksToScrapeAdapter,
}


def get_adapter(slug: str) -> CatalogAdapter:
    try:
        return REGISTRY[slug]()
    except KeyError:
        raise KeyError(f"unknown source {slug!r}; known: {sorted(REGISTRY)}") from None


__all__ = ["REGISTRY", "CatalogAdapter", "ListingPage", "ParseError", "SourceDefinition",
           "get_adapter"]
