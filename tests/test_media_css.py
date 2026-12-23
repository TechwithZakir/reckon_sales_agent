import unittest
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "reckon_sales_agent" / "public" / "css" / "rsa_media.css"


class SectionLabelTests(unittest.TestCase):
    def test_a_label_straight_in_a_section_is_not_stretched_to_200px(self):
        self.assertIn(".rsa-media-sec > label { flex: 0 0 auto; }", CSS.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
