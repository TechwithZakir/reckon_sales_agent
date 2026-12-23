"""The Google client typed on the settings screen, with site config as the fallback."""

import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from reckon_sales_agent.storage import frappe_adapters as fa

DOCTYPE = Path(__file__).resolve().parents[1] / (
    "reckon_sales_agent/reckon_sales_agent/doctype/sales_agent_platform_settings/sales_agent_platform_settings.json")


class Settings(dict):
    def get_password(self, field, raise_exception=True):
        return self.get("_plain_" + field, "")


def fake_frappe(screen=None, conf=None):
    def throw(message, *a, **k):
        raise ValueError(message)
    module = types.ModuleType("frappe")
    module.get_cached_doc = lambda name: Settings(screen or {})
    module.conf = conf or {}
    module.throw = throw
    module._ = lambda text: text
    return mock.patch.dict(sys.modules, {"frappe": module})


CONF = {"rsa_google_client_id": "conf-id", "rsa_google_client_secret": "conf-secret"}
SCREEN = {"google_client_id": " screen-id ", "google_client_secret": "*****",
          "_plain_google_client_secret": " screen-secret "}


class GoogleClientTests(unittest.TestCase):
    def test_the_screen_wins_and_the_secret_is_decrypted(self):
        with fake_frappe(SCREEN, CONF):
            self.assertEqual(fa.google_client(), ("screen-id", "screen-secret"))

    def test_site_config_still_works_when_the_screen_is_empty(self):
        with fake_frappe({}, CONF):
            self.assertEqual(fa.google_client(), ("conf-id", "conf-secret"))

    def test_halves_are_never_mixed(self):
        with fake_frappe({"google_client_id": "screen-id"}, CONF):
            self.assertEqual(fa.google_client(), ("conf-id", "conf-secret"))

    def test_nothing_set_says_where_to_add_it(self):
        with fake_frappe({"google_client_id": "screen-id"}):
            with self.assertRaisesRegex(ValueError, "Sales Agent Platform Settings"):
                fa.google_client()

    def test_the_secret_is_a_password_field(self):
        fields = {f["fieldname"]: f for f in json.loads(DOCTYPE.read_text(encoding="utf-8"))["fields"]}
        self.assertEqual(fields["google_client_secret"]["fieldtype"], "Password")


if __name__ == "__main__":
    unittest.main()


class IntegrationCards(unittest.TestCase):
    """The Integrations page has one card for the platform's Google app and one for each Company's own Drive."""

    def test_both_cards_are_on_the_page_and_the_secret_is_never_sent_back(self):
        from pathlib import Path

        app = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
        js = (app / "reckon_sales_agent" / "page" / "sales_channels" / "sales_channels.js").read_text(encoding="utf-8")
        api = (app / "api_channels.py").read_text(encoding="utf-8")
        self.assertIn('{ key: "google_drive", cat: "files"', js)
        self.assertIn('{ key: "platform_google", cat: "platform", platform: true', js)
        self.assertIn('href="/desk/drive-connection"', js)
        self.assertIn('{ f: "google_client_secret", type: "secret"', js)
        self.assertIn('"google_client_secret": "secret"', api)
