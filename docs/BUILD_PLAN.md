# CatalogPulse — Build Plan

Each milestone ends with: tests green offline, a live run (where a live source
is involved) with its real numbers recorded, and docs updated. Nothing is
committed, pushed or deployed without the owner's go-ahead.

## Milestone 1 — Static catalogue pipeline ✅ (this delivery)

| Step | Deliverable | Verified by |
|---|---|---|
| 1 | Project skeleton, isolated dev DB (`scripts/dev-db.sh`, port 5434), settings from env | `catalogpulse migrate` |
| 2 | `fetch.guard`: host allowlist, scheme/port/userinfo rules, redirect validation, robots.txt policy | `test_guard_and_logging.py` |
| 3 | `fetch.Fetcher`: timeouts, bounded retries, full-jitter backoff, Retry-After (seconds/date, capped), per-host spacing, bounded concurrency, failure classes, counters | `test_fetcher.py` |
| 4 | `sources.books_toscrape` adapter: pagination via `next`, product page parsing, announced total | `test_parsers.py` on saved live pages |
| 5 | `normalize` + `schemas.ProductRecord`: price/currency/availability/rating, strict validation, `RecordRejected` with raw payload | `test_normalize.py`, `test_parsers.py` |
| 6 | Schema + Alembic migration `0001` | tests run against the migration, not `create_all` |
| 7 | `pipeline.persist`: idempotent upsert, per-run snapshots, change detection, savepoint per record, batch rollback | `test_persist.py` |
| 8 | `pipeline.runner` + `EventLog`: orchestration, dedup (URL and UPC), status rules, exact metrics | `test_runner.py` (offline MiniSite) |
| 9 | CLI: `migrate`, `sources`, `run`, `runs`, `report`, `changes` | live runs |
| 10 | CI workflow (Postgres service, ruff, pytest+coverage) | config only; first run on GitHub when pushed |
| 11 | Live full crawl ×2 + change-detection demonstration | README "Verified results" |

## Milestone 2 — API, export, dashboard

- FastAPI (read-only first): `GET /runs`, `/runs/{id}`, `/runs/{id}/events`,
  `/products?source=&category=&q=`, `/products/{id}/history`, `/changes`.
- Export: streaming CSV and JSON Lines for products and changes.
- React + TypeScript + Vite + Tailwind + Lucide dashboard: run list with
  status, run detail (metrics from the API, never computed client-side from
  fake data), product table, price history chart, events/failures view, empty
  states for "no runs yet".
- Tests: API integration tests on the test DB; Vitest + Testing Library for
  components; Playwright browser smoke test of the dashboard.

## Milestone 3 — Background execution and scheduling

- Redis + RQ worker; `POST /runs` enqueues a run for an allowlisted source.
- One active run per source (DB advisory lock), cancellation flag.
- Schedules (cron-like, stored per source) executed by a small scheduler process.
- Docker Compose: db, redis, api, worker, web.

## Milestone 4 — JavaScript-rendered source

- Playwright adapter for `quotes.toscrape.com/js/` behind `CatalogAdapter`
  (renders, then hands HTML to the same parse → normalise → persist path).
- Same guard rules applied to Playwright requests via request interception.

## Milestone 5 — Monitoring depth

- Change alerts (thresholds per source/category), webhook/email delivery.
- Second static source to prove multi-source operation.
- Data-quality report per run (field completeness, distribution drift).

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Source markup changes | Parse errors are a distinct, counted failure class; run turns `partial`/`failed`; fixtures make the fix testable. |
| Source rate-limits us | Retry-After honoured and pushed back to the whole host; cap → fail loudly instead of hammering. |
| Silent data loss | Every rejection/failed write stored as an event with redacted context; completeness check against the source's own total. |
| Sandbox is static (no real price changes) | Change detection proven by tests and by a documented, reversible DB-edit demonstration. |
