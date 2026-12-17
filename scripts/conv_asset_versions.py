"""Record the content hash of every Conversations front-end file against the current ?v= cache-bust string.

Run after you bump ?v= (conv_i18n.js `rc.V`, the three page loaders, www/rate/index.html):
    python scripts/conv_asset_versions.py
tests/test_conv_asset_versions.py fails when a file changed but ?v= did not (a browser would keep the old copy).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "reckon_sales_agent"
MAP = ROOT / "tests" / "conv_asset_versions.json"
FILES = sorted([*(APP / "public" / "js" / "conv").glob("*.js"), APP / "public" / "css" / "conv.css", APP / "public" / "css" / "conv_pages.css",
                APP / "public" / "js" / "rsa_rate.js"])


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def current_version() -> str:
    text = (APP / "public" / "js" / "conv" / "conv_i18n.js").read_text(encoding="utf-8")
    return re.search(r'rc\.V = "\?v=([^"]+)"', text).group(1)


def snapshot() -> dict:
    return {"version": current_version(), "files": {p.relative_to(APP).as_posix(): digest(p) for p in FILES}}


if __name__ == "__main__":
    MAP.write_text(json.dumps(snapshot(), indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("recorded", current_version())
