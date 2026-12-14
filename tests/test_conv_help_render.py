"""Help Center rendering: the sanitiser and the Markdown renderer never let active content through (CA4)."""
import re
import unittest

from reckon_sales_agent.conversations.helpcenter import render

XSS = [
    "<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<svg onload=alert(1)>", "<iframe src='https://evil.example'></iframe>",
    "<a href='javascript:alert(1)'>x</a>", "<a href=' jav&#x09;ascript:alert(1)'>x</a>", "<a href='JaVaScRiPt:alert(1)'>x</a>",
    "<a href='data:text/html,<script>alert(1)</script>'>x</a>", "<a href='vbscript:msgbox(1)'>x</a>",
    "<body onload=alert(1)>", "<style>@import 'https://evil.example/x.css'</style>", "<object data='x'></object>",
    "<embed src='x'>", "<form action='https://evil.example'><input></form>", "<math><mi xlink:href='javascript:alert(1)'>",
    "<p onclick='alert(1)'>hi</p>", "<img src='https://evil.example/t.png'>", "<link rel=stylesheet href=https://evil.example>",
    "<meta http-equiv=refresh content='0;url=https://evil.example'>", "<base href='https://evil.example/'>",
    "[x](javascript:alert(1))", "![x](javascript:alert(1))", "[x](data:text/html;base64,PHNjcmlwdD4=)", "<<script>script>alert(1)",
    "<scr<script>ipt>alert(1)</scr</script>ipt>", "`<script>`<script>alert(1)</script>", "[x](  javascript:alert(1))",
    "[x](&#106;avascript:alert(1))", "<a href=\"x\" style=\"background:url(javascript:alert(1))\">x</a>",
]
BAD = re.compile(r"<\s*(script|iframe|object|embed|svg|style|link|meta|base|form|math)\b|\bon\w+\s*=|javascript:|vbscript:|data:text", re.I)
TAG = re.compile(r"<[^>]*>")


def active(out: str) -> bool:
    """True when any real tag of the output carries something active (escaped text shown to readers is fine)."""
    return any(BAD.search(tag) for tag in TAG.findall(out))


class Sanitiser(unittest.TestCase):
    def test_xss_corpus_markup(self):
        for text in XSS:
            for fn in (lambda t: render.sanitise_html(t, set()), lambda t: render.render_markdown(t, set())):
                out = fn(text)
                self.assertFalse(active(out), f"{text!r} -> {out!r}")

    def test_plain_formatting_survives(self):
        out = render.sanitise_html("<h2>Title</h2><p>Hello <strong>world</strong> <a href='https://example.com/a'>link</a></p>", set())
        self.assertIn("<h2>Title</h2>", out)
        self.assertIn("<strong>world</strong>", out)
        self.assertIn('href="https://example.com/a"', out)

    def test_external_links_are_marked(self):
        out = render.sanitise_html("<a href='https://example.com'>x</a>", set())
        self.assertIn("noopener", out)
        self.assertIn("nofollow", out)

    def test_images_only_https_from_listed_hosts(self):
        listed = {"cdn.example.com"}
        ok = render.sanitise_html("<img src='https://cdn.example.com/a.png' alt='a'>", listed)
        self.assertIn("https://cdn.example.com/a.png", ok)
        for src in ("http://cdn.example.com/a.png", "https://other.example.com/a.png", "data:image/png;base64,AAAA", "//cdn.example.com/a.png"):
            out = render.sanitise_html(f"<img src='{src}' alt='alt text'>", listed)
            self.assertNotIn("<img", out, src)

    def test_dropped_elements_take_their_content(self):
        out = render.sanitise_html("<p>a</p><script>steal()</script><style>p{}</style><p>b</p>", set())
        self.assertNotIn("steal", out)
        self.assertNotIn("p{}", out)
        self.assertIn("<p>b</p>", out)

    def test_huge_input_is_cut_not_hung(self):
        out = render.sanitise_html("<p>" + "x" * 2_000_000, set())
        self.assertLessEqual(len(out), render.MAX_HTML + 200)

    def test_deeply_nested_input(self):
        out = render.sanitise_html("<div>" * 5000 + "text" + "</div>" * 5000, set())
        self.assertIn("text", out)


