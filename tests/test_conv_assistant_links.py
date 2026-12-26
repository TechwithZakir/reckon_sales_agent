"""Links the assistant gives customers must open real pages (found in sandbox QA: the portal record name was used, not its address)."""
import unittest

from reckon_sales_agent.conversations.assistant import knowledge as K
from reckon_sales_agent.conversations.assistant.frappe_ports import https_url


class Links(unittest.TestCase):
    ART = {"name": "A1", "title": "Refunds", "slug": "refund-policy", "locale": "en", "summary": "Money back.",
           "body_markdown": "Refunds are paid in 7 days."}

    def test_article_chunks_point_at_the_public_address_of_the_help_center(self):
        rows = K.article_rows("acme-help", self.ART)
        self.assertTrue(rows)
        self.assertTrue(all(r["url"] == "/help/acme-help/en/a/refund-policy" for r in rows))

    def test_links_to_customers_use_https_except_for_local_hosts(self):
        self.assertEqual(https_url("http://erpdev.reckon.tech"), "https://erpdev.reckon.tech")
        self.assertEqual(https_url("https://a.example"), "https://a.example")
        self.assertEqual(https_url("http://localhost:8000"), "http://localhost:8000")
        self.assertEqual(https_url("http://site.localhost:8000"), "http://site.localhost:8000")
        self.assertEqual(https_url(""), "")


if __name__ == "__main__":
    unittest.main()


class WordsThatLookLikeSchemes(unittest.TestCase):
    def test_live_data_is_not_a_link(self):
        from reckon_sales_agent.conversations.assistant.answer import filter_links

        self.assertEqual(filter_links("Live data: order status.", frozenset()), "Live data: order status.")
        self.assertNotIn("base64", filter_links("See data:text/html;base64,AAAA now", frozenset()))
