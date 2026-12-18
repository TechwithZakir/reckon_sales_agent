#!/usr/bin/env python3
"""Summarise a gitleaks JSON report without ever printing the secret (CI job `history-secrets`).

Prints one line per finding (rule, file, line, short commit) and a GitHub error annotation for each, so a failure is
readable from the run page. Exit status 1 when there is any finding.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def summarise(findings: list[dict]) -> list[str]:
    lines = []
    for item in findings:
        where = f"{item.get('File', '?')}:{item.get('StartLine', '?')}"
        lines.append(f"{item.get('RuleID', '?')} at {where} in commit {str(item.get('Commit', ''))[:10]}")
    return lines


def main(argv: list[str]) -> int:
    path = Path(argv[1])
    findings = json.loads(path.read_text(encoding="utf-8")) if path.exists() and path.stat().st_size else []
    for line, item in zip(summarise(findings), findings):
        print(line)
        print(f"::error file={item.get('File', '')},line={item.get('StartLine', 1)}::gitleaks {line} (value hidden)")
    print(f"gitleaks: {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
