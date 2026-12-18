#!/usr/bin/env python3
"""List the licence of every direct dependency declared in pyproject.toml (CI job `dependencies`, also by hand).

Run it in an environment where the dependencies are installed. It prints a Markdown table and exits 1 when a direct
dependency has a copyleft licence (GPL, AGPL, LGPL, SSPL, EUPL, CPAL, OSL) that is not listed in
``.github/license-allowlist.json`` under ``exceptions``. The full gate over transitive packages is
``scripts/license_check.py``; this report names the direct ones so a reviewer sees what the app chose itself.
"""
from __future__ import annotations

import re
import sys
from importlib import metadata

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from declared_requirements import declared  # noqa: E402
from license_check import load_policy  # noqa: E402

COPYLEFT = re.compile(r"(?i)(?<![a-z])(a?gpl|lgpl|sspl|eupl|cpal|osl)(?:v?\d|(?![a-z]))|general public licen|server side public")


def package_name(requirement: str) -> str:
    return re.split(r"[<>=!~;\[ ]", requirement.strip(), maxsplit=1)[0]


def licence_of(meta) -> str:
    text = (meta.get("License-Expression") or meta.get("License") or "").strip()
    if not text or text.upper() == "UNKNOWN" or len(text) > 200:  # some packages paste the whole licence text here
        classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
        text = "; ".join(classifiers) or "unknown"
    return text


def is_copyleft(licence: str) -> bool:
    return bool(COPYLEFT.search(licence))


def report(requirements: list[str], exceptions: dict[str, str]) -> tuple[list[str], list[str]]:
    rows, bad = ["| Package | Version | Licence |", "| --- | --- | --- |"], []
    for requirement in requirements:
        name = package_name(requirement)
        try:
            meta = metadata.metadata(name)
            version = metadata.version(name)
        except metadata.PackageNotFoundError:
            rows.append(f"| {name} | not installed | unknown |")
            bad.append(f"{name}: not installed, licence cannot be checked")
            continue
        licence = licence_of(meta)
        rows.append(f"| {name} | {version} | {licence} |")
        if is_copyleft(licence) and name.lower() not in exceptions:
            bad.append(f"{name}: COPYLEFT licence ({licence}); not allowed in a proprietary SaaS without an owner decision")
    return rows, bad


def main() -> int:
    rows, bad = report(declared(), load_policy()["exceptions"])
    print("\n".join(rows))
    for line in bad:
        print(f"\nNOT ALLOWED: {line}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
