# CatalogPulse — Project Specification

## Problem statement

Businesses that sell, resell or benchmark products often depend on catalogue
data they do not own: competitor prices, distributor stock levels, supplier
catalogues. They commission scrapers that work once, then quietly break, or
store duplicates, or report "success" when half the pages failed. What they
actually need is a **pipeline**: complete extraction, validated records, no
duplicates, history of price and stock changes, and an honest account of
every failure.

CatalogPulse is that pipeline for **explicitly allowlisted, permitted** public
sources. Milestone 1 proves it end to end against the scraping sandbox
`books.toscrape.com` (1,000 products over 50 pages).

## Target customer

- E-commerce operators and small retailers who monitor competitor or supplier prices.
- Agencies and analysts who need a repeatable catalogue dataset with provenance.
- The buyer on a freelance marketplace who asks for "scrape this catalogue,
  put it in a database, tell me when prices change, and don't break".

## Core user journeys

1. **Extract a catalogue.** Operator runs `catalogpulse run <source>` → the pipeline
   discovers listing pages, fetches every product page, normalises, validates,
   de-duplicates and stores products, then prints a completion summary
   computed from stored run metrics.
2. **Re-run and monitor.** A later run updates existing products in place
   (no duplicates), adds one snapshot per product, and counts price and
   availability changes. `catalogpulse changes` lists them.
3. **Audit a run.** `catalogpulse runs` / `report <id>` show status
   (`succeeded` / `partial` / `failed`) and every counter; failures and
   rejected records are in `extraction_events` with redacted context and the raw
   payload, so nothing is silently dropped.
4. **Use the dashboard.** Start a run and watch it live, explore products and history,
   follow changes, check data quality, and export CSV/JSON.
5. **Extract a JavaScript-rendered page.** `catalogpulse quotes` renders
   quotes.toscrape.com/js/ in headless Chromium and writes JSON/CSV.
6. *(Not built)* Scheduled runs on a durable background worker.

## Architecture

```
            ┌────────── catalogpulse.cli / FastAPI (runs in a background thread) ────────────┐
            │                                                                                │
            ▼                                                                                │
 pipeline.runner.ExtractionRunner  ── orchestrates one run, owns RunCounters & run status    │
   │        │            │               │                       │                           │
   │        ▼            ▼               ▼                       ▼                           │
   │  fetch.Fetcher   sources.<adapter>  schemas.normalize_product  pipeline.persist          │
   │  (HTTP policy)   (HTML → Raw*)     (Raw → ProductRecord)      (idempotent upsert,       │
   │   │                                 uses normalize.*           snapshots, savepoints)   │
   │   └─ fetch.guard (allowlist, redirects, robots.txt)                                     │
   ▼                                                                                         │
 pipeline.events.EventLog ─── extraction_events (own transaction)                            │
                                                                                             │
 PostgreSQL: sources · products · product_snapshots · extraction_runs · extraction_events ◄──┘
```

Boundaries, and why they are where they are:

| Component | Knows about | Does not know about |
|---|---|---|
| `sources/*` adapter | HTML structure of one site | HTTP, database, metrics |
| `fetch.Fetcher` | timeouts, retries, rate limits, redirects, robots | HTML, records |
| `schemas` / `normalize` | field formats, validation rules | where data came from |
| `pipeline.persist` | `ProductRecord`, tables, transactions | HTTP, HTML |
| `pipeline.runner` | wiring + counting | site-specific parsing |

The contract between extraction and persistence is `ProductRecord` (Pydantic,
frozen). New sources implement `CatalogAdapter.parse_listing/parse_product`
and register in `sources/__init__.py`; nothing else changes.

### Stack decisions

| Choice | Reason |
|---|---|
| **httpx + lxml instead of Scrapy** (deviation from the brief, deliberate) | Requirements (Retry-After honouring with caps, per-host spacing, redirect allowlisting, distinct failure classes, exact counters) are ~250 lines over httpx and fully testable offline with `httpx.MockTransport`. Scrapy's Twisted reactor can't be restarted in-process, which complicates tests, a CLI and an RQ worker, and would need custom middleware for the same behaviour. Revisit if a source needs Scrapy-scale crawl features. |
| lxml XPath | Fast, strict, already a transitive standard; no need for BeautifulSoup. |
| Pydantic v2 | Validation contract between extraction and persistence. |
| SQLAlchemy 2 + Alembic + psycopg 3 | Parameterised queries, `ON CONFLICT`, savepoints, migrations. |
| FastAPI + React dashboard; no Redis/RQ | Runs execute in a thread of a single API process (see README, execution model). A queue was not needed for one machine and small sources. |
| Playwright for the JavaScript source only | A browser costs far more than an HTTP request, so it's used only where content is rendered by scripts. |

