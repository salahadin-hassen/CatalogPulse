"""Adapter for https://books.toscrape.com/ (a sandbox built for scraping practice).

Crawl strategy: follow the catalogue's `next` links from the home page (50
listing pages x 20 products), then fetch each product page, which is the only
place the UPC (stable external id), category, description and exact stock count
appear. The listing's "<strong>1000</strong> results" banner is captured as
`expected_total` so the run can prove completeness.
"""

import re
from datetime import datetime

from lxml import html as lxml_html

from catalogpulse.normalize import absolute_url, clean_text
from catalogpulse.schemas import RawProduct
from catalogpulse.sources.base import CatalogAdapter, ListingPage, ParseError, SourceDefinition

DEFINITION = SourceDefinition(
    slug="books_toscrape",
    name="Books to Scrape",
    base_url="https://books.toscrape.com/",
    source_type="static_html",
    start_url="https://books.toscrape.com/index.html",
    allowed_hosts=("books.toscrape.com",),
    # ~4 requests/s across at most 4 connections: gentle for a public sandbox.
    min_interval_s=0.25,
    concurrency=4,
    extra={"terms": "Practice site explicitly provided for scraping exercises; "
                    "robots.txt returns 404 (no restrictions) as of 2026-11-28."},
)


def _doc(url: str, html: str):
    try:
        return lxml_html.fromstring(html)
    except (ValueError, lxml_html.etree.ParserError) as exc:
        raise ParseError(url, f"unparseable HTML: {exc}") from exc


def _first(nodes) -> str | None:
    return nodes[0] if nodes else None


class BooksToScrapeAdapter(CatalogAdapter):
    definition = DEFINITION

    def parse_listing(self, url: str, html: str) -> ListingPage:
        doc = _doc(url, html)
        pods = doc.xpath('//article[contains(concat(" ", normalize-space(@class), " "), " product_pod ")]')
        if not pods:
            raise ParseError(url, "listing page has no product_pod articles")
        product_urls: list[str] = []
        for pod in pods:
            href = _first(pod.xpath(".//h3/a/@href"))
            if not href:
                raise ParseError(url, "product_pod without a title link")
            product_urls.append(absolute_url(url, href))

        next_href = _first(doc.xpath('//li[@class="next"]/a/@href'))
        expected = None
        banner = _first(doc.xpath('//form[contains(@class,"form-horizontal")]/strong[1]/text()'))
        if banner and banner.strip().isdigit():
            expected = int(banner.strip())
        return ListingPage(
            url=url,
            product_urls=product_urls,
            next_url=absolute_url(url, next_href),
            expected_total=expected,
        )

    def parse_product(self, url: str, html: str, fetched_at: datetime) -> RawProduct:
        doc = _doc(url, html)
        main = _first(doc.xpath('//div[contains(@class,"product_main")]'))
        if main is None:
            raise ParseError(url, "product page has no product_main block")

        info: dict[str, str] = {}
        for row in doc.xpath('//table[contains(@class,"table-striped")]//tr'):
            key = clean_text(_first(row.xpath("./th//text()")))
            val = clean_text(" ".join(row.xpath("./td//text()")))
            if key:
                info[key] = val or ""

        rating_class = _first(main.xpath('.//p[contains(@class,"star-rating")]/@class'))
        # Breadcrumb: Home > Books > <Category> > <Title>
        crumbs = [clean_text(t) for t in doc.xpath('//ul[@class="breadcrumb"]/li/a/text()')]
        category = crumbs[2] if len(crumbs) >= 3 else None
        description = _first(doc.xpath('//div[@id="product_description"]/following-sibling::p[1]//text()'))
        if description:
            description = re.sub(r"\s*\.\.\.more$", "", description.strip())

        return RawProduct(
            source_url=url,
            fetched_at=fetched_at,
            external_id=info.get("UPC"),
            title=_first(main.xpath("./h1/text()")),
            description=description,
            # Prefer the table's tax-inclusive price; it equals the headline price here.
            price=info.get("Price (incl. tax)") or _first(main.xpath('.//p[@class="price_color"]/text()')),
            availability=info.get("Availability")
            or " ".join(main.xpath('.//p[contains(@class,"availability")]//text()')),
            rating=rating_class,
            product_url=url,
            image_url=absolute_url(url, _first(doc.xpath('//div[@id="product_gallery"]//img/@src'))),
            category=category,
        )
