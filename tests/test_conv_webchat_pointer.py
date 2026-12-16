"""The old Website chat card points to Conversations and takes its state from the new widget."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from reckon_sales_agent.conversations.widget.pointer import pointer_state  # noqa: E402

JS = (ROOT / "reckon_sales_agent/reckon_sales_agent/page/sales_channels/sales_channels.js").read_text(encoding="utf-8")


class State(unittest.TestCase):
    def test_no_website_inbox_is_off(self):
        self.assertEqual(pointer_state([])["state"], "off")
        self.assertEqual(pointer_state([{"enabled": 0, "origins": "https://a.com"}])["state"], "off")

    def test_an_enabled_inbox_with_a_website_is_on_and_counted(self):
        out = pointer_state([{"enabled": 1, "origins": "https://a.com"}, {"enabled": 1, "origins": "https://b.com\n"},
                             {"enabled": 0, "origins": "https://c.com"}])
        self.assertEqual((out["state"], out["count"]), ("on", 2))

    def test_enabled_without_a_website_needs_attention(self):
        for origins in (None, "", "  \n "):
            self.assertEqual(pointer_state([{"enabled": 1, "origins": origins}])["state"], "warn")

    def test_one_ready_inbox_makes_it_on_even_if_another_is_not(self):
        out = pointer_state([{"enabled": 1, "origins": ""}, {"enabled": 1, "origins": "https://a.com"}])
        self.assertEqual((out["state"], out["count"]), ("on", 1))


class Page(unittest.TestCase):
    def test_the_card_text_and_the_state_come_from_the_new_widget(self):
        self.assertIn('__("Website chat is now in Conversations")', JS)
        tile = JS[JS.index('key: "webchat"'):JS.index('key: "whatsapp"')]
        self.assertIn("d.webchat.pointer", tile)
        self.assertNotIn("d.webchat.enabled", tile)  # never the old switch
        self.assertIn("__(\"Not connected\")", tile)

    def test_the_panel_opens_the_new_screen_and_keeps_the_old_settings_behind_a_link(self):
        panel = JS[JS.index('case "webchat":'):JS.index('case "whatsapp":')]
        for needle in ("sch-open-chat-channels", "sch-show-old-chat", "Show the old settings", "sch-wc-save"):
            self.assertIn(needle, panel)
        self.assertRegex(JS, r'frappe\.set_route\("conversation-inboxes"\)')
        self.assertRegex(panel, r'sch-old-chat" style="display:none"')

    def test_the_server_sends_the_pointer(self):
        src = (ROOT / "reckon_sales_agent/api_channels.py").read_text(encoding="utf-8")
        self.assertIn('"pointer": _widget_pointer(company)', src)
        self.assertTrue(re.search(r"def _widget_pointer", src))


if __name__ == "__main__":
    unittest.main()
