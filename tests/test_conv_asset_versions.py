"""B-19: a changed Conversations front-end file needs a new ?v= string, or browsers keep serving the old copy."""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import conv_asset_versions as cav  # noqa: E402

PAGES = cav.APP / "reckon_sales_agent" / "page"
LOADERS = [PAGES / n / f"{n}.js" for n in ("sales_inbox", "conversation_settings", "conversation_reports")]


class AssetVersions(unittest.TestCase):
    def test_every_loader_and_the_rating_page_use_the_current_version(self):
        v = cav.current_version()
        for p in LOADERS:
            self.assertIn(f'"?v={v}"', p.read_text(encoding="utf-8"), f"{p.name} still has an old ?v=")
        html = (cav.APP / "www" / "rate" / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r"rsa_rate\.js\?v=" + re.escape(v))

    def test_a_changed_file_comes_with_a_new_version(self):
        rec = json.loads(cav.MAP.read_text(encoding="utf-8"))
        now = cav.snapshot()
        changed = [f for f, h in now["files"].items() if rec["files"].get(f) != h]
        if not changed:
            return
        self.assertNotEqual(
            now["version"], rec["version"],
            f"changed since ?v={rec['version']}: {changed}. Bump ?v= (rc.V in conv_i18n.js, the three loaders, "
            "www/rate/index.html), then run `python scripts/conv_asset_versions.py`.")
        self.fail(f"?v= was bumped but the map is stale: run `python scripts/conv_asset_versions.py` ({changed})")


if __name__ == "__main__":
    unittest.main()
