"""Pure normalisation functions: raw extracted strings -> typed values.

Each raises NormalizationError with a precise reason instead of guessing, so a
malformed field rejects the record (and is logged) rather than storing bad data.
"""

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from urllib.parse import urljoin


class NormalizationError(ValueError):
    def __init__(self, field: str, reason: str, raw: object = None):
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason
        self.raw = raw


CURRENCY_SYMBOLS = {"£": "GBP", "$": "USD", "€": "EUR", "¥": "JPY", "₹": "INR"}
ISO_CODES = frozenset({"GBP", "USD", "EUR", "JPY", "INR", "CAD", "AUD", "CHF"})
# 'Â£' is the classic mojibake of '£' (UTF-8 bytes decoded as latin-1).
_MOJIBAKE = {"Â£": "£", "â‚¬": "€", "Â¥": "¥"}
RATING_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = unicodedata.normalize("NFKC", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value or None


def parse_price(raw: str | None) -> tuple[Decimal, str]:
    """'£51.77' -> (Decimal('51.77'), 'GBP'). Also accepts '51.77 GBP', 'Â£51.77'."""
    text = clean_text(raw)
    if not text:
        raise NormalizationError("price", "missing", raw)
    for bad, good in _MOJIBAKE.items():
        text = text.replace(bad, good)

    currency: str | None = None
    for symbol, code in CURRENCY_SYMBOLS.items():
        if symbol in text:
            currency = code
            text = text.replace(symbol, "")
            break
    code_match = re.search(r"\b([A-Z]{3})\b", text)
    if code_match:
        if code_match.group(1) not in ISO_CODES:
            raise NormalizationError("currency", f"unsupported code {code_match.group(1)!r}", raw)
        if currency and currency != code_match.group(1):
            raise NormalizationError("currency", "conflicting symbol and code", raw)
        currency = code_match.group(1)
        text = text.replace(currency, "")
    if currency is None:
        raise NormalizationError("currency", "no currency symbol or code", raw)

    number = text.replace(",", "").strip()
    if not re.fullmatch(r"\d+(\.\d{1,2})?", number):
        raise NormalizationError("price", f"not a plain non-negative amount: {number!r}", raw)
    try:
        amount = Decimal(number)
    except InvalidOperation as exc:  # pragma: no cover - regex guards this
        raise NormalizationError("price", "invalid decimal", raw) from exc
    return amount.quantize(Decimal("0.01")), currency


def parse_availability(raw: str | None) -> tuple[str, int | None]:
    """'In stock (22 available)' -> ('in_stock', 22); 'Out of stock' -> ('out_of_stock', 0)."""
    text = (clean_text(raw) or "").lower()
    if not text:
        return "unknown", None
    qty_match = re.search(r"(\d+)\s+available", text)
    qty = int(qty_match.group(1)) if qty_match else None
    if "out of stock" in text or "unavailable" in text or "sold out" in text:
        return "out_of_stock", 0
    if "in stock" in text or "available" in text:
        if qty == 0:
            return "out_of_stock", 0
        return "in_stock", qty
    return "unknown", qty


def parse_rating(raw: str | list[str] | None) -> int | None:
    """'star-rating Three' (or its class list) -> 3. Missing -> None. Unknown word -> error."""
    if raw is None:
        return None
    tokens = raw.split() if isinstance(raw, str) else list(raw)
    words = [t.lower() for t in tokens if t.lower() != "star-rating"]
    if not words:
        return None
    for word in words:
        if word in RATING_WORDS:
            return RATING_WORDS[word]
        if word.isdigit() and 0 <= int(word) <= 5:
            return int(word)
    raise NormalizationError("rating", f"unrecognised rating {tokens!r}", raw)


def absolute_url(base: str, href: str | None) -> str | None:
    href = clean_text(href)
    return urljoin(base, href) if href else None
