# CatalogPulse — Build Plan

Each milestone ends with: tests green offline, a live run (where a live source
is involved) with its real numbers recorded, and docs updated. Nothing is
committed, pushed or deployed without the owner's go-ahead.

## Milestone 1 — Static catalogue pipeline ✅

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

## Milestone 2 — API, exports, dashboard ✅

Delivered:
- FastAPI: overview, sources, start run (202/404/409), runs (paginated, status filter),
  run detail with live metrics, run events, products (search, filters, whitelisted sort,
  pagination), product detail with observation history, categories, changes, data quality,
  CSV/JSON exports. OpenAPI at `/docs`.
- Background runs in a thread of the API process, not Redis/RQ (one machine, small
  sources). One run per source via a PostgreSQL advisory lock shared with the CLI.
  Interrupted runs are marked `failed` on the next start. **The API must run as a single
  process.**
- React, TypeScript, Vite, Tailwind and Lucide dashboard with six sections: Overview, Data
  sources, Extraction runs, Product explorer, Price monitoring, Data quality. Loading,
  empty and error states on every screen.
- Tests: API integration tests on PostgreSQL, Vitest component tests, and a manual
  Playwright end-to-end check against a running stack.

## Milestone 3 — Durable background execution and scheduling ✗ (not built)

Not implemented: no separate worker, no queue, no schedules, no Compose stack for an
app plus a worker. Runs start from the dashboard or the CLI; an external scheduler (cron)
can call the CLI. If it is ever needed, a worker queue would replace the in-process
thread in `api/run_manager.py`. The advisory lock already prevents duplicate runs across
processes.

## Milestone 4 — JavaScript-rendered source ✅

Delivered as a separate Playwright connector (`catalogpulse quotes`) with JSON/CSV
output, not behind `CatalogAdapter`: quotes are not products, so they stay out of the
products schema.
- Sequential navigation with a page cap (default 10, max 100).
- Navigation and render timeouts, and bounded retries.
- robots.txt checked before the browser starts and for every page.
- Every browser request is routed through the host allowlist. Redirects are resolved hop
  by hop, and page navigations land on the final URL so relative links and record
  provenance are correct.
- Deterministic browser tests against local fixtures.

## Milestone 5 — Monitoring depth ✗ (not built)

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
