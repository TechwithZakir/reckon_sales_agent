"""A Company's greeting on a new chat, and Bangla for Bangladesh numbers."""

import unittest

from reckon_sales_agent.conversations.assistant.language import (
    bangla_for_number,
    is_bangladeshi_number,
    with_greeting,
)

SET = {"greeting_bn": "আসসালামু আলাইকুম।", "greeting_en": "Assalamu Alaikum!"}


class GreetingTests(unittest.TestCase):
    def test_new_chat_starts_with_the_company_greeting_once(self):
        self.assertEqual(with_greeting("Hello, and welcome back! We sell ERP.", SET, "en", True),
                         "Assalamu Alaikum!\n\nWe sell ERP.")
        self.assertEqual(with_greeting("হ্যালো! কীভাবে সাহায্য করতে পারি?", SET, "bn", True),
                         "আসসালামু আলাইকুম।\n\nকীভাবে সাহায্য করতে পারি?")

    def test_later_replies_have_no_greeting(self):
        self.assertEqual(with_greeting("Hi! It costs nothing to try.", SET, "en", False), "It costs nothing to try.")

    def test_salam_is_answered_in_kind(self):
        self.assertTrue(with_greeting("We are here.", SET, "en", True, "Assalamu alaikum").startswith("Wa alaikum assalam!"))

    def test_without_a_greeting_nothing_changes(self):
        self.assertEqual(with_greeting("Hello! Welcome.", {}, "en", True), "Hello! Welcome.")
        self.assertEqual(with_greeting("Highlights: stock and sales.", SET, "en", False), "Highlights: stock and sales.")

    def test_bangla_for_numbers_follows_the_company_switch(self):
        on = {"bangla_for_bd_numbers": 1, "languages": "en,bn"}
        self.assertTrue(bangla_for_number(on, "+8801975348123"))
        self.assertFalse(bangla_for_number(on, "+14155550100"))
        self.assertFalse(bangla_for_number({**on, "bangla_for_bd_numbers": 0}, "+8801975348123"))
        self.assertFalse(bangla_for_number({**on, "languages": "en"}, "+8801975348123"))

    def test_bangladesh_numbers(self):
        for yes in ("+8801975348123", "880 1975-348123", "008801975348123"):
            self.assertTrue(is_bangladeshi_number(yes), yes)
        for no in ("", None, "+14155550100", "01975348123"):
            self.assertFalse(is_bangladeshi_number(no), no)


if __name__ == "__main__":
    unittest.main()