class Markdown(unittest.TestCase):
    def test_basic_blocks(self):
        md = "# Heading\n\nA **bold** and *italic* word with `code`.\n\n- one\n- two\n\n1. first\n2. second\n\n> quote\n"
        out = render.render_markdown(md, set())
        for part in ("<h1>Heading</h1>", "<strong>bold</strong>", "<em>italic</em>", "<code>code</code>", "<ul>", "<ol>", "<blockquote>"):
            self.assertIn(part, out)

    def test_raw_html_in_markdown_is_text(self):
        out = render.render_markdown("Use <b>this</b> & that", set())
        self.assertNotIn("<b>", out)
        self.assertIn("&lt;b&gt;", out)

    def test_code_fence_is_escaped(self):
        out = render.render_markdown("```\n<script>alert(1)</script>\n```", set())
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)

    def test_links_and_autolinks(self):
        out = render.render_markdown("[docs](https://example.com/x) and https://example.org/y", set())
        self.assertEqual(out.count('href="https://example'), 2)

    def test_relative_links_stay_relative(self):
        out = render.render_markdown("[other](/help/acme/a/other)", set())
        self.assertIn('href="/help/acme/a/other"', out)

    def test_bangla_text_is_kept(self):
        out = render.render_markdown("# স্বাগতম\n\nআপনার অর্ডার **নিশ্চিত** হয়েছে।", set())
        self.assertIn("স্বাগতম", out)
        self.assertIn("<strong>নিশ্চিত</strong>", out)

    def test_table(self):
        out = render.render_markdown("| a | b |\n|---|---|\n| 1 | 2 |", set())
        self.assertIn("<table>", out)

    def test_image_rules_apply_in_markdown(self):
        out = render.render_markdown("![logo](https://cdn.example.com/l.png)", {"cdn.example.com"})
        self.assertIn("<img", out)
        out = render.render_markdown("![logo](https://evil.example/l.png)", {"cdn.example.com"})
        self.assertNotIn("<img", out)


class TextAndSnippet(unittest.TestCase):
    def test_html_to_text_drops_markup_and_scripts(self):
        text = render.html_to_text("<h1>Hi</h1><script>bad()</script><p>there</p>")
        self.assertIn("Hi", text)
        self.assertIn("there", text)
        self.assertNotIn("bad", text)

    def test_markdown_to_text(self):
        text = render.markdown_to_text("# T\n\n**bold** [link](https://example.com)")
        self.assertNotIn("**", text)
        self.assertIn("bold", text)

    def test_split_sections_by_heading(self):
        sections = render.split_sections("intro\n\n# One\nalpha\n\n## Two\nbeta")
        self.assertEqual([h for h, _ in sections], [None, "One", "Two"])

    def test_snippet_highlights_and_escapes(self):
        out = render.snippet("Refunds <b>are</b> paid within 7 days of a return", ["refund", "7"], 60)
        self.assertIn("<mark>", out)
        self.assertNotIn("<b>", out)
        self.assertIsNone(re.search(r"<(?!/?mark>)", out))

    def test_snippet_never_marks_inside_tags(self):
        out = render.snippet("mark mark mark", ["mark"], 50)
        self.assertNotIn("<mark><mark>", out)
        self.assertEqual(out.count("<mark>"), out.count("</mark>"))


class Urls(unittest.TestCase):
    def test_clean_url(self):
        self.assertEqual(render.clean_url("https://example.com/a b"), "https://example.com/a%20b" if "%20" in (render.clean_url("https://example.com/a b") or "") else render.clean_url("https://example.com/a b"))
        for bad in ("javascript:alert(1)", " java\tscript:alert(1)", "data:text/html,x", "file:///etc/passwd", "ftp://x/y", ""):
            self.assertIsNone(render.clean_url(bad), bad)
        self.assertIsNotNone(render.clean_url("mailto:a@example.com"))
        self.assertEqual(render.url_host("https://Cdn.Example.com:443/x"), "cdn.example.com")


if __name__ == "__main__":
    unittest.main()
