"""Command-line entry point (Milestone 1 interface; the API/worker come later).

    catalogpulse migrate                       # apply database migrations
    catalogpulse sources                       # list allowlisted sources
    catalogpulse run books_toscrape            # full extraction run
    catalogpulse run books_toscrape --max-pages 2
    catalogpulse runs                          # recent runs
    catalogpulse report <run_id>               # stored metrics for one run
    catalogpulse changes [--run <run_id>]      # price/availability changes
    catalogpulse quotes --max-pages 3          # JavaScript-rendered source via Playwright
"""

import argparse
import sys
from pathlib import Path

from sqlalchemy import func, select

from catalogpulse.config import get_settings
from catalogpulse.db import make_engine, make_session_factory
from catalogpulse.logging import configure_logging
from catalogpulse.models import ExtractionEvent, ExtractionRun, Product, ProductSnapshot, Source
from catalogpulse.sources import REGISTRY, get_adapter

ROOT = Path(__file__).resolve().parents[2]


def _pct(num: int, den: int) -> str:
    return f"{100 * num / den:.1f}%" if den else "n/a"


def render_report(session, run_id: int) -> str:
    run = session.get(ExtractionRun, run_id)
    if run is None:
        return f"run {run_id} not found"
    source = session.get(Source, run.source_id)
    products_total = session.scalar(
        select(func.count()).select_from(Product).where(Product.source_id == run.source_id))
    events = session.execute(
        select(ExtractionEvent.event_type, func.count())
        .where(ExtractionEvent.run_id == run_id, ExtractionEvent.level != "info")
        .group_by(ExtractionEvent.event_type)).all()
    persisted = run.records_inserted + run.records_updated + run.records_unchanged
    lines = [
        f"Run #{run.id} · {source.name} · status: {run.status.upper()}",
        f"  started {run.started_at:%Y-%m-%d %H:%M:%S %Z}, duration "
        + (f"{run.duration_ms / 1000:.1f}s" if run.duration_ms is not None else "n/a"),
        "",
        "  Crawl",
        f"    pages discovered ........ {run.pages_discovered}",
        f"    pages fetched ........... {run.pages_fetched}  "
        f"(extraction success {_pct(run.pages_fetched, run.pages_discovered)})",
        f"    HTTP requests sent ...... {run.requests_made}  (avg {run.avg_request_ms} ms)",
        f"    requests failed ......... {run.requests_failed}",
        f"    retries ................. {run.retries}",
        "",
        "  Records",
        f"    announced by source ..... {run.expected_records if run.expected_records is not None else 'n/a'}",
        f"    extracted ............... {run.records_extracted}",
        f"    parse failures .......... {run.parse_failures}",
        f"    valid ................... {run.records_valid}  "
        f"(validation success {_pct(run.records_valid, run.records_extracted)})",
        f"    invalid (rejected) ...... {run.records_invalid}",
        f"    duplicates skipped ...... {run.records_duplicate}",
        f"    inserted ................ {run.records_inserted}",
        f"    updated ................. {run.records_updated}",
        f"    unchanged ............... {run.records_unchanged}",
        f"    failed to persist ....... {run.records_failed_persist}",
        f"    persisted total ......... {persisted}",
        "",
        "  Monitoring",
        f"    snapshots created ....... {run.snapshots_created}",
        f"    price changes ........... {run.price_changes}",
        f"    availability changes .... {run.availability_changes}",
        f"    products in catalogue ... {products_total}",
    ]
    if run.error_summary:
        lines += ["", f"  Issues: {run.error_summary}"]
    if events:
        lines += ["  Warning/error events: " + ", ".join(f"{t}={n}" for t, n in events)]
    return "\n".join(lines)


def cmd_migrate(_args) -> int:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    print("database is at the latest migration")
    return 0


def cmd_sources(_args) -> int:
    for slug, cls in sorted(REGISTRY.items()):
        d = cls.definition
        print(f"{slug:<18} {d.name:<20} {d.start_url}  hosts={','.join(d.allowed_hosts)}")
    return 0


def cmd_run(args) -> int:
    from catalogpulse.pipeline.runner import ExtractionRunner

    settings = get_settings()
    factory = make_session_factory(make_engine(settings.database_url))
    adapter = get_adapter(args.source)
    from catalogpulse.pipeline.locks import SourceBusy, SourceRunLock
    from catalogpulse.pipeline.runner import ensure_source

    engine = factory.kw["bind"]
    runner = ExtractionRunner(adapter, factory, settings, max_listing_pages=args.max_pages)
    try:
        with SourceRunLock(engine, ensure_source(factory, adapter)):
            run_id = runner.run()
    except SourceBusy as exc:
        print(f"refusing to start: {exc}", file=sys.stderr)
        return 4
    with factory() as s:
        print(render_report(s, run_id))
        status = s.get(ExtractionRun, run_id).status
    return {"succeeded": 0, "partial": 3}.get(status, 1)


