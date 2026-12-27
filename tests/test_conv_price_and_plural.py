"""Two misses seen on a live chat: "salaries" did not find "salary", and a price question found the pricing page but not
the passages that state the prices."""

import unittest

from reckon_sales_agent.conversations.assistant import graph, retrieve
from reckon_sales_agent.conversations.types import Passage


def passage(name: str, text: str, score: float = 0.9) -> Passage:
    return Passage(chunk=name, ref_doctype="", ref_name="", title="Pricing", heading=None, text=text, url=None,
                   score=score, language="en")


class Ports:
    def __init__(self, found):
        self.found, self.asked = found, []

    def search(self, query, language, k):
        self.asked.append(query)
        return self.found


class Plurals(unittest.TestCase):
    def test_plural_finds_singular(self):
        self.assertEqual(retrieve._matches("salaries", ["salary", "salary"]), 2.0)
        self.assertEqual(retrieve._matches("records", ["record"]), 1.0)

    def test_other_words_are_unchanged(self):
        self.assertEqual(retrieve._matches("business", ["busines"]), 0.0)
        self.assertEqual(retrieve._matches("price", ["pricing"]), 0.0)


class PriceQuestions(unittest.TestCase):
    def test_passages_with_amounts_come_first_headline_before_table(self):
        intro = passage("intro", "Each module has its own plan and price.")
        table = passage("table", "Features and limits " * 5 + "Basic ৳15,000 per year")
        headline = passage("head", "From ৳1,500 per month")
        ports = Ports([table, intro, headline])
        got = graph.with_prices([intro], ports, "What is the price?", "en")
        self.assertEqual([p.chunk for p in got], ["head", "table", "intro"])
        self.assertIn(graph.PRICE_SEARCH, ports.asked[0])

    def test_no_second_search_when_an_amount_is_already_there(self):
        ports = Ports([])
        stated = [passage("p", "Plans start at $15 per month")]
        self.assertEqual(graph.with_prices(stated, ports, "price?", "en"), stated)
        self.assertEqual(ports.asked, [])

    def test_a_number_that_is_not_money_is_not_a_price(self):
        intro = [passage("intro", "15-day free trial")]
        self.assertEqual(graph.with_prices(intro, Ports([]), "price?", "en"), intro)


if __name__ == "__main__":
    unittest.main()
