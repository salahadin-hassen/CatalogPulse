import pytest

from catalogpulse import cli
from catalogpulse.config import get_settings
from tests.conftest import TEST_DB_URL
from tests.minisite import MiniSite, books
from tests.test_runner import run

pytestmark = pytest.mark.db


@pytest.fixture
def cli_env(factory, monkeypatch):
    monkeypatch.setenv("CATALOGPULSE_DATABASE_URL", TEST_DB_URL)
    get_settings.cache_clear()
    yield factory
    get_settings.cache_clear()


def test_empty_states_are_honest(cli_env, capsys):
    assert cli.main(["runs"]) == 0
    assert "no extraction runs recorded yet" in capsys.readouterr().out
    assert cli.main(["changes"]) == 0
    assert "no price or availability changes recorded" in capsys.readouterr().out
    assert cli.main(["report", "999"]) == 0
    assert "run 999 not found" in capsys.readouterr().out


def test_report_runs_and_changes_reflect_stored_runs(cli_env, capsys):
    site = MiniSite.catalogue([books(2)])
    run(cli_env, site)
    b = books(2)
    b[0].price = "£1.00"
    site.set_book(b[0])
    site.pages[f"https://books.toscrape.com/catalogue/{b[1].slug}/index.html"] = (500, "", {})
    r2 = run(cli_env, site)

    cli.main(["report", str(r2.id)])
    out = capsys.readouterr().out
    assert "status: PARTIAL" in out
    assert "price changes ........... 1" in out
    assert "requests failed ......... 1" in out
    assert "Issues: 1 request(s) failed" in out

    cli.main(["runs"])
    out = capsys.readouterr().out
    assert "#2" in out and "partial" in out and "#1" in out and "succeeded" in out

    cli.main(["changes", "--run", str(r2.id)])
    assert "price 11.50 -> 1.00 GBP" in capsys.readouterr().out


def test_sources_lists_allowlist(capsys):
    assert cli.main(["sources"]) == 0
    assert "books.toscrape.com" in capsys.readouterr().out
