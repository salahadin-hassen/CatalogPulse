# CatalogPulse

Allowlisted web catalogue extraction with validation, de-duplication, price and
availability history, honest run metrics, and a dashboard to run and inspect it all.

![The CatalogPulse product page: the live catalogue drawn as its 50 categories, above live figures from the instance](docs/assets/landing.png)

CatalogPulse is a portfolio project built the way client data-extraction work should
be: complete extraction, validated records, no duplicates, a history of what changed,
and an explicit account of every failure. It runs against two public practice sites:

| Source | Kind | How it is extracted | Where results go |
|---|---|---|---|
| [books.toscrape.com](https://books.toscrape.com/) | Static HTML catalogue, 1,000 products over 50 pages | httpx + lxml pipeline | PostgreSQL: products, per-run snapshots, runs, events |
| [quotes.toscrape.com/js/](https://quotes.toscrape.com/js/) | Quotes rendered by JavaScript in the browser | Playwright (headless Chromium) | JSON and CSV files |

## What it does

- **Extracts a full catalogue**: follows pagination, fetches every product page, and parses
  title, price, currency, availability and stock count, rating, category, description,
  image, UPC and the source URL.
- **Validates and normalises**: typed Pydantic records. Anything that fails is rejected
  with its reason and raw payload stored in the run's event log, never silently dropped.
- **Stores idempotently**: one row per product (unique per source and UPC). Re-running
  updates in place and adds one snapshot per product per run.
- **Detects changes**: price and availability changes between runs, with previous values.
- **Reports honestly**: each run is `succeeded`, `partial` or `failed` from what actually
  happened: failed requests, parse and validation failures, broken pagination, and a
  completeness check against the total the source itself announces.
- **Product site and dashboard**: a public landing page at `/` explains the product with live
  figures from the instance; its hero image is the live catalogue itself, drawn as its 50
  categories. The dashboard at `/app` has light and dark themes that follow the system setting,
  with a toggle that is remembered. The dashboard at `/app` lets you start a run and watch it live, browse runs and their events, search and
  filter products, see each product's history, follow price and stock changes, check
  data quality, and download CSV or JSON.
- **JavaScript-rendered extraction**: a separate Playwright connector for pages whose
  content only exists after scripts run.

## Static versus JavaScript-rendered extraction

**Books to Scrape** serves complete HTML, so a browser would only add cost. The pipeline
fetches pages with httpx (timeouts, bounded retries with jittered backoff, Retry-After,
per-host rate limiting, bounded concurrency) and parses them with lxml.

**Quotes to Scrape `/js/`** ships its quotes as a JavaScript array that the page writes
into the document after loading; the raw HTML contains no quote elements (a test proves
this). The Playwright connector loads each page in headless Chromium, waits for the
rendered `div.quote` elements, and reads the DOM. It writes files rather than database
rows because quotes are not products and don't belong in that schema.

## Architecture

```mermaid
flowchart LR
  subgraph clients[" "]
    UI["React dashboard<br/>(web/)"]
    CLI["CLI<br/>catalogpulse …"]
  end

  subgraph api["FastAPI process (single process)"]
    Routes["REST routes<br/>/api/*"]
    RM["Run manager<br/>background thread per run"]
  end

  subgraph pipeline["Static extraction pipeline"]
    Runner["Runner<br/>orchestration + metrics"]
    Fetcher["Fetcher (httpx)<br/>allowlist · robots.txt · retries · rate limit"]
    Adapter["Source adapter (lxml)<br/>books_toscrape"]
    Validate["Normalise + validate<br/>(Pydantic)"]
    Persist["Persist<br/>upsert · snapshot · change detection"]
  end

  subgraph browser["JavaScript connector"]
    PW["Playwright extractor<br/>allowlisted routing · sequential"]
    Files[("JSON / CSV files")]
  end

  DB[("PostgreSQL<br/>sources · products · product_snapshots<br/>extraction_runs · extraction_events")]
  Books(["books.toscrape.com"])
  Quotes(["quotes.toscrape.com/js/"])

  UI -->|HTTP| Routes
  Routes -->|start run| RM
  Routes -->|read, export| DB
  RM --> Runner
  CLI -->|run| Runner
  CLI -->|quotes| PW
  Runner --> Fetcher --> Books
  Fetcher --> Adapter --> Validate --> Persist --> DB
  Runner -->|metrics, events| DB
  PW --> Quotes
  PW --> Files
```

Data flow for a catalogue run: discover listing pages by following `next` links → fetch
product pages (at most 4 in parallel, at least 250 ms apart) → parse → normalise and
validate → de-duplicate by URL and UPC → upsert products in batches (one savepoint per
record) → write one snapshot per product with the fields that changed → write run
counters and status. Counters are written every couple of seconds while the run is in
progress, which is what the dashboard's live view reads. A PostgreSQL advisory lock
allows one run per source at a time, for the API and the CLI alike.

More detail: [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md) (design, schema, security
boundaries) and [docs/BUILD_PLAN.md](docs/BUILD_PLAN.md) (what was built, what wasn't).

## Technology

| Layer | Choice |
|---|---|
| Extraction | Python 3.12, httpx, lxml; Playwright (optional `browser` extra) |
| Validation | Pydantic v2 |
| Storage | PostgreSQL, SQLAlchemy 2, Alembic, psycopg 3 |
| API | FastAPI, Uvicorn |
| Dashboard | React 19, TypeScript, Vite, Tailwind CSS 4, Lucide icons, hand-drawn SVG charts; Instrument Sans, bundled locally |
| Tests | pytest (+ coverage), Vitest + Testing Library, Playwright |
| CI | GitHub Actions (backend with PostgreSQL service and Chromium, frontend) |

The brief suggested Scrapy; httpx was used instead because the reliability rules
(Retry-After caps, per-host spacing, redirect allowlisting, distinct failure classes,
exact counters) are short to write and fully testable offline, and Scrapy's reactor is
awkward to run from tests, a CLI and an API process. Redis/RQ was not needed for one
machine and two sources; see the execution model below.

## Installation

Requirements: Python 3.12, PostgreSQL 14+ server binaries, Node.js 20+ (24 used), and for
the JavaScript connector a Chromium that Playwright can launch.

```bash
git clone <this repository> catalogpulse && cd catalogpulse
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev,browser]"      # drop ",browser" if you don't need Playwright
.venv/bin/python -m playwright install chromium # or: export CATALOGPULSE_BROWSER_CHANNEL=chrome
cp .env.example .env                            # defaults match the local database below
```

### Database and migrations

```bash
scripts/dev-db.sh init          # user-owned cluster in .devdb/ on 127.0.0.1:5434, no root needed;
                                # creates the catalogpulse and catalogpulse_test databases
.venv/bin/catalogpulse migrate  # Alembic upgrade to head
```

Later sessions: `scripts/dev-db.sh start` / `stop`. Settings come from environment
variables prefixed `CATALOGPULSE_` (or `.env`); see [.env.example](.env.example).

`docker-compose.yml` describes an equivalent PostgreSQL service (`docker compose up -d db`,
then point the URLs in `.env` at it with the password). **It has not been run**: the
machine this was built on has no Docker. The verified path is `scripts/dev-db.sh`.

## Using it

### Dashboard and API

```bash
(cd web && npm ci && npm run build)   # build the dashboard once
.venv/bin/catalogpulse serve          # http://127.0.0.1:8100: product page at /, dashboard at /app, OpenAPI at /docs
```

For frontend work with hot reload, keep `serve` running and run `cd web && npm run dev`
(http://localhost:5180, proxies `/api`).

Dashboard URLs from earlier versions (`/runs/7`, `/products?…`) redirect to their `/app`
equivalents.

![The dashboard overview on real run data](docs/assets/overview.png)

### Execution model and limits

- **Run the API as exactly one process** (`catalogpulse serve`, or `uvicorn` without
  `--workers`). Runs started from the dashboard execute in a background thread inside
  that process with their own database sessions. Multi-worker or multi-replica
  deployment is not supported and has not been tested.
- **There is no separate, durable worker.** If the API process stops, a run in progress
  stops with it; on the next start the API marks it `failed` ("interrupted"). It is not
  resumed or retried.
- **There is no scheduled execution.** Runs start when someone clicks Start extraction or
  runs the CLI (an external scheduler such as cron can call the CLI).

### CLI

| Command | What it does |
|---|---|
| `catalogpulse migrate` | Apply database migrations |
| `catalogpulse sources` | List allowlisted sources |
| `catalogpulse run books_toscrape [--max-pages N]` | Extract the catalogue (or a sample of N listing pages) |
| `catalogpulse runs` | Recent runs |
| `catalogpulse report <run_id>` | Stored metrics for one run |
| `catalogpulse changes [--run <id>]` | Price and availability changes |
| `catalogpulse quotes [--max-pages N] [--out-dir DIR] [--format json\|csv\|both]` | JavaScript source via Playwright (default 10 pages, max 100) |
| `catalogpulse serve [--port 8100]` | API and built dashboard |

`run` and `quotes` exit with 0 on success, 3 on a partial run and 1 on failure (2 for
invalid `quotes` arguments, 4 when `run` finds the source busy), so they can gate scripts.
A full catalogue run sends about 1,051 requests and takes roughly 5 minutes.

### API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/overview` | Totals, run status counts, run timeline, recent runs and changes |
| GET | `/api/sources` | Allowlisted sources with stats, last and active run |
| POST | `/api/sources/{slug}/runs` | Start a run (`{"max_pages": n}` for a sample): 202, or 404 unknown source, 409 already running |
| GET | `/api/runs`, `/api/runs/{id}`, `/api/runs/{id}/events` | History (paginated, status filter), live metrics, event log |
| GET | `/api/products`, `/api/products/{id}`, `/api/products/categories` | Search, filter, sort, paginate; detail with full observation history |
| GET | `/api/changes` | Price and availability changes (`kind`, `run_id`, `product_id`) |
| GET | `/api/quality` | Field completeness, per-run validation and completeness, failures by type |
| GET | `/api/exports/{products,changes}.{csv,json}` | Downloads with the same filters as the list endpoints |

### Exports

- **Dashboard** (`/app`): CSV and JSON buttons on Product explorer and Price monitoring download
  exactly what the current filters show.
- **API**: `/api/exports/...` as above (up to 50,000 rows per download). CSV text cells that
  a spreadsheet would treat as formulas are prefixed with `'`.
- **Quotes**: `catalogpulse quotes` writes `exports/quotes/quotes-<timestamp>.json` (run
  summary, errors, rejected records, blocked requests, quotes) and `.csv` (tags joined
  with `|`). `exports/` is git-ignored.

Small real samples are in [docs/samples/](docs/samples/): the 19 Poetry products, the
recorded changes, and the first page of the live quotes run.

## Testing

```bash
.venv/bin/pytest --cov                    # 138 tests; uses the catalogpulse_test database
.venv/bin/ruff check src tests migrations
cd web && npx tsc -b && npm test && npm run build   # 23 frontend tests
```

- **No test touches the network.** Parsers run on pages saved from the real sites
  (`tests/fixtures/`). The pipeline runs end to end against an in-memory copy of the site
  (`tests/minisite.py`) through `httpx.MockTransport`. That covers timeouts, 5xx, 429 with
  Retry-After, bad markup, missing fields, duplicates, broken pagination, robots.txt
  disallow, database errors and crashes.
- **API tests** use the real FastAPI app and the PostgreSQL test database. They cover
  starting runs in the background, the single-run lock, live progress, input validation,
  exports, interrupted runs and database outages.
- **Browser tests** (`tests/test_quotes_browser.py`) run real headless Chromium against
  local fixtures served by intercepting requests for the allowlisted host. They are
  skipped, with the reason shown, when no browser can launch.
  `CATALOGPULSE_REQUIRE_BROWSER=1` (set in CI) turns that skip into an error.
- **Manual end-to-end check** against a running stack: `cd web && npm run e2e`. It uses the
  installed Google Chrome and starts a real one-page sample crawl from the dashboard.

## Security and compliance

- **Allowlisted sources only.** Sources are defined in code. There is no way to submit a
  URL through the API, CLI or dashboard.
- **SSRF boundary.** Every request must go to an allowlisted host over http(s) on a
  default port, with no credentials in the URL.
  - The httpx fetcher follows redirects itself and checks every hop.
  - The Playwright connector routes every browser request (documents, scripts, styles,
    images) through the same allowlist and resolves redirects hop by hop. Anything else is
    aborted and reported.
- **Politeness.**
  - A descriptive User-Agent; set `CATALOGPULSE_USER_AGENT` with a contact URL for client
    work.
  - robots.txt is checked on every run.
  - Static source: at most 4 parallel requests at least 250 ms apart. Browser source: one
    page at a time, at least 1 s apart.
  - Bounded retries, and Retry-After is honoured up to a cap.
- **No evasion.** No proxies, CAPTCHA solving, stealth plugins, fingerprint changes, or
  login or paywall bypass. No personal data is collected.
- **Secrets** only come from the environment. `.env` is git-ignored. Logs and stored
  events pass through a redactor for URL credentials, bearer tokens and `password=`,
  `token=` or `api_key=` values.
- **Queries** are parameterised via SQLAlchemy. Sort columns come from a fixed list, and
  LIKE wildcards in searches are escaped.
- **Terms.** Both sites are published by Zyte for scraping practice, and both returned 404
  for robots.txt (no restrictions) on 2026-11-28. robots.txt is not legal authorisation:
  check the terms of any real source.

## Practice-data limitations

- **Prices are fictional.** Books to Scrape says its prices and ratings are randomly
  assigned. Every product is in stock and has a currency of GBP.
- **The site is static, so real runs find no changes.** The two changes shown in the
  screenshots come from a documented demonstration: two stored products were edited in the
  database, and the next real run observed the site's actual values and recorded the
  difference. To reproduce:

  ```bash
  psql "postgresql://catalogpulse@127.0.0.1:5434/catalogpulse" -c "
    UPDATE products SET price = price + 5 WHERE external_id = 'a897fe39b1053632';
    UPDATE products SET availability = 'out_of_stock', stock_quantity = 0
     WHERE external_id = '90fa61229261140a';"
  .venv/bin/catalogpulse run books_toscrape
  .venv/bin/catalogpulse changes
  ```

- **Images are hotlinked.** Product images in the dashboard load directly from
  books.toscrape.com.
- **The quotes connector targets one site.** It was verified live once: 10 pages, 100
  quotes, matching the data embedded in each page.

## Screenshots

All taken from the running application on real data (2026-11-28). The product page's
screenshots in `web/public/product/` (dark) and `web/public/product/light/` are captures of the same kind.

| | |
|---|---|
| ![Data sources](docs/assets/data-sources.png) Data sources | ![Product explorer](docs/assets/product-explorer.png) Product explorer |
| ![Product detail](docs/assets/product-detail.png) Product detail | ![Price monitoring](docs/assets/price-monitoring.png) Price monitoring |
| ![Data quality](docs/assets/data-quality.png) Data quality | ![Run detail](docs/assets/run-detail.png) Run detail |
| ![Overview](docs/assets/overview.png) Dashboard overview | ![Product page](docs/assets/landing.png) Product page |
| ![Overview, light theme](docs/assets/overview-light.png) Overview, light theme | |

A 90-second walkthrough script is in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Repository layout

```
src/catalogpulse/
  config.py, logging.py   settings from env (CATALOGPULSE_*); text/JSON logs with redaction
  models.py               SQLAlchemy models (5 tables)
  normalize.py, schemas.py  field parsing; RawProduct → ProductRecord contract
  fetch/                  allowlist guard, robots.txt policy, httpx fetcher
  sources/                adapter interface + books_toscrape adapter + registry
  pipeline/               runner, persistence, event log, per-source lock
  api/                    FastAPI app, routes, run manager (background threads)
  browser/                Playwright connector for quotes.toscrape.com/js/ + JSON/CSV output
  csvsafe.py              CSV formula-injection guard shared by exports
  cli.py                  migrate | sources | run | runs | report | changes | quotes | serve
web/                      React app: product page (/) and dashboard (/app) in src/, unit tests in
                          src/test/, Playwright e2e in e2e/, product screenshots in public/product/
migrations/               Alembic (0001 initial schema)
tests/                    pytest suite and fixtures
docs/                     spec, build plan, demo script, screenshots, sample exports
```
