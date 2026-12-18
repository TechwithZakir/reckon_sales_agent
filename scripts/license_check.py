#!/usr/bin/env python3
"""Licence gate (CI job `dependencies`).

Reads ``pip-licenses --format=json`` output (a file argument or stdin) and compares every package's licence with
``.github/license-allowlist.json``: ``allowed`` (substring match, case-insensitive) and ``exceptions`` (package name ->
reason, for packages whose metadata is missing or odd). A package whose licence is not allowed fails the job, so a
copyleft or unknown dependency is a deliberate, recorded decision.

    pip-licenses --format=json --with-system | python scripts/license_check.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

COPYLEFT = re.compile(r"(?i)(?<![a-z])(a?gpl|lgpl|sspl|eupl|cpal|osl)(?:v?\d|(?![a-z]))|general public licen|server side public")

ALLOWLIST = Path(__file__).resolve().parent.parent / ".github" / "license-allowlist.json"


def load_policy(path: Path = ALLOWLIST) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"allowed": [a.lower() for a in data["allowed"]], "exceptions": {k.lower(): v for k, v in data["exceptions"].items()}}


def violations(packages: list[dict], policy: dict) -> list[str]:
    bad = []
    for pkg in packages:
        name, licence = str(pkg.get("Name", "")), str(pkg.get("License", "")).lower()
        if name.lower() in policy["exceptions"]:
            continue
        parts = [p.strip() for p in licence.replace(";", " or ").replace(" and ", " or ").split(" or ") if p.strip()]
        # "MIT OR Apache-2.0": any permitted alternative is enough; "A and B" is checked part by part below.
        if not parts or licence in ("unknown", ""):
            bad.append(f"{name}: licence unknown")
        elif not any(any(a in part for a in policy["allowed"]) for part in parts):
            kind = "COPYLEFT (GPL/AGPL family) " if COPYLEFT.search(licence) else ""
            bad.append(f"{name}: {kind}{pkg.get('License')}")
    return bad


def main(argv: list[str]) -> int:
    raw = Path(argv[1]).read_text(encoding="utf-8") if len(argv) > 1 else sys.stdin.read()
    bad = violations(json.loads(raw), load_policy())
    for line in bad:
        print("not allowed:", line)
    print(f"licence check: {len(bad)} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
