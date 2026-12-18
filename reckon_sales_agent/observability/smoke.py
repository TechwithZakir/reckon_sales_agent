"""Import every module of the app (CI and release smoke).

``bench --site <site> execute reckon_sales_agent.observability.smoke.import_all``

A syntax error, a missing dependency or a circular import in a module that no test happens to touch would otherwise
first show up when a customer hits it. This imports each module under the app package (not tests) and fails with the
full list, so one run shows every broken module.
"""
from __future__ import annotations

import importlib
import pkgutil

SKIP_PREFIXES = ("reckon_sales_agent.tests",)


def module_names(package_name: str = "reckon_sales_agent") -> list[str]:
    package = importlib.import_module(package_name)
    names = [package_name]
    for info in pkgutil.walk_packages(package.__path__, prefix=package_name + "."):
        if not info.name.startswith(SKIP_PREFIXES):
            names.append(info.name)
    return sorted(names)


def import_all(package_name: str = "reckon_sales_agent", importer=importlib.import_module) -> dict:
    """Import every module. Raises RuntimeError listing each failure; returns counts when all import."""
    failures = []
    names = module_names(package_name)
    for name in names:
        try:
            importer(name)
        except Exception as exc:  # noqa: BLE001 - report all of them, not just the first
            failures.append(f"{name}: {type(exc).__name__}: {str(exc)[:160]}")
    if failures:
        raise RuntimeError(f"{len(failures)} of {len(names)} modules failed to import:\n" + "\n".join(failures))
    print(f"imported {len(names)} modules")
    return {"modules": len(names), "failed": 0}


def count_undecryptable(rows, decrypt) -> dict:
    """Pure helper: try to decrypt each stored secret; return counts only, never a value or a name."""
    bad = 0
    for value in rows:
        try:
            decrypt(value)
        except Exception:  # noqa: BLE001 - any failure means the key does not fit
            bad += 1
    return {"checked": len(rows), "undecryptable": bad}


def auth_decrypt_report() -> dict:
    """Restore drill check: do the stored passwords and tokens still decrypt with this site's encryption key?

    ``bench --site <site> execute reckon_sales_agent.observability.smoke.auth_decrypt_report``
    Prints and returns counts only. Raises when any value cannot be read, so a drill without the source
    ``encryption_key`` fails loudly instead of passing quietly.
    """
    import frappe
    from frappe.utils.password import decrypt

    rows = [r[0] for r in frappe.db.sql("select `password` from `__Auth` where `encrypted` = 1")]
    report = count_undecryptable(rows, decrypt)
    print(f"stored secrets checked: {report['checked']}, could not be read: {report['undecryptable']}")
    if report["undecryptable"]:
        raise RuntimeError(f"{report['undecryptable']} stored secrets cannot be decrypted with this site's key")
    return report
