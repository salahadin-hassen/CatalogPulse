# CatalogPulse

Allowlisted web catalogue extraction with validation, de-duplication, price &
availability history, and honest run metrics.

**Status: Milestone 1** — a working, tested, end-to-end pipeline for the scraping
sandbox [books.toscrape.com](https://books.toscrape.com/), driven from a CLI.
The API, dashboard, worker and the JavaScript-rendered source are later
milestones ([docs/BUILD_PLAN.md](docs/BUILD_PLAN.md)). Design and security
boundaries: [docs/PROJECT_SPEC.md](docs/PROJECT_SPEC.md).

```
discover 50 listing pages → fetch 1,000 product pages (≤4 parallel, ≥250 ms apart)
→ parse → normalise → validate → de-duplicate → upsert products
→ one snapshot per product per run → price/availability change detection
→ run metrics + status (succeeded / partial / failed) + event log
```

## Quick start

Requirements: Python 3.12, PostgreSQL 14+ server binaries (or Docker).

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# Database — option A: isolated local cluster on 127.0.0.1:5434 (no root needed)
scripts/dev-db.sh init            # later: scripts/dev-db.sh start | stop
# Database — option B: docker compose up -d db   (then set the URLs in .env with the password)

cp .env.example .env              # defaults match option A
.venv/bin/catalogpulse migrate
```

## Run the tests (offline, deterministic)

```bash
.venv/bin/pytest --cov            # needs the catalogpulse_test database from either option above
.venv/bin/ruff check src tests migrations
```

No test touches the network. Parsers are tested on pages saved from the real
site (`tests/fixtures/books_toscrape/`); the pipeline is tested end to end
against an in-memory imitation of the site served through `httpx.MockTransport`
(`tests/minisite.py`), so failure cases (timeouts, 5xx, 429 + Retry-After, bad
markup, missing fields, duplicate listings, broken pagination, robots
disallow, DB errors, crashes) are reproducible.

## Run the live extraction (manual, hits the practice site)

```bash
.venv/bin/catalogpulse run books_toscrape --max-pages 1   # ~20 products, quick sample
.venv/bin/catalogpulse run books_toscrape                 # full catalogue, ~1,051 requests
.venv/bin/catalogpulse run books_toscrape                 # again: proves idempotency
.venv/bin/catalogpulse runs                               # history
.venv/bin/catalogpulse report <run_id>                    # stored metrics for one run
.venv/bin/catalogpulse changes                            # price/availability changes
```

`run` exits 0 on `succeeded`, 3 on `partial`, 1 on `failed`, so it can gate scripts.

### Demonstrating change detection

Books to Scrape is static, so real runs will (correctly) report zero changes.
To see detection work against live data, tamper with stored state, then re-run;
the next run observes the site's true values and records the difference:

```bash
psql "postgresql://catalogpulse@127.0.0.1:5434/catalogpulse" -c "
  UPDATE products SET price = price + 5 WHERE external_id = 'a897fe39b1053632';
  UPDATE products SET availability = 'out_of_stock', stock_quantity = 0
   WHERE external_id = '90fa61229261140a';"
.venv/bin/catalogpulse run books_toscrape
.venv/bin/catalogpulse changes --run <new_run_id>
```

## Inspecting the data

```sql
-- products per category
SELECT category, count(*), min(price), max(price) FROM products GROUP BY 1 ORDER BY 2 DESC;
-- one product's history
SELECT r.id AS run, s.observed_at, s.price, s.availability, s.changed_fields
  FROM product_snapshots s JOIN extraction_runs r ON r.id = s.run_id
 WHERE s.product_id = (SELECT id FROM products WHERE external_id = 'a897fe39b1053632')
 ORDER BY s.observed_at;
-- everything that went wrong in a run
SELECT event_type, url, message, context FROM extraction_events
 WHERE run_id = 2 AND level <> 'info';
```

## Layout

```
src/catalogpulse/
  config.py            settings from env (CATALOGPULSE_*)
  logging.py           text/JSON logs, secret redaction
  models.py            SQLAlchemy models (5 tables)
  normalize.py         price/currency/availability/rating parsing
  schemas.py           RawProduct → ProductRecord (Pydantic) contract
  fetch/guard.py       host allowlist, redirect validation, robots.txt
  fetch/fetcher.py     timeouts, retries, backoff, Retry-After, rate limit, concurrency
  sources/             adapter interface + books_toscrape adapter + registry
  pipeline/persist.py  idempotent upsert, snapshots, change detection, savepoints
  pipeline/events.py   audit trail in its own transaction
  pipeline/runner.py   orchestration, dedup, metrics, run status
  cli.py               migrate | sources | run | runs | report | changes
migrations/            Alembic (0001 initial schema)
tests/                 100 tests; fixtures + MiniSite
```

## Compliance

Only allowlisted sources are crawled. Books to Scrape is a site published for
scraping practice; its robots.txt returns 404 (no restrictions) as of
2026-11-28. The crawler identifies itself, is rate-limited, honours robots.txt
and Retry-After, and never uses proxies, CAPTCHA solving, or auth/anti-bot
circumvention. Set `CATALOGPULSE_USER_AGENT` with a contact URL for client
work. robots.txt is not legal authorisation; check each source's terms.
