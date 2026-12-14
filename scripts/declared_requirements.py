#!/usr/bin/env python3
"""Print the dependencies declared in pyproject.toml, one per line (input for pip install -r and the audits)."""
from __future__ import annotations

import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:          # Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]


def declared(path: Path | None = None) -> list[str]:
    path = path or Path(__file__).resolve().parent.parent / "pyproject.toml"
    return list(tomllib.loads(path.read_text(encoding="utf-8"))["project"]["dependencies"])


if __name__ == "__main__":
    print("\n".join(declared()))
    sys.exit(0)
