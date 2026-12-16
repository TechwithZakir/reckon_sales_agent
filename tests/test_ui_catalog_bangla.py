"""Find customers: the source catalogue text comes from the server, so the page must translate it and bn files must cover it."""
import csv
import pathlib
import re
import unittest

APP = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"


class CatalogBanglaTests(unittest.TestCase):
    def test_page_translates_catalogue_text(self):
        js = (APP / "reckon_sales_agent/page/lead_finder/lead_finder.js").read_text("utf-8")
        for needle in ("__(group)", "__(c.title)", "__(c.subtitle)", "__(s.title)", "__(s.subtitle)"):
            self.assertIn(needle, js)

    def test_every_catalogue_group_title_and_subtitle_has_bangla(self):
        src = (APP / "api_studio.py").read_text("utf-8")
        block = src[src.index("CATALOG = ("):]
        block = block[:block.index("\n)\n")]
        have = {}
        for path in (APP / "translations").glob("*bn.csv"):
            with open(path, encoding="utf-8", newline="") as f:
                for row in csv.reader(f):
                    if len(row) >= 2 and row[1].strip():
                        have[row[0]] = row[1]
        wanted = {m for key in ("group", "title", "subtitle") for m in re.findall(rf'"{key}": "((?:[^"\\]|\\.)*)"', block)}
        self.assertGreater(len(wanted), 25)
        self.assertEqual(sorted(w for w in wanted if w not in have), [])


if __name__ == "__main__":
    unittest.main()
