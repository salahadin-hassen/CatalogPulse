"""JSON and CSV output for quote extraction runs (no database involved)."""

import csv
import json
from pathlib import Path

from catalogpulse.browser.extractor import QuoteRunResult
from catalogpulse.csvsafe import safe_cell

CSV_COLUMNS = ["page_number", "position", "text", "author", "tags", "page_url", "extracted_at"]


def quote_rows(result: QuoteRunResult) -> list[dict]:
    return [
        {
            "page_number": q.page_number,
            "position": q.position,
            "text": q.text,
            "author": q.author,
            "tags": list(q.tags),
            "page_url": str(q.page_url),
            "extracted_at": q.extracted_at.isoformat(),
        }
        for q in result.quotes
    ]


def write_json(result: QuoteRunResult, path: Path) -> Path:
    payload = {
        "run": result.summary(),
        "errors": result.errors,
        "rejected": result.rejected,
        "blocked_requests": result.blocked_requests,
        "quotes": quote_rows(result),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_csv(result: QuoteRunResult, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        for row in quote_rows(result):
            row["tags"] = "|".join(row["tags"])
            writer.writerow([safe_cell(row[c]) for c in CSV_COLUMNS])
    return path