def cmd_runs(args) -> int:
    factory = make_session_factory(make_engine(get_settings().database_url))
    with factory() as s:
        runs = s.scalars(select(ExtractionRun).order_by(ExtractionRun.id.desc()).limit(args.limit)).all()
        if not runs:
            print("no extraction runs recorded yet")
        for r in runs:
            dur = f"{r.duration_ms / 1000:.1f}s" if r.duration_ms is not None else "-"
            print(f"#{r.id:<4} {r.status:<10} {r.started_at:%Y-%m-%d %H:%M} {dur:>8}  "
                  f"valid={r.records_valid} ins={r.records_inserted} upd={r.records_updated} "
                  f"same={r.records_unchanged} invalid={r.records_invalid} "
                  f"failed_req={r.requests_failed} price_chg={r.price_changes}")
    return 0


def cmd_report(args) -> int:
    factory = make_session_factory(make_engine(get_settings().database_url))
    with factory() as s:
        print(render_report(s, args.run_id))
    return 0


def cmd_changes(args) -> int:
    factory = make_session_factory(make_engine(get_settings().database_url))
    with factory() as s:
        q = (select(ProductSnapshot, Product.title)
             .join(Product, Product.id == ProductSnapshot.product_id)
             .where(ProductSnapshot.changed_fields.overlap(["price", "availability"]))
             .order_by(ProductSnapshot.observed_at.desc()).limit(args.limit))
        if args.run:
            q = q.where(ProductSnapshot.run_id == args.run)
        rows = s.execute(q).all()
        if not rows:
            print("no price or availability changes recorded")
        for snap, title in rows:
            parts = []
            if "price" in snap.changed_fields:
                parts.append(f"price {snap.previous_price} -> {snap.price} {snap.currency}")
            if "availability" in snap.changed_fields:
                parts.append(f"availability {snap.previous_availability} -> {snap.availability}")
            print(f"run #{snap.run_id} {snap.observed_at:%Y-%m-%d %H:%M}  {title[:50]:<50}  "
                  + "; ".join(parts))
    return 0


def build_quote_extractor(settings):
    """Factory (patched in tests to serve local fixtures through the browser)."""
    from catalogpulse.browser.extractor import QuoteExtractor

    return QuoteExtractor(settings)


def cmd_quotes(args) -> int:
    from datetime import UTC, datetime

    from catalogpulse.browser.output import write_csv, write_json

    settings = get_settings()
    extractor = build_quote_extractor(settings)
    try:
        result = extractor.run(args.max_pages)
    except ValueError as exc:
        print(f"refusing to start: {exc}", file=sys.stderr)
        return 2
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out_dir)
    written = []
    if args.format in ("json", "both"):
        written.append(write_json(result, out / f"quotes-{stamp}.json"))
    if args.format in ("csv", "both"):
        written.append(write_csv(result, out / f"quotes-{stamp}.csv"))
    s = result.summary()
    print(f"Quotes · {extractor.definition.name} · status: {s['status'].upper()}")
    print(f"  pages visited {s['pages_visited']} of max {s['max_pages']} "
          f"(stopped: {s['stop_reason']}), duration {s['duration_ms'] / 1000:.1f}s")
    print(f"  quotes {s['quotes']}, rejected {s['rejected']}, duplicates {s['duplicates']}, "
          f"errors {s['errors']}, blocked off-domain requests {s['blocked_requests']}, "
          f"navigation retries {s['navigation_retries']}, robots.txt {s['robots']}")
    for e in result.errors:
        print(f"  error [{e['kind']}] {e['message']} ({e['url']})")
    for path in written:
        print(f"  wrote {path}")
    return {"succeeded": 0, "partial": 3}.get(result.status, 1)


def cmd_serve(args) -> int:
    import uvicorn

    uvicorn.run("catalogpulse.api.app:app", host=args.host, port=args.port, log_level="info")
    return 0


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    parser = argparse.ArgumentParser(prog="catalogpulse")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate").set_defaults(fn=cmd_migrate)
    sub.add_parser("sources").set_defaults(fn=cmd_sources)
    p = sub.add_parser("run")
    p.add_argument("source", choices=sorted(REGISTRY))
    p.add_argument("--max-pages", type=int, default=None,
                   help="stop after N listing pages (sample run; skips completeness check)")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("runs")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(fn=cmd_runs)
    p = sub.add_parser("report")
    p.add_argument("run_id", type=int)
    p.set_defaults(fn=cmd_report)
    p = sub.add_parser("changes")
    p.add_argument("--run", type=int, default=None)
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(fn=cmd_changes)
    p = sub.add_parser("quotes", help="extract quotes.toscrape.com/js/ with a headless browser")
    p.add_argument("--max-pages", type=int, default=None,
                   help="page limit (default 10, max 100); the site has 10 pages")
    p.add_argument("--out-dir", default="exports/quotes")
    p.add_argument("--format", choices=["json", "csv", "both"], default="both")
    p.set_defaults(fn=cmd_quotes)
    p = sub.add_parser("serve", help="run the API (and the built dashboard, if present)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8100)
    p.set_defaults(fn=cmd_serve)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
