"""The Desk side of data skills: list, switch, allowed details, admin-only auto send, the test box. Fakes only, no Frappe."""
import unittest
from unittest import mock

from conv_assistant_fakes import FakePorts
from conv_dataskills_fakes import FakeData, pick

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.assistant import data_admin as admin
from reckon_sales_agent.conversations.assistant.fake_llm import FakeSupportLLM
from reckon_sales_agent.conversations.types import UserCtx


def ctx(role="admin", company="Acme"):
    return UserCtx(user="u@x.com", company=company, role=role, teams=(), inboxes=())


class FakeStore:
    """In-memory Conv Data Skill rows keyed by (company, skill); a Company only ever sees its own."""

    def __init__(self):
        self.rows: dict[tuple[str, str], admin.Stored] = {}
        self.saves: list[tuple] = []

    def load(self, company):
        return {s: v for (c, s), v in self.rows.items() if c == company}

    def save(self, company, skill, values):
        self.rows[(company, skill)] = values
        self.saves.append((company, skill, values))

    def calls_today(self, company, skill):
        return 2


def runner(script):
    return FakePorts(llm=FakeSupportLLM(script=script)).runner()


class Listing(unittest.TestCase):
    def test_every_lookup_is_listed_and_off_by_default(self):
        out = admin.list_skills("Acme", ctx(), FakeStore())
        names = {i["skill"] for i in out["items"]}
        self.assertTrue({"my_meetings", "my_orders", "my_invoices"} <= names)
        self.assertFalse(any(i["enabled"] or i["auto_send"] for i in out["items"]))
        self.assertTrue(out["can_allow_auto_send"])

    def test_a_company_sees_only_its_own_switches(self):
        store = FakeStore()
        store.rows[("Rival", "my_orders")] = admin.Stored(True, True)
        store.rows[("Acme", "my_meetings")] = admin.Stored(True)
        items = {i["skill"]: i for i in admin.list_skills("Acme", ctx(), store)["items"]}
        self.assertTrue(items["my_meetings"]["enabled"])
        self.assertFalse(items["my_orders"]["enabled"])
        self.assertFalse(items["my_orders"]["auto_send"])

    def test_fields_show_what_is_allowed_and_never_a_secret_looking_name(self):
        store = FakeStore()
        store.rows[("Acme", "my_orders")] = admin.Stored(True, False, 0, 200, ("name", "status"))
        item = next(i for i in admin.list_skills("Acme", ctx("manager"), store)["items"] if i["skill"] == "my_orders")
        allowed = {f["name"] for f in item["fields"] if f["allowed"]}
        self.assertEqual(allowed, {"name", "status"})
        self.assertFalse(item["all_fields_allowed"])
        self.assertFalse(admin.list_skills("Acme", ctx("manager"), store)["can_allow_auto_send"])

    def test_a_viewer_cannot_read_the_screen(self):
        with self.assertRaises(PermissionDenied):
            admin.list_skills("Acme", ctx("viewer"), FakeStore())


