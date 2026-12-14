"""CA1: automation rules, macros and canned variables: pure parts (no Frappe)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.contracts.errors import ValidationFailed  # noqa: E402
from reckon_sales_agent.conversations import canned, rules  # noqa: E402
from reckon_sales_agent.conversations.types import RuleSpec  # noqa: E402


def rule(conds, mode="All", event="Message created"):
    return RuleSpec(event=event, match_mode=mode, conditions=tuple(conds))


class Matching(unittest.TestCase):
    facts = {"event": "Message created", "channel": "WhatsApp", "status": "Open", "priority": "High", "message_text": "I need a REFUND now",
             "label": ["Billing", "vip"], "assignee": None, "waiting_minutes": 45, "first_message": True,
             "business_hours": False, "attributes": {"plan": "pro"}}

    def test_table(self):
        rows = [
            ([("channel", "equal_to", "whatsapp")], True),
            ([("channel", "not_equal_to", "Email")], True),
            ([("message_text", "contains", "refund")], True),
            ([("message_text", "does_not_contain", "invoice")], True),
            ([("label", "equal_to", "billing")], True),
            ([("label", "does_not_contain", "spam")], True),
            ([("assignee", "is_not_present", "")], True),
            ([("assignee", "is_present", "")], False),
            ([("waiting_minutes", "greater_than", "30")], True),
            ([("waiting_minutes", "less_than", "30")], False),
            ([("first_message", "equal_to", "true")], True),
            ([("business_hours", "equal_to", "open")], False),
            ([("attribute:plan", "equal_to", "PRO")], True),
            ([("attribute:missing", "is_present", "")], False),
            ([("nonsense", "equal_to", "x")], False),          # unknown field fails closed
            ([("channel", "regex", "x")], False),               # unknown operator fails closed
            ([("message_text", "contains", "")], False),        # empty needle never matches
            ([], True),
        ]
        for conds, want in rows:
            self.assertEqual(rules.matches(rule(conds), self.facts), want, conds)

    def test_all_vs_any(self):
        conds = [("channel", "equal_to", "Email"), ("priority", "equal_to", "High")]
        self.assertFalse(rules.matches(rule(conds, "All"), self.facts))
        self.assertTrue(rules.matches(rule(conds, "Any"), self.facts))

    def test_event_must_match(self):
        self.assertFalse(rules.matches(rule([], event="Conversation created"), self.facts))


class Actions(unittest.TestCase):
    def test_closed_list(self):
        self.assertIn("assign_agent", rules.ACTIONS)
        for bad in ("run_python", "delete_conversation", "send_email", ""):
            with self.assertRaises(ValidationFailed):
                rules.validate_action(bad, {})

    def test_parameters_are_checked(self):
        self.assertEqual(rules.validate_action("set_priority", {"priority": "Urgent"}), {"priority": "Urgent"})
        self.assertEqual(rules.validate_action("snooze", {"hours": "24"}), {"hours": 24})
        self.assertEqual(rules.validate_action("resolve", {}), {})
        self.assertEqual(rules.validate_action("add_private_note", {"text": "  two   words "}), {"text": "two words"})
        bad = [("set_priority", {"priority": "Huge"}), ("snooze", {"hours": 0}), ("snooze", {"hours": 721}),
               ("snooze", {"hours": 1.5}), ("add_label", {}), ("add_label", {"label": "x", "extra": 1}),
               ("resolve", {"anything": 1}), ("set_attribute", {"key": "Bad Key", "value": "v"}),
               ("add_private_note", {"text": "x" * 2001})]
        for action, params in bad:
            with self.assertRaises(ValidationFailed, msg=(action, params)):
                rules.validate_action(action, params)

    def test_conditions_validation(self):
        rules.validate_conditions("All", [("channel", "equal_to", "Email"), ("attribute:plan", "contains", "x")])
        with self.assertRaises(ValidationFailed):
            rules.validate_conditions("Some", [])
        with self.assertRaises(ValidationFailed):
            rules.validate_conditions("All", [("channel", "matches_regex", "x")])
        with self.assertRaises(ValidationFailed):
            rules.validate_conditions("All", [("attribute:Bad", "equal_to", "x")])

    def test_every_action_has_a_schema_and_a_permission(self):
        self.assertEqual(set(rules.ACTIONS), set(rules._SCHEMA))
        self.assertEqual(set(rules.ACTIONS), set(rules._NEEDS))

    def test_depth_cap_is_five(self):
        self.assertEqual(rules.MAX_DEPTH, 5)
        self.assertEqual(rules.current_depth(), 0)


class CannedVariables(unittest.TestCase):
    def test_only_whitelisted_names(self):
        out = canned.render_template("Hi {{contact.name}}, {{ agent.name }} here. {{conversation.id}} {{system.secret}} {{__import__}}",
                                     {"contact.name": "Ann", "agent.name": "Bo", "conversation.id": "12",
                                      "system.secret": "LEAK"})
        self.assertEqual(out, "Hi Ann, Bo here. 12  ")

    def test_values_cannot_inject_placeholders(self):
        out = canned.render_template("{{contact.name}}", {"contact.name": "{{agent.name}}"})
        self.assertNotIn("{{", out)

    def test_empty(self):
        self.assertEqual(canned.render_template("", {}), "")
        self.assertEqual(canned.render_template(None, {}), "")


class Stop(unittest.TestCase):
    def test_stop_words(self):
        from reckon_sales_agent.conversations import attributes
        for yes in ("STOP", " stop. ", "Unsubscribe", "opt out!"):
            self.assertTrue(attributes.is_stop_keyword(yes), yes)
        for no in ("please don't stop", "stop the delivery of my order", "", None):
            self.assertFalse(attributes.is_stop_keyword(no), no)


if __name__ == "__main__":
    unittest.main()
