"""The one column mapper for every import: reading a table, guessing which column is what, validating the choice (pure).

CSV text and Google Sheet text are both CSV, so one parser serves both. Delimiter (comma, semicolon, tab) is detected and a
leading byte-order mark is ignored. The column guesses extend the People import's list so both screens agree.
"""

from __future__ import annotations

import csv
import io

from reckon_sales_agent.campaigns import importer

MAX_ROWS = importer.MAX_ROWS
MAX_CHARS = importer.MAX_CHARS

# Lead fields in the order the mapper offers them. The first nine are the People import's own fields.
FIELDS = ("business_name", "contact_name", "first_name", "last_name", "email", "phone", "website", "address", "city",
          "country", "industry", "tags")

_EXTRA_SYNONYMS = {
    "website": ("website", "web", "url", "site", "web site", "web address", "homepage", "domain", "company website"),
    "address": ("address", "street", "street address", "full address", "location address"),
    "country": ("country", "nation", "country name"),
}


def _synonyms() -> dict[str, tuple[str, ...]]:
    merged = {field: tuple(names) for field, names in importer._SYNONYMS.items()}
    for field, names in _EXTRA_SYNONYMS.items():
        merged[field] = merged.get(field, ()) + names
    return merged


def parse_table(text: str) -> tuple[list[str], list[list[str]]]:
    """(headers, rows) of CSV text. Raises ValueError with a plain-language reason."""
    return importer.parse_csv(text)


def read_rows(text: str) -> list[list[str]]:
    """Every non-empty row including the header, for the error file."""
    headers, rows = parse_table(text)
    return [headers, *rows]


def suggest_mapping(headers: list[str]) -> list[str]:
    """For each header, the field it most likely holds ('' = leave it out). A field is suggested for one column only."""
    synonyms = _synonyms()
    taken: set[str] = set()
    out = []
    for header in headers:
        key = " ".join(str(header).lower().replace("_", " ").split())
        found = next((field for field in FIELDS if key in synonyms.get(field, ()) and field not in taken), "")
        if found:
            taken.add(found)
        out.append(found)
    return out


def clean_mapping(mapping, width: int) -> list[str]:
    """The mapping cut or padded to ``width`` columns, with anything that is not a lead field turned into ''."""
    mapping = [m if m in FIELDS else "" for m in (mapping or [])][:width]
    return mapping + [""] * (width - len(mapping))


def validate_mapping(mapping: list[str]) -> str:
    """'' when usable, else what to fix. Needs a name column and a way to reach or find the business; no field twice."""
    chosen = [m for m in mapping if m]
    if not any(m in ("business_name", "contact_name", "first_name", "last_name") for m in chosen):
        return "Choose which column holds the company or the person's name."
    if not any(m in ("email", "phone", "website") for m in chosen):
        return "Choose which column holds the email, the phone number or the website."
    dupes = {m for m in chosen if chosen.count(m) > 1}
    return f"{', '.join(sorted(dupes))}: choose one column for each field." if dupes else ""


def values(row: list[str], mapping: list[str]) -> dict[str, str]:
    """Mapped cells of one row by field (first column wins when a field is repeated)."""
    out: dict[str, str] = {}
    for index, field in enumerate(mapping):
        if field and index < len(row):
            out.setdefault(field, row[index])
    return out


def to_csv(rows: list[list[str]]) -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\r\n").writerows(rows)
    return buffer.getvalue()
