"""Conversation alerts: loaded on every Desk page, no floating button, a click opens the Inbox (no bench)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

APP = Path(__file__).parents[1] / "reckon_sales_agent"
DOCK = APP / "public" / "js" / "sales_dock.js"


class AlertTests(unittest.TestCase):
    def test_loaded_on_every_desk_page(self):
        hooks = (APP / "hooks.py").read_text(encoding="utf-8")
        self.assertIn('"/assets/reckon_sales_agent/js/{name}?v={_asset_version(name)}"', hooks)  # the URL carries the file's fingerprint
        self.assertIn('"sales_dock.js"', hooks)
        self.assertIn('"rsa_help.js"', hooks)
        self.assertTrue(DOCK.is_file())

    def test_no_floating_button_and_old_one_is_removed(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertNotIn("rd-launch", js)
        self.assertNotIn("position: fixed", js)
        self.assertNotIn("document.body.appendChild", js)
        self.assertIn('document.getElementById("rsa-dock")', js)
        self.assertIn("old.remove()", js)

    def test_uses_the_conversation_api_quietly_and_live_updates(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertIn('const API = "reckon_sales_agent.api_conversations."', js)
        # The list and the access check are asked quietly: a user without Sales Agent must see no error.
        self.assertIn('quiet("threads")', js)
        self.assertIn('quiet("dock_access")', js)
        self.assertIn("frappe.realtime.on(EVENT,", js)
        self.assertIn('const EVENT = "rsa_inbox"', js)

    def test_alert_opens_the_inbox(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertIn('const INBOX_URL = "/desk/sales-agent/sales-inbox"', js)
        self.assertIn("frappe.show_alert(", js)
        self.assertIn("frappe.router.push_state(INBOX_URL)", js)
        self.assertIn('frappe.set_route("sales-inbox")', js)  # fallback

    def test_waiting_summary_once_per_tab_and_not_on_the_inbox(self):
        js = DOCK.read_text(encoding="utf-8")
        summary = js.split("function summarize() {")[1].split("\n\t}")[0]
        self.assertIn("route_is_inbox() || count <= session.get()", summary)
        self.assertIn("sessionStorage", js)
        self.assertIn('frappe.get_route() || [])[0] === "sales-inbox"', js)

    def test_the_badge_counts_what_the_inbox_counts(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertIn('quiet("waiting_count")', js)
        self.assertIn("const waiting = () => state.count;", js)
        api = (APP / "api_conversations.py").read_text(encoding="utf-8")
        self.assertIn('service.counts(who.company, who).get("waiting")', api)
        self.assertIn('[["waiting_since", "is", "set"]]', (APP / "conversations" / "service.py").read_text(encoding="utf-8"))

    def test_muted_chats_never_alert(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertIn("r.needs_reply && !muted(r.prospect)", js)

    def test_waiting_count_beside_inbox_and_in_the_aura_dock(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertIn('.body-sidebar a.item-anchor[href$="/sales-inbox"]', js)
        self.assertIn('class="notification-count"', js)  # looks like Notification's count
        self.assertIn('document.querySelector(".aura-tools")', js)
        self.assertIn('tools.insertBefore(btn, tools.querySelector(\'[data-aura-action="mode"]\'))', js)
        self.assertIn('$(document).on("page-change", redraw)', js)  # Frappe redraws the sidebar
        self.assertIn("new MutationObserver(", js)

    def test_inbox_tab_with_count_in_the_aura_phone_tab_bar(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertIn('document.querySelector(".aura-tabbar")', js)
        self.assertIn('nav.insertBefore(tab, nav.querySelector(\'[data-aura-tab="notifications"]\'))', js)
        self.assertIn('tab.classList.toggle("on", route_is_inbox())', js)

    def test_count_is_live(self):
        js = DOCK.read_text(encoding="utf-8")
        self.assertIn("frappe.realtime.on(EVENT, refresh)", js)
        self.assertIn('document.addEventListener("visibilitychange"', js)
        self.assertIn('frappe.realtime.socket.on("connect", refresh)', js)


if __name__ == "__main__":
    unittest.main()
