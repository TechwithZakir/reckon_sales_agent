"""Shared helpers for the Phase 6 QA/security tests: repo inventories derived from the code, never hand-listed.

Everything here is static (JSON, AST, text) or pure Python, so it runs without a bench. New DocTypes, whitelisted
functions and outbound HTTP calls added by other sessions are covered automatically.
"""
from __future__ import annotations

import ast
import json
import sys
from functools import cache, lru_cache
from pathlib import Path

REPO = Path(__file__).parents[1]
APP = REPO / "reckon_sales_agent"
DOCTYPES = APP / "reckon_sales_agent" / "doctype"
sys.path.insert(0, str(REPO))


def python_files(skip_tests: bool = True):
    for path in sorted(APP.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        yield path


def rel(path: Path) -> str:
    return path.relative_to(APP).as_posix()


@cache
def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


@lru_cache(maxsize=1)
def doctype_inventory() -> dict[str, dict]:
    """{DocType name: definition} for every DocType JSON in the app."""
    out = {}
    for path in sorted(DOCTYPES.glob("*/*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("doctype") == "DocType":
            out[data["name"]] = data
    return out


def company_doctypes() -> dict[str, dict]:
    """Non-child, non-single DocTypes that carry a ``company`` field."""
    return {name: d for name, d in doctype_inventory().items()
            if not d.get("istable") and not d.get("issingle")
            and any(f["fieldname"] == "company" for f in d.get("fields", []))}


def whitelisted_functions():
    """(path, FunctionDef, decorator source) for every ``@frappe.whitelist`` function in the app."""
    for path in python_files():
        for node in ast.walk(parse(path)):
            if isinstance(node, ast.FunctionDef):
                for deco in node.decorator_list:
                    text = ast.unparse(deco)
                    if "whitelist" in text:
                        yield path, node, text


def call_names(node: ast.AST) -> set[str]:
    return {ast.unparse(c.func) for c in ast.walk(node) if isinstance(c, ast.Call)}


def code_lines(path: Path):
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.lstrip().startswith("#"):
            yield number, line
