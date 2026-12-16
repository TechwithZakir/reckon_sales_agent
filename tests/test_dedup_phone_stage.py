"""A shared phone number alone must not fold a new record into an existing prospect (switchboard case)."""
import sys
import types
import unittest

if "frappe" not in sys.modules:
    try:
        import frappe  # noqa: F401
    except Exception:
        sys.modules["frappe"] = types.ModuleType("frappe")

from reckon_sales_agent.discovery import dedup  # noqa: E402


def row(name, business, phone="+8801711000000", email=None):
    return {"name": name, "business_name": business, "phone": phone, "normalized_phone": phone, "email": email}


class PhoneStageTests(unittest.TestCase):
    def test_switchboard_with_different_business_is_not_a_match(self):
        new = {"business_name": "Rahim Pharmacy", "phone": "+8801711000000"}
        self.assertIsNone(dedup.phone_exact_match(new, [row("P1", "Karim Garments Ltd")]))

    def test_same_phone_and_same_business_matches(self):
        new = {"business_name": "Karim Garments Limited", "phone": "+8801711000000"}
        self.assertEqual(dedup.phone_exact_match(new, [row("P1", "Karim Garments Ltd")]), "P1")

    def test_first_real_match_wins_among_several(self):
        new = {"business_name": "Karim Garments Ltd", "phone": "+8801711000000"}
        rows = [row("P1", "Other Shop"), row("P2", "Karim Garments Ltd")]
        self.assertEqual(dedup.phone_exact_match(new, rows), "P2")


if __name__ == "__main__":
    unittest.main()
