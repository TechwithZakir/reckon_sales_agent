import unittest

from reckon_sales_agent.media.svg_safety import SvgRejected, has_bangla, sanitize_svg

GOOD = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50" width="5" height="5"><defs><linearGradient id="g">'
        '<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#0b78ab"/></linearGradient></defs>'
        '<rect width="100" height="50" fill="url(#g)"/><text x="5" y="20" font-size="9">Hello &amp; welcome</text></svg>')


def wrap(inner: str, attrs: str = "") -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50" {attrs}>{inner}</svg>'


class SvgSafetyTests(unittest.TestCase):
    def test_a_plain_graphic_passes_and_is_sized(self):
        out = sanitize_svg("Here you go:\n" + GOOD + "\nbye", 1200, 628)
        self.assertIn('width="1200"', out)
        self.assertIn('height="628"', out)
        self.assertIn("url(#g)", out)
        self.assertIn("Hello &amp; welcome", out)

    def test_missing_viewbox_is_filled_in(self):
        out = sanitize_svg('<svg xmlns="http://www.w3.org/2000/svg"><rect width="4" height="4"/></svg>', 640, 360)
        self.assertIn('viewBox="0 0 640 360"', out)

    def test_things_that_load_or_run_are_refused(self):
        bad = {
            "image": wrap('<image href="https://evil.example/x.png"/>'),
            "script": wrap("<script>alert(1)</script>"),
            "foreignObject": wrap("<foreignObject><div>hi</div></foreignObject>"),
            "event handler": wrap('<rect onload="x()" width="1" height="1"/>'),
            "external link": wrap('<use href="https://evil.example/a.svg#x"/>'),
            "style tag": wrap("<style>@import url(https://evil.example/a.css);</style>"),
            "style url": wrap('<rect width="1" height="1" style="fill:url(https://evil.example/p.png)"/>'),
            "fill url": wrap('<rect width="1" height="1" fill="url(http://evil.example/p)"/>'),
            "data uri": wrap('<rect width="1" height="1" fill="data:image/png;base64,AAAA"/>'),
            "javascript": wrap('<text x="1" y="1" fill="javascript:alert(1)">x</text>'),
            "entity": '<!DOCTYPE svg [<!ENTITY a "boom">]>' + wrap("<text>&a;</text>"),
            "not svg": "<html><body>no</body></html>",
            "empty": "   ",
            "broken": "<svg><rect></svg>",
        }
        for name, text in bad.items():
            with self.subTest(name), self.assertRaises(SvgRejected):
                sanitize_svg(text, 100, 50)

    def test_too_big_or_too_many_parts_is_refused(self):
        with self.assertRaises(SvgRejected):
            sanitize_svg(wrap("<rect width='1' height='1'/>" * 3500), 100, 50)
        with self.assertRaises(SvgRejected):
            sanitize_svg(wrap("<text>" + "x" * 500_000 + "</text>"), 100, 50)

    def test_local_references_stay_allowed_and_bangla_is_detected(self):
        out = sanitize_svg(wrap('<defs><clipPath id="c"><rect width="9" height="9"/></clipPath></defs>'
                                '<g clip-path="url(#c)"><text x="1" y="9">বাংলা</text></g>'), 100, 50)
        self.assertIn("clip-path", out)
        self.assertTrue(has_bangla(out))
        self.assertFalse(has_bangla("English only"))


if __name__ == "__main__":
    unittest.main()
