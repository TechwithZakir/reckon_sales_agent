"""Reading a whole website into the assistant's sources, and "0 = no limit" on answers per conversation (no bench)."""
import types
import unittest

from reckon_sales_agent.conversations.assistant import graph, knowledge


def page(text):
    return types.SimpleNamespace(text=text, url="https://reckon.tech/", status=200)


class Links(unittest.TestCase):
    def test_only_public_pages_of_the_same_site_once_each(self):
        links = ["/modules", "modules/", "/modules#price", "https://reckon.tech/about?x=1", "https://other.example/a",
                 "http://reckon.tech/plain", "/login", "/app/item", "/assets/a.css", "/brochure.pdf", "mailto:a@b.co"]
        self.assertEqual(knowledge.page_links(links, "https://reckon.tech/"),
                         ["https://reckon.tech/modules", "https://reckon.tech/about"])

    def test_links_and_sitemap_are_read_up_to_the_limit(self):
        def fetcher(url, **_):
            if url.endswith("robots.txt"):
                return page("User-agent: *\nAllow: /")
            if url.endswith("sitemap.xml"):
                return page("<urlset><url><loc>https://reckon.tech/from-sitemap</loc></url></urlset>")
            return page('<a href="/one">One</a> <a class="x" href="/two">Two</a>')

        found = knowledge.discover_pages("https://reckon.tech/", 10, fetcher=fetcher)
        self.assertEqual(found, ["https://reckon.tech/", "https://reckon.tech/one", "https://reckon.tech/two",
                                 "https://reckon.tech/from-sitemap"])
        self.assertEqual(len(knowledge.discover_pages("https://reckon.tech/", 2, fetcher=fetcher)), 2)


class TurnLimit(unittest.TestCase):
    def test_zero_means_no_limit_and_unset_means_eight(self):
        self.assertEqual(graph.turn_cap({"max_ai_turns_per_conversation": 0}), graph.NO_TURN_LIMIT)
        self.assertEqual(graph.turn_cap({}), 8)
        self.assertEqual(graph.turn_cap({"max_ai_turns_per_conversation": 3}), 3)


if __name__ == "__main__":
    unittest.main()
