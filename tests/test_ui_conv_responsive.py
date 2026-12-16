"""Static responsive and accessibility checks for the Conversations CSS, widget frame and Help Center (no browser)."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "reckon_sales_agent"
CSS = APP / "public" / "css"
CONV = (CSS / "conv.css").read_text(encoding="utf-8")
WIDGET = (CSS / "rsa_widget.css").read_text(encoding="utf-8")
HELP = (CSS / "help.css").read_text(encoding="utf-8")
APPJS = (APP / "public" / "js" / "conv" / "conv_app.js").read_text(encoding="utf-8")


def media_blocks(css: str, needle: str) -> str:
    """Text of every @media block whose condition contains needle (balanced braces)."""
    out = []
    for m in re.finditer(r"@media([^{]*)\{", css):
        if needle not in m.group(1):
            continue
        depth, i = 1, m.end()
        while depth and i < len(css):
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        out.append(css[m.end():i])
    return "\n".join(out)


class TestBreakpoints(unittest.TestCase):
    def test_conv_has_phone_tablet_and_desktop_breakpoints(self):
        for needle in ("max-width: 767px", "max-width: 1279px", "min-width: 768px", "max-width: 400px"):
            self.assertTrue(media_blocks(CONV, needle), needle)

    def test_phone_is_one_pane_with_bottom_bar_and_safe_areas(self):
        phone = media_blocks(CONV, "max-width: 767px")
        self.assertIn('data-pane="thread"', phone)
        self.assertIn(".cv-bottombar", phone)
        self.assertIn("safe-area-inset-bottom", phone)
        self.assertIn("100dvh", phone)
        self.assertIn("--cv-vvh", phone)

    def test_tablet_rail_collapses_to_icons(self):
        tablet = media_blocks(CONV, "min-width: 768px")
        self.assertIn("grid-template-columns: 56px", tablet)
        self.assertIn(".cv-nav-t", tablet)

    def test_bottom_bar_is_in_the_page_and_back_navigation_exists(self):
        self.assertIn("cv-bottombar", APPJS)
        self.assertIn('case "back-list"', APPJS)
        self.assertIn("visualViewport", APPJS)

    def test_reduced_motion_and_contrast_hooks(self):
        for css in (CONV, WIDGET, HELP):
            self.assertIn("prefers-reduced-motion", css)
        self.assertIn("forced-colors", CONV)
        self.assertIn("prefers-color-scheme: dark", HELP)


class TestTouchTargets(unittest.TestCase):
    def test_phone_touch_targets_are_44px(self):
        phone = media_blocks(CONV, "max-width: 767px")
        self.assertRegex(phone, r"\.cv-ibtn[^{]*\{[^}]*min-height: 44px|min-height: 44px[^}]*\}", "buttons")
        self.assertIn(".cv-ibtn { min-width: 44px; }", phone)
        self.assertIn("min-height: 48px", phone)  # bottom bar
        self.assertIn("min-height: 44px", media_blocks(CONV, "max-width: 767px"))

    def test_phone_inputs_do_not_trigger_zoom(self):
        self.assertIn("font-size: 16px", media_blocks(CONV, "max-width: 767px"))
        self.assertIn("font-size: 16px", media_blocks(WIDGET, "max-width: 519px"))
        self.assertIn("font-size: 16px", media_blocks(HELP, "max-width: 560px"))

    def test_widget_targets(self):
        self.assertRegex(WIDGET, r"\.rsa-x \{ min-width: 44px; min-height: 44px; \}")
        self.assertIn("min-width: 44px; min-height: 44px", media_blocks(WIDGET, "max-width: 519px"))
        self.assertIn("100dvh", WIDGET)
        self.assertIn("safe-area-inset-bottom", WIDGET)

    def test_help_targets(self):
        self.assertIn("min-height: 44px", HELP)


class TestNoOverflow(unittest.TestCase):
    def test_no_fixed_wide_widths_outside_media_queries(self):
        """A plain `width: NNNpx` of 321px or more can overflow a 360px phone; use max-width/min()."""
        for name, css in (("conv.css", CONV), ("help.css", HELP), ("rsa_widget.css", WIDGET)):
            bare = re.sub(r"@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
            for m in re.finditer(r"(?<![-\w])width:\s*(\d+)px", bare):
                self.assertLess(int(m.group(1)), 321, f"{name}: width {m.group(0)}")
            for m in re.finditer(r"(?<![-\w])min-width:\s*(\d+)px", bare):
                self.assertLess(int(m.group(1)), 321, f"{name}: {m.group(0)}")

    def test_wide_panes_can_shrink(self):
        for sel in (".cv-thread", ".cv-list", ".cvs-main"):
            self.assertRegex(CONV, re.escape(sel) + r"[^{]*\{[^}]*min-width: 0|min-width: 0[^}]*\}", sel)
        self.assertIn("overflow-wrap", CONV)
        self.assertIn("overflow-wrap", HELP)
        self.assertIn("overflow-wrap", WIDGET)

    def test_wide_tables_scroll_inside_their_wrapper(self):
        self.assertIn(".cvs-tablewrap { overflow-x: auto; }", CONV)
        self.assertIn("overflow-x: auto", HELP)


class TestPagesAndTemplates(unittest.TestCase):
    def test_every_public_page_sets_a_viewport(self):
        for rel in ("www/help/index.html", "www/chat/frame.html", "www/chat/index.html"):
            self.assertIn("width=device-width", (APP / rel).read_text(encoding="utf-8"), rel)

    def test_no_forbidden_names_in_shipped_css_or_ui(self):
        banned = re.compile(r"chatwoot|captain", re.I)
        files = list(CSS.glob("*.css")) + list((APP / "public" / "js" / "conv").glob("*.js"))
        for p in files:
            if p.name in ("rsa_canva.css",):
                continue
            self.assertIsNone(banned.search(p.read_text(encoding="utf-8")), p.name)


if __name__ == "__main__":
    unittest.main()


class ConvAccessibilityTests(unittest.TestCase):
    """CA6: keyboard and screen-reader rules for the inbox."""

    def _read(self, rel):
        import pathlib
        return (pathlib.Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "public" / rel).read_text(encoding="utf-8")

    def test_conversation_list_is_a_list_of_buttons_not_a_listbox(self):
        src = self._read("js/conv/conv_list.js")
        self.assertNotIn('role="listbox"', src)
        self.assertNotIn('role="option"', src)
        self.assertIn('aria-current="true"', src)

    def test_menu_fold_buttons_say_if_the_menu_is_open(self):
        src = self._read("js/conv/conv_list.js")
        self.assertIn('data-act="fold-rail" aria-expanded="true"', src)
        self.assertIn('data-act="unfold-rail" aria-expanded="false"', src)

    def test_tabs_can_be_moved_with_arrow_keys(self):
        src = self._read("js/conv/conv_app.js")
        for needle in ('"ArrowRight"', '"ArrowLeft"', '"Home"', '"End"', '[role="tab"]'):
            self.assertIn(needle, src)

    def test_focus_ring_reduced_motion_and_forced_colours(self):
        css = self._read("css/conv.css")
        for needle in (":focus-visible", "prefers-reduced-motion: reduce", "forced-colors: active", "outline-offset: -2px"):
            self.assertIn(needle, css)


class WhatsAppInboxTests(unittest.TestCase):
    """WA3: delivery words, the 24-hour window lock and the template picker."""

    def _read(self, rel):
        return (Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "public" / rel).read_text(encoding="utf-8")

    def test_delivery_words_are_visible_and_named(self):
        src = self._read("js/conv/conv_thread.js")
        for word in ('__("Sent")', '__("Delivered")', '__("Read")', '__("Failed")'):
            self.assertIn(word, src)
        self.assertIn('role="img" aria-label=', src)
        self.assertIn('data-act="retry"', src)

    def test_closed_window_locks_the_free_reply_and_offers_templates(self):
        comp = self._read("js/conv/conv_composer.js")
        for needle in ("window_open === false", "wa-locked", 'data-c="tpl-open"', "sendWhatsappTemplate", "JSON.stringify(vals)", "more than 24 hours"):
            self.assertIn(needle, comp)
        api = self._read("js/conv/conv_api.js")
        self.assertIn("list_whatsapp_templates", api)
        self.assertIn("send_whatsapp_template", api)

    def test_outside_inbox_sender_label(self):
        self.assertIn("Agent (sent outside the inbox)", self._read("js/conv/conv_thread.js"))

    def test_whatsapp_is_a_channel_filter_and_has_an_icon(self):
        i18n = self._read("js/conv/conv_i18n.js")
        self.assertIn("WhatsApp:", i18n)
        self.assertIn("ch-whatsapp", i18n)


class OrdersBlockTests(unittest.TestCase):
    """WA5: orders in the contact panel are lazy, read-only and never show addresses."""

    def _read(self, rel):
        return (Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "public" / rel).read_text(encoding="utf-8")

    def test_orders_call_and_lazy_load(self):
        self.assertIn("get_contact_orders", self._read("js/conv/conv_api.js"))
        app = self._read("js/conv/conv_app.js")
        self.assertIn("ensureOrders", app)
        self.assertIn("detailsVisible", app)

    def test_orders_block_links_to_sales_order_and_has_no_address(self):
        src = self._read("js/conv/conv_contact.js")
        self.assertIn("/desk/sales-order/", src)
        self.assertIn('rel="noopener noreferrer"', src)
        body = src.split("function ordersBody")[1].split("function notesBody")[0]
        self.assertNotIn("address", body.lower())


class OldListPointerTests(unittest.TestCase):
    def test_staff_who_keep_the_old_lists_see_a_pointer_to_conversations(self):
        src = (Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "public" / "js" / "conv" / "conv_routes.js").read_text(encoding="utf-8")
        for needle in ("Conversations has moved", "Open Conversations", 'frappe.set_route("sales-inbox")', '"Sales Chat Message"'):
            self.assertIn(needle, src)


class WhatsAppReconnectTests(unittest.TestCase):
    def test_reconnect_banner_blocks_sending_and_opens_the_settings_card(self):
        base = Path(__file__).resolve().parent.parent / "reckon_sales_agent" / "public" / "js" / "conv"
        comp = (base / "conv_composer.js").read_text(encoding="utf-8")
        app = (base / "conv_app.js").read_text(encoding="utf-8")
        api = (base / "conv_api.js").read_text(encoding="utf-8")
        for needle in ("needsReconnect", "WhatsApp is disconnected. Reconnect it to send messages.", "Reconnect WhatsApp", 'data-c="tpl-refresh"'):
            self.assertIn(needle, comp)
        self.assertIn('frappe.set_route("conversation-settings", "whatsapp")', app)
        self.assertIn("refresh_whatsapp_templates", api)
