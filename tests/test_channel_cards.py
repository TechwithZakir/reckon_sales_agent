"""Integrations page: cards for X, TikTok and YouTube Shorts. Static checks of the page script and of the one
server value it reads (the owner's publish switches). Fakes only: no sign-in, no token, no address shown."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))

from reckon_sales_agent.providers.social.registry import publish_switches  # noqa: E402

APP = ROOT / "reckon_sales_agent"
JS = (APP / "reckon_sales_agent" / "page" / "sales_channels" / "sales_channels.js").read_text(encoding="utf-8")
API = (APP / "api_channels.py").read_text(encoding="utf-8")
CARDS = {"x": "X", "tiktok": "TikTok", "youtube": "YouTube Shorts"}


class PublishSwitches(unittest.TestCase):
    def test_all_three_are_off_by_default(self):
        self.assertEqual(publish_switches({}), {"x": False, "tiktok": False, "youtube": False})

    def test_only_the_owner_key_turns_one_on(self):
        self.assertEqual(publish_switches({"rsa_social_publish_tiktok": 1}),
                         {"x": False, "tiktok": True, "youtube": False})

    def test_the_answer_is_only_yes_or_no(self):
        out = publish_switches({"rsa_social_x_client_secret": "S3CRET", "rsa_social_publish_x": "1"})
        self.assertEqual(out["x"], True)
        self.assertNotIn("S3CRET", repr(out))
        self.assertTrue(all(isinstance(v, bool) for v in out.values()))

    def test_the_overview_returns_the_switches_from_the_agent(self):
        self.assertIn('"publish_switches": publish_switches()', API)
        self.assertIn("from reckon_sales_agent.agents.social_agent import publish_switches", API)
        agent = (APP / "agents" / "social_agent.py").read_text(encoding="utf-8")
        self.assertIn("switches(frappe.conf)", agent)


class Cards(unittest.TestCase):
    def test_each_channel_has_a_card_a_panel_and_it_notes(self):
        for key, platform in CARDS.items():
            self.assertRegex(JS, rf'key: "{key}", cat: "social"')
            self.assertIn(f'case "{key}":', JS)
            self.assertRegex(JS, rf"\b{key}: \[__\(")
            self.assertIn(f'own_social(d, ["{platform}"])', JS)

    def test_state_is_not_connected_until_an_account_is_on(self):
        block = JS[JS.index("function own_social"):JS.index("function social(")]
        self.assertIn('__("Not connected")', block)
        self.assertNotIn("Waiting for the system provider", block)

    def test_the_switch_is_read_only_and_shows_the_plain_reason(self):
        block = JS[JS.index("own_card(d, key, name"):JS.index("connect_button(provider")]
        self.assertRegex(block, r'class="sch-publish-switch" disabled')
        self.assertIn("d.publish_switches", block)
        for who in ("X", "TikTok", "Google"):
            self.assertIn(f"Posts go out by hand until the owner turns this on after {who} approves the app.", JS)

    def test_no_connect_button_and_no_server_call_for_these_cards(self):
        panel = JS[JS.index('case "x":'):JS.index('case "twilio":')]
        self.assertNotIn("connect_button(", panel)
        self.assertNotIn("this.call(", panel)
        self.assertNotIn("sch-connect", JS[JS.index("own_card(d, key, name"):JS.index("connect_button(provider")])

    def test_owner_steps_name_no_key_value_or_address(self):
        text = JS[JS.index('case "x":'):JS.index('case "twilio":')]
        self.assertNotRegex(text, r"https?://")
        self.assertNotRegex(text, r"rsa_social_|client_secret|bench set-config")

    def test_each_card_has_a_reason_and_five_owner_steps(self):
        doc = (ROOT / "docs" / "content-agent" / "channels.md").read_text(encoding="utf-8")
        for key in ("rsa_social_publish_x", "rsa_social_publish_tiktok", "rsa_social_publish_youtube"):
            self.assertIn(key, doc)
        for platform in ("x", "tiktok", "youtube"):
            panel = JS[JS.index(f'case "{platform}":'):]
            panel = panel[:panel.index("]);")]
            self.assertGreaterEqual(len(re.findall(r"__\(", panel)), 6)


if __name__ == "__main__":
    unittest.main()
