import os
from pathlib import Path

import pytest
from sqlalchemy import text

from catalogpulse.db import make_engine, make_session_factory

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "books_toscrape"
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://catalogpulse@127.0.0.1:5434/catalogpulse_test"
)


def fixture_html(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def engine():
    from alembic import command
    from alembic.config import Config

    eng = make_engine(TEST_DB_URL)
    try:
        with eng.connect() as conn:
            conn.execute(text("select 1"))
    except Exception as exc:  # pragma: no cover - environment guard
        pytest.skip(f"test database unavailable at {TEST_DB_URL}: {type(exc).__name__}")
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = TEST_DB_URL
    cfg.attributes["skip_logging"] = True
    command.upgrade(cfg, "head")  # the tests exercise the real migration, not create_all()
    yield eng
    eng.dispose()


@pytest.fixture
def factory(engine):
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE extraction_events, product_snapshots, products, extraction_runs, sources "
            "RESTART IDENTITY CASCADE"))
    return make_session_factory(engine)


def _browser_available() -> str | None:
    """Return a reason the browser can't run, or None if it can."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "playwright not installed (pip install -e '.[browser]')"
    channel = os.environ.get("CATALOGPULSE_BROWSER_CHANNEL") or None
    try:
        with sync_playwright() as p:
            p.chromium.launch(headless=True, channel=channel).close()
    except Exception as exc:  # missing browser binary etc.
        return f"no launchable browser (channel={channel}): {str(exc).splitlines()[0]}"
    return None


def pytest_collection_modifyitems(config, items):
    browser_items = [i for i in items if i.get_closest_marker("browser")]
    if not browser_items:
        return
    reason = _browser_available()
    if reason is None:
        return
    if os.environ.get("CATALOGPULSE_REQUIRE_BROWSER") == "1":  # CI: never skip silently
        raise pytest.UsageError(f"browser tests required but cannot run: {reason}")
    for item in browser_items:
        item.add_marker(pytest.mark.skip(reason=reason))
