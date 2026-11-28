from decimal import Decimal

import pytest

from catalogpulse.normalize import (
    NormalizationError,
    absolute_url,
    clean_text,
    parse_availability,
    parse_price,
    parse_rating,
)


@pytest.mark.parametrize(
    ("raw", "amount", "currency"),
    [
        ("£51.77", "51.77", "GBP"),
        ("  £ 51.77 ", "51.77", "GBP"),
        ("Â£51.77", "51.77", "GBP"),  # UTF-8 read as latin-1
        ("£1,234.50", "1234.50", "GBP"),
        ("51.77 GBP", "51.77", "GBP"),
        ("$5", "5.00", "USD"),
        ("€0.99", "0.99", "EUR"),
        ("£0.00", "0.00", "GBP"),
    ],
)
def test_parse_price_valid(raw, amount, currency):
    assert parse_price(raw) == (Decimal(amount), currency)


@pytest.mark.parametrize(
    ("raw", "field"),
    [
        (None, "price"),
        ("", "price"),
        ("   ", "price"),
        ("51.77", "currency"),  # no currency at all: refuse to guess
        ("£-5.00", "price"),
        ("£abc", "price"),
        ("£5.999", "price"),
        ("12.00 XYZ", "currency"),
        ("$12.00 GBP", "currency"),  # conflicting
    ],
)
def test_parse_price_invalid(raw, field):
    with pytest.raises(NormalizationError) as exc:
        parse_price(raw)
    assert exc.value.field == field


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("In stock (22 available)", ("in_stock", 22)),
        ("\n   In stock\n  ", ("in_stock", None)),
        ("Out of stock", ("out_of_stock", 0)),
        ("In stock (0 available)", ("out_of_stock", 0)),
        ("Sold out", ("out_of_stock", 0)),
        ("", ("unknown", None)),
        (None, ("unknown", None)),
        ("Pre-order", ("unknown", None)),
    ],
)
def test_parse_availability(raw, expected):
    assert parse_availability(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("star-rating Three", 3),
        ("star-rating One", 1),
        ("star-rating Five", 5),
        (["star-rating", "Zero"], 0),
        ("star-rating 4", 4),
        (None, None),
        ("star-rating", None),
    ],
)
def test_parse_rating(raw, expected):
    assert parse_rating(raw) == expected


def test_parse_rating_unknown_word_is_an_error_not_a_guess():
    with pytest.raises(NormalizationError):
        parse_rating("star-rating Eleven")


def test_clean_text_collapses_whitespace_and_nbsp():
    assert clean_text("  A Light \n in   the Attic ") == "A Light in the Attic"
    assert clean_text("   ") is None
    assert clean_text(None) is None


def test_absolute_url():
    base = "https://books.toscrape.com/catalogue/page-2.html"
    assert absolute_url(base, "x_1/index.html") == "https://books.toscrape.com/catalogue/x_1/index.html"
    assert absolute_url(base, "../media/a.jpg") == "https://books.toscrape.com/media/a.jpg"
    assert absolute_url(base, None) is None