class Saving(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()

    def save(self, skill, data, c=None, confirm=None, company="Acme"):
        return admin.save_skill(company, c or ctx(), skill, data, confirm, self.store)

    def test_switching_on_saves_for_this_company_only(self):
        out = self.save("my_meetings", {"enabled": 1})
        self.assertTrue(out["enabled"])
        self.assertEqual(list(self.store.rows), [("Acme", "my_meetings")])

    def test_an_unknown_lookup_or_detail_is_refused(self):
        with self.assertRaises(ValidationFailed):
            self.save("drop_table", {"enabled": 1})
        with self.assertRaises(ValidationFailed):
            self.save("my_invoices", {"allowed_fields": ["name", "cost_center"]})
        with self.assertRaises(ValidationFailed):
            self.save("my_invoices", {"allowed_fields": "name"})
        self.assertEqual(self.store.rows, {})

    def test_numbers_are_checked(self):
        with self.assertRaises(ValidationFailed):
            self.save("my_meetings", {"max_rows": 99})
        with self.assertRaises(ValidationFailed):
            self.save("my_meetings", {"daily_cap": 0})
        with self.assertRaises(ValidationFailed):
            self.save("my_meetings", {"daily_cap": "many"})

    def test_all_details_ticked_means_no_narrowing(self):
        names = [i for i in next(i for i in admin.list_skills("Acme", ctx(), self.store)["items"] if i["skill"] == "my_meetings")["fields"]]
        out = self.save("my_meetings", {"enabled": 1, "allowed_fields": [f["name"] for f in names]})
        self.assertTrue(out["all_fields_allowed"])
        out = self.save("my_meetings", {"allowed_fields": ["title"]})
        self.assertEqual([f["name"] for f in out["fields"] if f["allowed"]], ["title"])

    def test_a_viewer_or_agent_cannot_change_anything(self):
        for role in ("viewer", "agent"):
            with self.assertRaises(PermissionDenied):
                self.save("my_meetings", {"enabled": 1}, ctx(role))
        self.assertEqual(self.store.saves, [])

    def test_sending_without_approval_needs_an_admin_and_the_typed_phrase(self):
        with self.assertRaises(PermissionDenied):
            self.save("my_invoices", {"enabled": 1, "auto_send": 1}, ctx("manager"), admin.CONFIRM_PHRASE)
        with self.assertRaises(ValidationFailed):
            self.save("my_invoices", {"enabled": 1, "auto_send": 1}, ctx("admin"), "yes")
        self.assertEqual(self.store.saves, [])
        out = self.save("my_invoices", {"enabled": 1, "auto_send": 1}, ctx("admin"), "send without  approval")
        self.assertTrue(out["auto_send"])

    def test_a_manager_may_still_turn_auto_send_off_and_the_lookup_off(self):
        self.save("my_invoices", {"enabled": 1, "auto_send": 1}, ctx("admin"), admin.CONFIRM_PHRASE)
        out = self.save("my_invoices", {"auto_send": 0}, ctx("manager"))
        self.assertFalse(out["auto_send"])
        self.save("my_invoices", {"auto_send": 1}, ctx("admin"), admin.CONFIRM_PHRASE)
        out = self.save("my_invoices", {"enabled": 0}, ctx("manager"))
        self.assertFalse(out["auto_send"])        # switching the lookup off also drops the send-without-approval switch

    def test_saving_again_with_auto_send_already_on_needs_no_new_phrase(self):
        self.save("my_invoices", {"enabled": 1, "auto_send": 1}, ctx("admin"), admin.CONFIRM_PHRASE)
        out = self.save("my_invoices", {"daily_cap": 50, "auto_send": 1}, ctx("manager"))
        self.assertEqual(out["daily_cap"], 50)

    def test_the_company_argument_is_the_signed_in_one_not_a_field_of_the_data(self):
        self.save("my_meetings", {"enabled": 1, "company": "Rival", "skill": "my_orders"}, company="Acme")
        self.assertEqual(list(self.store.rows), [("Acme", "my_meetings")])


class TestBox(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()

    def ask(self, q, script, conversation=None, backend=None, c=None):
        with mock.patch("reckon_sales_agent.conversations.permissions.assert_can") as can:
            out = admin.try_question("Acme", c or ctx(), q, conversation, backend=backend, runner=runner(script), store=self.store)
        return out, can

    def test_a_general_question_makes_no_model_call(self):
        out, _ = self.ask("What are your opening hours?", [])
        self.assertFalse(out["uses_records"])

    def test_without_a_conversation_it_names_the_lookup_and_reads_no_record(self):
        self.store.rows[("Acme", "my_orders")] = admin.Stored(True, False, 0, 200, ("name", "status", "grand_total"))
        out, _ = self.ask("Where is my order?", [pick("my_orders")])
        self.assertEqual((out["skill"], out["enabled"], out["decision"]), ("my_orders", True, "waits_for_approval"))
        self.assertEqual(sorted(out["details"]), ["Order", "Status", "Total"])
        self.assertNotIn("records", out)

    def test_a_switched_off_lookup_is_said_to_be_off(self):
        out, _ = self.ask("Where is my order?", [pick("my_orders")])
        self.assertFalse(out["enabled"])
        self.assertEqual(out["note"], admin.MSG_OFF)

    def test_a_pick_of_something_that_is_not_a_lookup_is_reported_as_none(self):
        out, _ = self.ask("Where is my order?", [pick("drop_table")])
        self.assertEqual(out["status"], "none")

    def test_with_a_conversation_it_runs_the_real_lookup_for_that_customer_only(self):
        data = FakeData()
        out, can = self.ask("When is my next meeting?", [pick("my_meetings", when="upcoming")], conversation="C1", backend=data)
        self.assertEqual(out["status"], "ok")
        self.assertIn("Product demo", out["records"])
        self.assertNotIn("Bob private", out["records"])
        self.assertNotIn("Rival meeting", out["records"])
        self.assertEqual(data.queries[0].filters[:2], (("company", "=", "Acme"), ("prospect", "=", "P-ann")))
        self.assertIn(mock.call(mock.ANY, "view", "C1"), can.call_args_list)

    def test_the_test_is_audited_as_a_test_and_does_not_use_the_customers_allowance(self):
        data = FakeData()
        with mock.patch("reckon_sales_agent.conversations.service.audit") as audit:
            self.ask("When is my next meeting?", [pick("my_meetings", when="upcoming")], conversation="C1", backend=data)
        self.assertEqual(audit.call_args.args[2], admin.TEST_EVENT)
        self.assertEqual(data.audits, [])
        detail = audit.call_args.args[5]
        self.assertNotIn("Product demo", str(detail))

    def test_an_unverified_customer_is_refused_in_plain_words(self):
        out, _ = self.ask("When is my next meeting?", [], conversation="C1", backend=FakeData(verified=False))
        self.assertEqual(out["status"], "denied")
        self.assertEqual(out["message"], admin.WHY["data_unverified"])
        self.assertNotIn("records", out)

    def test_a_conversation_the_person_cannot_see_is_refused(self):
        with mock.patch("reckon_sales_agent.conversations.permissions.assert_can",
                        side_effect=[None, PermissionDenied("no")]):
            with self.assertRaises(PermissionDenied):
                admin.try_question("Acme", ctx(), "When is my next meeting?", "C-OTHER", backend=FakeData(), runner=runner([]))

    def test_a_conversation_of_another_company_finds_nothing(self):
        """The real permission check treats a missing and a foreign conversation alike (``facts_for`` is Company-scoped)."""
        from reckon_sales_agent.conversations import permissions
        with mock.patch.object(permissions, "facts_for", return_value=None):
            with self.assertRaises(PermissionDenied):
                admin.try_question("Acme", ctx(), "When is my next meeting?", "C-RIVAL", backend=FakeData(), runner=runner([]))

    def test_a_short_question_is_refused(self):
        with self.assertRaises(ValidationFailed):
            self.ask("hi", [])


class Source(unittest.TestCase):
    def test_the_screen_never_builds_sql_or_takes_a_company_from_the_browser(self):
        import ast
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[1] / "reckon_sales_agent"
        api = (root / "api_v1_conversations_data.py").read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(api)):
            if isinstance(node, ast.FunctionDef) and node.decorator_list:
                params = {a.arg for a in node.args.args}
                self.assertFalse(params & {"company", "tenant", "user"}, node.name)
        for text in (api, (root / "conversations" / "assistant" / "data_admin.py").read_text(encoding="utf-8")):
            self.assertNotIn("frappe.db.sql", text)
            self.assertNotIn("sql(", text)


if __name__ == "__main__":
    unittest.main()
