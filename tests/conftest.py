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
