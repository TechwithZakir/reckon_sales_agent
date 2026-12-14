"""The per-row error file: every row that was left out, with the original cells and why (pure)."""

from __future__ import annotations

from reckon_sales_agent.leadimport import mapper

REASON_HEADER = "Why it was left out"
ROW_HEADER = "Row in your file"
# A spreadsheet that opens a cell starting with one of these may run it as a formula.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value) -> str:
    text = str(value if value is not None else "")
    return "'" + text if text.startswith(_FORMULA_START) else text


def problem(row: int, reason: str, cells: list[str]) -> dict:
    return {"row": row, "reason": reason, "cells": [str(c)[:300] for c in cells]}


def error_csv(headers: list[str], problems: list[dict]) -> str:
    rows = [[ROW_HEADER, REASON_HEADER, *headers]]
    for item in sorted(problems, key=lambda p: p.get("row", 0)):
        rows.append([item.get("row", ""), item.get("reason", ""), *[safe_cell(c) for c in item.get("cells", [])]])
    return mapper.to_csv(rows)
