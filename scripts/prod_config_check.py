#!/usr/bin/env python3
"""Fail when a site config carries a test-only (fake provider) flag. Stdlib only; read-only; prints key names, never values.

    python3 scripts/prod_config_check.py sites/common_site_config.json sites/erp.example.com/site_config.json
    python3 scripts/prod_config_check.py --sandbox <files>      # a sandbox may carry them: lists them, exits 0

Why: ``rsa_support_fake_llm`` makes the Support assistant answer from a fake model, ``rsa_fake_embeddings`` fakes search vectors,
``rsa_publish_allow_fake`` / ``rsa_content_allow_fake`` / ``rsa_media_allow_fake`` (and the ``rsa_video_fake_*`` switches) let
fake publishing, content, media and video providers run. On production any of them would show customers invented answers or
mark posts as published that never went out. A flag counts as set when its value is truthy (not false, 0, "", null).
Exit status 0 = clean (or sandbox mode), 1 = a fake flag is set, 2 = a config file could not be read.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

FAKE_FLAG = re.compile(r"fake", re.I)       # every shipped flag has "fake" in its name; a new one must keep to that (a test checks)
FALSE_WORDS = {"", "0", "false", "no", "off", "none", "null"}


def is_set(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() not in FALSE_WORDS
    return bool(value)


def fake_flags(conf: dict) -> list[str]:
    """Names (never values) of the test-only flags that are switched on in one config dict, sorted."""
    return sorted(str(k) for k, v in (conf or {}).items() if FAKE_FLAG.search(str(k)) and is_set(v))


def check_files(paths: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    """({file: flags set}, [files that could not be read]). A file that is missing counts as unreadable, not as clean."""
    found: dict[str, list[str]] = {}
    unreadable: list[str] = []
    for path in paths:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except (OSError, ValueError):
            unreadable.append(path)
            continue
        flags = fake_flags(data)
        if flags:
            found[path] = flags
    return found, unreadable


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", help="common_site_config.json and the site's site_config.json")
    parser.add_argument("--sandbox", action="store_true", help="a sandbox site may carry the flags: list them and pass")
    args = parser.parse_args(argv)
    found, unreadable = check_files(args.files)
    for path in unreadable:
        print(f"FAIL cannot read {path}")
    for path, flags in found.items():
        print(("NOTE " if args.sandbox else "FAIL ") + f"{path}: test-only flags set: {', '.join(flags)}")
    if unreadable:
        return 2
    if found and not args.sandbox:
        print("A production site must not carry fake provider flags. Remove them (bench --site <site> set-config <flag> 0).")
        return 1
    print("config check: " + ("sandbox, flags listed above" if found else "no fake provider flags set"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