## Database design

| Table | Purpose | Key constraints |
|---|---|---|
| `sources` | Allowlisted source definitions (mirrored from code, never user-supplied) | `slug` unique; status ∈ active/paused |
| `products` | Current state per product | **unique (source_id, external_id)**; price ≥ 0; rating 0–5; availability enum; `first/last_seen_at`, `first/last_seen_run_id`; `source_url` provenance |
| `product_snapshots` | One observation per product per run: price, currency, availability, stock, `changed_fields[]`, previous price/availability | **unique (product_id, run_id)** → re-persisting a run is a no-op |
| `extraction_runs` | Status, timings, config snapshot, and every counter (pages, requests, retries, records by outcome, changes) | status ∈ running/succeeded/partial/failed |
| `extraction_events` | Audit trail: fetch failures by class, parse/normalisation/validation rejections with raw payload, persistence failures, lifecycle | indexed (run_id, event_type) |

`external_id` for Books to Scrape is the UPC from the product page. Snapshots
are written every run (not only on change) so "seen in run N at price P" is
provable; at ~1k rows/run this is cheap, and `changed_fields` makes change
queries trivial.

## Run status rules

- **failed** — crash, no listing page fetched, no valid records, or nothing persisted.
- **partial** — completed but with any failed request, parse failure, rejected
  record, persistence failure, broken pagination, or fewer unique products
  than the source announces.
- **succeeded** — none of the above.

A run is never reported as succeeded because it finished; it must earn it.

## Security boundaries

- **Allowlist only.** Sources are code-reviewed `SourceDefinition`s. No runtime
  URL input in M1. `UrlGuard` enforces exact host match, http(s) only, default
  ports, no userinfo — checked on the first URL **and every redirect hop**
  (redirects are followed manually, max 5). This is the SSRF boundary.
- **robots.txt** fetched each run; 4xx = no restrictions, 5xx/unreachable =
  disallow all; `Crawl-delay` can only slow the crawler down. robots.txt is not
  legal authorisation: each source records its terms basis in its definition.
- **Politeness:** descriptive User-Agent, ≤4 concurrent connections,
  ≥250 ms between request starts per host, bounded retries, Retry-After honoured
  (and a run gives up rather than wait beyond a 60 s cap).
- **No evasion:** no proxies, CAPTCHA solving, auth bypass, header spoofing or
  anti-bot circumvention, ever. No personal data is collected.
- **Secrets** only via environment (`CATALOGPULSE_DATABASE_URL`); `.env` is
  git-ignored. All log lines and stored events pass through `redact()`
  (URL credentials, bearer tokens, `password=`/`token=`/`api_key=` patterns).
- **Database access** is SQLAlchemy-parameterised throughout; no raw string SQL
  with data. Source configs are data, never executed.

## Milestones

| # | Scope |
|---|---|
| **1** | ✅ Static catalogue pipeline: fetch policy, adapter, normalisation, validation, dedup, persistence, snapshots, run metrics, CLI, tests, CI. |
| 2 | ✅ FastAPI API + CSV/JSON export; React/Vite/Tailwind dashboard with honest empty states. |
| 3 | ✗ Not built: durable worker and schedules. (Runs are already triggered from the API, in-process.) |
| 4 | ✅ Playwright connector for `quotes.toscrape.com/js/` (separate connector, JSON/CSV output, not stored in the products schema). |
| 5 | ✗ Not built: alerting on price/availability changes; second static source to prove multi-source. |

## Acceptance criteria (Milestone 1)

- Full live crawl collects all products the source announces (1,000) across all 50 pages.
- Every stored product has title, price, currency, availability, rating, URLs, category, UPC, provenance.
- Repeat run: 0 inserted, 0 duplicate products, +1 snapshot per product.
- A changed price/availability is detected and recorded with previous value.
- Run metrics are computed from the run and match database contents.
- Failure classes (transport, HTTP, parse, validation, persistence) are distinct, tested, and recorded.
- Tests run offline from saved fixtures; CI does not touch the network.
- A new developer can reproduce from the README.
