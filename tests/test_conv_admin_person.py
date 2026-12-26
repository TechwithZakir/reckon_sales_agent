"""Administrator may act as a person only when given access and signed in through the browser."""

from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

from reckon_sales_agent.conversations import service


def fake_frappe(*, request=True, user="Administrator", sid="a1b2c3", assigned=True):
    frappe = types.ModuleType("frappe")
    frappe.local = types.SimpleNamespace(request=object() if request else None)
    frappe.session = types.SimpleNamespace(user=user, sid=sid)
    frappe.db = types.SimpleNamespace(exists=lambda doctype, filters: "TUA-1" if assigned else None)
    return mock.patch.dict(sys.modules, {"frappe": frappe})


class AdministratorAsPersonTests(unittest.TestCase):
    def test_signed_in_and_assigned_counts(self):
        with fake_frappe():
            self.assertTrue(service._is_person("Administrator"))

    def test_without_access_does_not(self):
        with fake_frappe(assigned=False):
            self.assertFalse(service._is_person("Administrator"))

    def test_background_job_api_key_or_another_session_does_not(self):
        for case in ({"request": False}, {"sid": "Administrator"}, {"user": "someone@example.com"}):
            with fake_frappe(**case):
                self.assertFalse(service._is_person("Administrator"), case)

    def test_others_are_unchanged(self):
        self.assertTrue(service._is_person("someone@example.com"))
        for actor in (None, "", "system", "assistant", "assistant:v1", "rule:abc"):
            self.assertFalse(service._is_person(actor), actor)


if __name__ == "__main__":
    unittest.main()
