"""Manual bugs A1-02 / A1-03: unsubscribe token, idempotency keys and provider message id are not shown to business users.

They sit on permission level 1, which only platform staff (System Manager, Reckon Vendor Superuser) can read, so Frappe
leaves them out of the form and of every document the browser asks for. Server code reads them through the database."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "reckon_sales_agent"
DOCTYPES = ROOT / "reckon_sales_agent" / "doctype"
SECRET = {"sales_campaign_member": ("unsubscribe_token", "idempotency_key"),
          "sales_communication_event": ("provider_message_id", "idempotency_key")}
STAFF = {"System Manager", "Reckon Vendor Superuser"}


def load(name):
    return json.loads((DOCTYPES / name / f"{name}.json").read_text(encoding="utf-8"))


class HiddenFields(unittest.TestCase):
    def test_fields_are_staff_only_read_only_and_not_in_lists(self):
        for name, fields in SECRET.items():
            by_name = {f["fieldname"]: f for f in load(name)["fields"]}
            for field in fields:
                f = by_name[field]
                self.assertEqual(f.get("permlevel"), 1, (name, field))
                self.assertTrue(f.get("read_only"), (name, field))
                for flag in ("in_list_view", "in_standard_filter", "in_preview", "search_index_visible"):
                    self.assertFalse(f.get(flag), (name, field, flag))

    def test_only_platform_staff_can_read_permission_level_1(self):
        for name in SECRET:
            doc = load(name)
            level1 = [p for p in doc["permissions"] if p.get("permlevel", 0) == 1]
            self.assertEqual({p["role"] for p in level1}, STAFF, name)
            self.assertTrue(all(p.get("read") and not p.get("write") for p in level1), name)
            company_roles = {p["role"] for p in doc["permissions"] if p["role"].startswith("Reckon Sales Agent")}
            self.assertTrue(company_roles)
            self.assertFalse(company_roles & {p["role"] for p in level1})

    def test_doctype_modified_was_bumped_so_migrate_applies_it(self):
        for name in SECRET:
            self.assertGreaterEqual(load(name)["modified"], "2026-12-22", name)


class NoAddButtonOnMessages(unittest.TestCase):
    """Manual bug C-04: Add Sales Outreach Message opened a form that cannot be saved."""

    def test_list_hides_the_add_button_and_form_leaves_new(self):
        base = DOCTYPES / "sales_outreach_message"
        listing = (base / "sales_outreach_message_list.js").read_text(encoding="utf-8")
        self.assertIn("btn_primary.hide()", listing)
        self.assertIn("can_create = false", listing)
        self.assertIn("refresh(listview)", listing)
        form = (base / "sales_outreach_message.js").read_text(encoding="utf-8")
        self.assertIn("frm.is_new()", form)
        self.assertIn('frappe.set_route("List", "Sales Outreach Message")', form)


if __name__ == "__main__":
    unittest.main()
