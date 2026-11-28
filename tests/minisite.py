"""A tiny in-memory imitation of books.toscrape.com served through
httpx.MockTransport, so pipeline tests are deterministic and offline.

The markup mirrors the real site's structure (verified against the saved
fixtures in tests/fixtures/books_toscrape)."""

from dataclasses import dataclass, field

import httpx

BASE = "https://books.toscrape.com/"


@dataclass
class Book:
    slug: str
    upc: str
    title: str
    price: str = "£10.00"
    availability: str = "In stock (5 available)"
    rating: str = "Three"
    category: str = "Poetry"


def listing_html(books: list[Book], next_href: str | None, total: int) -> str:
    pods = "".join(
        f"""<article class="product_pod">
          <div class="image_container"><a href="{b.slug}/index.html"><img src="../media/{b.upc}.jpg"></a></div>
          <p class="star-rating {b.rating}"></p>
          <h3><a href="{b.slug}/index.html" title="{b.title}">{b.title[:10]}...</a></h3>
          <div class="product_price"><p class="price_color">{b.price}</p></div>
        </article>"""
        for b in books
    )
    nxt = f'<li class="next"><a href="{next_href}">next</a></li>' if next_href else ""
    return f"""<html><body>
      <form class="form-horizontal"><strong>{total}</strong> results - showing <strong>1</strong></form>
      <ol class="row">{pods}</ol><ul class="pager">{nxt}</ul></body></html>"""


def detail_html(b: Book, *, include_upc: bool = True, include_price: bool = True) -> str:
    rows = []
    if include_upc:
        rows.append(f"<tr><th>UPC</th><td>{b.upc}</td></tr>")
    if include_price:
        rows.append(f"<tr><th>Price (incl. tax)</th><td>{b.price}</td></tr>")
    rows.append(f"<tr><th>Availability</th><td>{b.availability}</td></tr>")
    price_p = f'<p class="price_color">{b.price}</p>' if include_price else ""
    return f"""<html><body>
      <ul class="breadcrumb"><li><a href="../../index.html">Home</a></li>
        <li><a href="../category/books_1/index.html">Books</a></li>
        <li><a href="../category/books/x_2/index.html">{b.category}</a></li>
        <li class="active">{b.title}</li></ul>
      <article class="product_page">
        <div id="product_gallery"><img src="../../media/{b.upc}.jpg"/></div>
        <div class="col-sm-6 product_main"><h1>{b.title}</h1>{price_p}
          <p class="instock availability">{b.availability}</p>
          <p class="star-rating {b.rating}"></p></div>
        <div id="product_description"><h2>Product Description</h2></div><p>About {b.title} ...more</p>
        <table class="table table-striped">{''.join(rows)}</table>
      </article></body></html>"""


Response = tuple[int, str, dict[str, str]]


@dataclass
class MiniSite:
    """Mutable site: tests edit `pages`/`overrides` between runs."""

    pages: dict[str, Response] = field(default_factory=dict)
    # url -> list of responses served in order before falling back to `pages`
    sequences: dict[str, list[Response | Exception]] = field(default_factory=dict)
    hits: dict[str, int] = field(default_factory=dict)

    @classmethod
    def catalogue(cls, books_per_page: list[list[Book]], total: int | None = None) -> "MiniSite":
        site = cls()
        all_books = [b for page in books_per_page for b in page]
        total = len(all_books) if total is None else total
        for i, books in enumerate(books_per_page, start=1):
            url = BASE + "index.html" if i == 1 else f"{BASE}catalogue/page-{i}.html"
            nxt_n = i + 1
            if i == 1:
                nxt = f"catalogue/page-{nxt_n}.html" if nxt_n <= len(books_per_page) else None
                html = _root_listing(books, nxt, total)
            else:
                nxt = f"page-{nxt_n}.html" if nxt_n <= len(books_per_page) else None
                html = listing_html(books, nxt, total)
            site.pages[url] = (200, html, {})
        for b in all_books:
            site.set_book(b)
        return site

    def set_book(self, b: Book, **kw) -> None:
        self.pages[f"{BASE}catalogue/{b.slug}/index.html"] = (200, detail_html(b, **kw), {})

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.hits[url] = self.hits.get(url, 0) + 1
        seq = self.sequences.get(url)
        if seq:
            item = seq.pop(0)
            if isinstance(item, Exception):
                raise item
            status, body, headers = item
        elif url in self.pages:
            status, body, headers = self.pages[url]
        else:
            status, body, headers = 404, "not found", {}
        return httpx.Response(status, content=body.encode("utf-8"),
                              headers={"content-type": "text/html", **headers})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


def _root_listing(books: list[Book], nxt: str | None, total: int) -> str:
    # On the real site, product links on /index.html are prefixed with catalogue/.
    html = listing_html(books, nxt, total)
    for b in books:
        html = html.replace(f'href="{b.slug}/', f'href="catalogue/{b.slug}/')
        html = html.replace('src="../media/', 'src="media/')
    return html


def books(n: int, start: int = 1) -> list[Book]:
    return [Book(slug=f"book-{i}_{i}", upc=f"upc{i:04d}", title=f"Book {i}",
                 price=f"£{10 + i}.50") for i in range(start, start + n)]


async def no_sleep(_seconds: float) -> None:
    return None
