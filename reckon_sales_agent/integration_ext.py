"""Server data contributed by other apps to the Integrations page (pure: no frappe import, testable without a bench).

An extension app lists dotted paths in the hook ``sales_agent_integration_data``. Each path is a function
``fn(company) -> dict``; the dicts are merged by top-level key into ``overview()["ext"]``. A function that fails or
returns something other than a dict is skipped, so a bad extension never breaks the page.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any


def merge_extension_data(paths: Iterable[str] | str | None, company: str,
                         resolve: Callable[[str], Callable[[str], Any]],
                         on_error: Callable[[str, Exception], None] | None = None) -> dict:
    """Call every hooked function with the server-resolved ``company`` and merge the dicts they return."""
    if not paths:
        return {}
    if isinstance(paths, str):
        paths = [paths]
    merged: dict = {}
    for path in paths:
        try:
            result = resolve(path)(company)
            if not isinstance(result, dict):
                raise TypeError(f"{path} returned {type(result).__name__}, expected dict")
            merged.update(result)
        except Exception as exc:  # noqa: BLE001 - an extension must never break the page
            if on_error:
                try:
                    on_error(path, exc)
                except Exception:  # noqa: BLE001
                    pass
    return merged
