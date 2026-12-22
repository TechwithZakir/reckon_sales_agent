"""Round 2 QA fixes in the Conversations area (CV-xxx in docs/release/ui-bug-list-conversations-2026-12-17.md).

CV-025 an erased person's empty conversation is not listed or counted    CV-006 the finish time cannot be before the answer time
CV-019 the panel bar, the m key and the Show all button exist and sit outside the panels
CV-004/005 the Save button is blocked while saving                        CV-024 Block asks first
CV-001 the History call names a server function that exists               CV-020/021 no own palette, no inline style in the page files
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_world as W  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"
JS = APP / "public" / "js"
PAGES = APP / "reckon_sales_agent" / "page"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ErasedConversations(unittest.TestCase):
    def setUp(self):
        self.world = W.TwoCompanyWorld().install()
        self.addCleanup(self.world.uninstall)
        self.w = self.world.w
        self.world.prepare_messaging()
        from reckon_sales_agent.conversations import service
        from reckon_sales_agent.conversations.types import ConversationFilters

        self.service, self.F = service, ConversationFilters
        self.pa = self.world.prospect[W.A]
        self.admin = W.user_of("admin", W.A)

    def listing(self):
        rows, _c, counts = self.service.list_rows(W.A, self.world.ctx(self.admin), self.F(), "all", None, 100)
        return {r.name for r in rows}, counts

    def test_an_erased_person_leaves_no_empty_conversation_in_the_list_or_the_counts(self):
        before, counts_before = self.listing()
        mine = {r["name"] for r in self.w.rows("Sales Conversation") if r["company"] == W.A and r["prospect"] == self.pa}
        self.assertTrue(mine & before, "the test needs a listed conversation for this person")
        self.service.erase_contact(W.A, self.pa, self.admin)
        after, counts_after = self.listing()
        self.assertFalse(mine & after)
        self.assertLess(counts_after["all"], counts_before["all"])

    def test_the_erase_title_is_the_one_the_list_hides(self):
        self.service.erase_contact(W.A, self.pa, self.admin)
        titles = {r["title"] for r in self.w.rows("Sales Conversation") if r["company"] == W.A and r["prospect"] == self.pa}
        self.assertEqual(titles, {self.service.ERASED_TITLE})


    def test_erase_sets_the_explicit_mark_resolves_the_stub_and_clears_waiting(self):
        for r in self.w.rows("Sales Conversation"):
            if r["company"] == W.A and r["prospect"] == self.pa:
                r["waiting_since"] = "2026-12-01 10:00:00"
        self.service.erase_contact(W.A, self.pa, self.admin)
        for r in self.w.rows("Sales Conversation"):
            if r["company"] == W.A and r["prospect"] == self.pa:
                self.assertEqual((r["erased"], r["status"], r["waiting_since"]), (1, "Resolved", None))

    def test_only_the_mark_hides_a_row_a_live_conversation_titled_erased_contact_is_listed(self):
        mine = next(r for r in self.w.rows("Sales Conversation") if r["company"] == W.A and r["prospect"] == self.pa)
        mine["title"] = self.service.ERASED_TITLE  # a script named a live lead like this; no erase happened
        shown, _counts = self.listing()
        self.assertIn(mine["name"], shown)
        rows, _c, _n = self.service.list_rows(W.A, self.world.ctx(self.admin), self.F(), "all", None, 100)
        self.assertNotEqual(next(r for r in rows if r.name == mine["name"]).contact_name, "")
        mine["erased"] = 1
        shown, _counts = self.listing()
        self.assertNotIn(mine["name"], shown)

    def test_another_company_sees_none_of_this_companys_conversations(self):
        self.service.erase_contact(W.A, self.pa, self.admin)
        rows, _c, _n = self.service.list_rows(W.B, self.world.ctx(W.user_of("admin", W.B)), self.F(), "all", None, 100)
        self.assertTrue(all(self.w.row("Sales Conversation", r.name)["company"] == W.B for r in rows))
        self.assertTrue(rows)


class DisplayTitle(unittest.TestCase):
    def test_never_blank(self):
        from datetime import datetime

        from reckon_sales_agent.conversations.service import display_title

        self.assertEqual(display_title("Acme", "x"), "Acme")
        self.assertEqual(display_title(None, " Chat "), "Chat")
        self.assertEqual(display_title("", "", "WhatsApp", datetime(2026, 12, 1, 9, 5)), "WhatsApp 01 Dec 09:05")
        self.assertEqual(display_title(None, None), "Unnamed contact")
        self.assertEqual(display_title(None, "Erased contact", "Email"), "Email")


class MarkErasedPatch(unittest.TestCase):
    def setUp(self):
        from reckon_sales_agent.patches import mark_erased_conversations as m

        self.m = m

    def test_a_live_lead_titled_erased_contact_is_retitled_not_hidden(self):
        proof = self.m.evidence({"business_name": "Acme Ltd"}, None)  # the lead exists, profile not anonymised
        self.assertFalse(proof)
        self.assertEqual(self.m.decide("Erased contact", 0, 0, really_erased=proof), "retitle")
        self.assertEqual(self.m.decide("Erased contact", None, 1, really_erased=proof), "retitle")

    def test_only_real_evidence_and_no_messages_marks_a_stub(self):
        self.assertTrue(self.m.evidence(None, None))  # the lead is gone
        self.assertTrue(self.m.evidence({"business_name": "Erased record"}, None))
        self.assertTrue(self.m.evidence({"business_name": "Acme"}, "2026-12-01 10:00:00"))
        self.assertEqual(self.m.decide("Erased contact", 0, 0, really_erased=True), "mark")
        self.assertEqual(self.m.decide("Erased contact", 0, 2, really_erased=True), "retitle")  # messages left: live

    def test_marked_rows_with_messages_are_unmarked_and_others_skipped(self):
        self.assertEqual(self.m.decide("Acme", 1, 3, really_erased=False), "unmark")
        self.assertEqual(self.m.decide("Erased contact", 1, 0, really_erased=True), "skip")
        self.assertEqual(self.m.decide("Acme", 0, 0, really_erased=False), "skip")

    def test_both_patches_registered_once(self):
        lines = (Path(__file__).parents[1] / "reckon_sales_agent" / "patches.txt").read_text(encoding="utf-8").split()
        for name in ("mark_erased_conversations", "restore_wrongly_titled_conversations"):
            self.assertEqual(lines.count(f"reckon_sales_agent.patches.{name}"), 1)


class AnswerTime(unittest.TestCase):
    def test_finish_time_cannot_be_shorter_than_answer_time(self):
        source = text(APP / "conversations" / "sla.py")
        self.assertIn("resolution < first", source)
        self.assertIn("cannot be shorter than the time to answer", source)


class PanelBar(unittest.TestCase):
    def setUp(self):
        self.app = text(JS / "conv" / "conv_app.js")
        self.css = text(APP / "public" / "css" / "conv.css")
        self.keys = text(JS / "conv" / "conv_i18n.js")

    def test_each_panel_has_a_labelled_button_outside_the_panels(self):
        for act in ("view-menu", "view-list", "view-details", "reset-layout"):
            self.assertIn(f'data-act="{act}"', self.app)
        bar = self.app[self.app.index('class="cv-viewbar"'):self.app.index('data-role="thead"')]
        self.assertIn(">${e(__(\"Menu\"))}<", bar)
        self.assertIn(">${e(__(\"List\"))}<", bar)
        self.assertIn(">${e(__(\"Details\"))}<", bar)
        self.assertIn("Show all", bar)

    def test_the_menu_has_a_key_and_the_key_is_listed(self):
        self.assertIn('k === "m"', self.app)
        self.assertIn('keys: "m"', self.keys)

    def test_the_empty_screen_with_a_hidden_list_offers_the_list(self):
        self.assertIn('data-act="show-list">${e(__("Show the list"))}', self.app)

    def test_the_bar_is_styled(self):
        self.assertIn(".cv-viewbar", self.css)


class SavesAndConfirms(unittest.TestCase):
    def test_settings_save_ignores_a_second_click_and_disables_the_button(self):
        source = text(JS / "conv" / "conv_settings.js")
        self.assertIn("if (this.state.saving) return;", source)
        self.assertIn('prop("disabled", true)', source)

    def test_block_asks_first(self):
        source = text(JS / "conv" / "conv_app.js")
        self.assertIn('__("Block this person?")', source)

    def test_other_dialogs_block_a_second_save(self):
        self.assertIn("dialog._saving", text(PAGES / "conversation_inboxes" / "conversation_inboxes.js"))
        self.assertIn("d._saving", text(PAGES / "help_center" / "help_center.js"))
        self.assertIn("d._saving", text(PAGES / "support_assistant" / "support_assistant.js"))

    def test_confirmations_name_the_action_and_have_a_cancel(self):
        self.assertIn("secondary_action_label: __(\"Cancel\")", text(JS / "rsa_ui.js"))
        for page in ("help_center/help_center.js", "support_assistant/support_assistant.js", "conversation_inboxes/conversation_inboxes.js"):
            self.assertNotIn("frappe.confirm(", text(PAGES / page), page)
        self.assertNotIn("frappe.confirm(", text(JS / "conv" / "help_article_editor.js"))


class HistoryCall(unittest.TestCase):
    def test_the_editor_calls_a_function_that_exists(self):
        editor = text(JS / "conv" / "help_article_editor.js")
        names = set(re.findall(r'call\("(\w+)"', editor))
        api = text(APP / "api_v1_conversations_help.py")
        defined = set(re.findall(r"^def (\w+)\(", api, re.M))
        self.assertFalse(names - defined, names - defined)


class Aura(unittest.TestCase):
    def test_conv_css_takes_its_colours_from_aura(self):
        css = text(APP / "public" / "css" / "conv.css")
        head = css[:css.index(".cv *, .cvs *")]
        for token in ("--aura-solid", "--aura-ok-fg", "--aura-warn-fg", "--aura-bad-fg", "--aura-line", "--aura-accent"):
            self.assertIn(token, head)
        self.assertNotIn("#15132b", css)
        self.assertNotIn('data-theme="dark"] .cv-menu-pop', css)

    def test_no_inline_style_or_hex_in_the_page_files(self):
        files = [PAGES / "support_assistant" / "support_assistant.js", PAGES / "help_center" / "help_center.js",
                 JS / "conv" / "help_article_editor.js", JS / "conv" / "conv_reports.js", JS / "conv" / "conv_routes.js"]
        for f in files:
            src = text(f)
            self.assertNotRegex(src, r"""style=["']""", f.name)
            self.assertNotIn("cssText", src, f.name)
            own = re.sub(r"(default: [^\n]*\"#[0-9a-fA-F]{6}\"[^\n]*|description: __\(\"For example #[0-9a-fA-F]{6}\"\))", "", src)  # the help centre accent is data the owner picks
            self.assertNotRegex(own, r"""["'`: ]#[0-9a-fA-F]{3,6}\b""", f.name)

    def test_the_support_assistant_tabs_have_css(self):
        css = text(APP / "public" / "css" / "conv_pages.css")
        self.assertIn(".sa-tabs", css)
        self.assertIn("conv_pages.css", text(PAGES / "support_assistant" / "support_assistant.js"))


class DialogWrapper(unittest.TestCase):
    def test_present_uses_the_frappe_dialog_wrapper(self):
        # CV-028: Frappe dialogs expose $wrapper; `$wrap` is undefined, which threw in present() and left the channel picker blank.
        src = text(PAGES / "conversation_inboxes" / "conversation_inboxes.js")
        self.assertIn("dialog.$wrapper", src)
        self.assertNotIn("const $wrap = dialog.$wrap;", src)


if __name__ == "__main__":
    unittest.main()
