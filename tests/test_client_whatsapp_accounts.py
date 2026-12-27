"""A Company connects its own WhatsApp number; it cannot take an account that is not its own."""

import unittest
from pathlib import Path

from reckon_sales_agent.agents.whatsapp_signup import may_use_account

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"


def read(path: str) -> str:
    return (APP / path).read_text(encoding="utf-8")


class AccountChoice(unittest.TestCase):
    def test_a_company_keeps_its_account_uses_its_own_or_switches_off(self):
        self.assertTrue(may_use_account("Given", "Given", [], False))
        self.assertTrue(may_use_account("Mine", "Given", ["Mine"], False))
        self.assertTrue(may_use_account("", "Given", [], False))
        self.assertTrue(may_use_account(None, None, [], False))

    def test_a_company_cannot_take_an_account_that_is_not_its_own(self):
        self.assertFalse(may_use_account("Platform account", None, [], False))
        self.assertFalse(may_use_account("Released", "Given", ["Mine"], False))

    def test_the_system_provider_may_pick_any(self):
        self.assertTrue(may_use_account("Platform account", None, [], True))

    def test_the_rule_runs_on_every_save_and_the_list_is_narrowed(self):
        self.assertIn("may_use_account(account, current", read("reckon_sales_agent/doctype/sales_agent_settings/sales_agent_settings.py"))
        accounts = read("api_channels.py").split("def _wa_accounts")[1].split("\ndef ")[0]
        self.assertIn("if not _is_vendor():", accounts)


class ClientPanel(unittest.TestCase):
    def test_manual_account_setup_is_shown_to_the_system_provider_only(self):
        js = read("reckon_sales_agent/page/sales_channels/sales_channels.js")
        self.assertIn('...(d.is_vendor ? [{ f: "whatsapp_account"', js)
        self.assertIn('(!d.is_vendor ? "" : this.section(__("Accounts available to you")', js)
