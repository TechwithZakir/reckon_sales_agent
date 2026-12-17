"""Round 2 of the Social Content UI bug list (SC-001..SC-028): one check per fix, written before the fix.
Static: they read the page scripts, the stylesheet and the Bangla rows. No bench, no browser."""
import csv
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"
PAGES = APP / "reckon_sales_agent" / "page"
JSDIR = APP / "public" / "js" / "content"
CSS = APP / "public" / "css" / "content.css"
NAMES = ("content_hub", "content_calendar", "content_studio", "content_library", "content_ideas", "content_performance")


def page(n):
    return (PAGES / n / f"{n}.js").read_text(encoding="utf-8")


def shared(n):
    return (JSDIR / f"{n}.js").read_text(encoding="utf-8")


class TestSC004LibraryDeleteConfirmEscapesTheName(unittest.TestCase):
    def test_the_stored_name_is_escaped_before_it_goes_into_the_confirm_box(self):
        src = page("content_library")
        m = re.search(r"frappe\.confirm\(__\(\"Delete[^\n]*", src)
        self.assertTrue(m, "the delete confirm is missing")
        self.assertIn("${e(r.title)}", m.group(0))
        self.assertNotIn("[r.title]", m.group(0))


CSS_TEXT = CSS.read_text(encoding="utf-8")


class TestSC001TitleFollowsThePage(unittest.TestCase):
    def test_every_page_sets_its_title_on_each_visit(self):
        for n in NAMES:
            src = page(n)
            self.assertRegex(src, r"on_page_show = \(wrapper\) => \{ if \(!wrapper\.screen\) return; wrapper\.screen\.page\.set_title\(__\(", n)


class TestSC002DayFromCalendar(unittest.TestCase):
    def test_the_composer_reads_the_day_from_the_address_as_well_as_route_options(self):
        src = page("content_studio")
        self.assertIn("addressOptions()", src)
        self.assertIn("URLSearchParams(window.location.search)", src)
        # typed text must survive a second show of the page
        self.assertIn("this.dirty ? {} : this.addressOptions()", src)


class TestSC003DidNotGoOutTile(unittest.TestCase):
    def test_the_tile_shows_the_failed_posts_on_the_hub_itself(self):
        src = page("content_hub")
        self.assertIn('data-scroll="failed"', src)
        self.assertIn("data-failed", src)
        self.assertIn("list(s.failed)", src)
        self.assertIn("Vw().itemRow", src)


class TestSC005SC006SC008OneSaveAndPlainMessage(unittest.TestCase):
    def test_library_and_idea_saves_are_locked_and_use_the_inline_message(self):
        studio, ideas = page("content_studio"), page("content_ideas")
        self.assertIn("if (this.savingLib) return;", studio)
        self.assertIn('needText(d, "name"', studio)
        self.assertIn('needText(d, "title"', ideas)
        self.assertIn("d.disable_primary_action();", ideas.split("create_idea")[0].split("primary_action: (v)")[1])
        for src in (studio, ideas):
            self.assertNotIn("reqd: 1 }],\n\t\t\t\tprimary_action_label: __(\"Save\")", src)
        self.assertNotIn('label: __("Give it a name"), reqd: 1', studio)
        self.assertNotIn('label: __("The idea in a few words"), reqd: 1', ideas)

    def test_the_composer_names_the_missing_title_beside_the_box(self):
        src = page("content_studio")
        self.assertIn('data-slot="titlemsg"', src)
        self.assertNotIn('frappe.msgprint(__("Say what the post is about first."))', src)


class TestSC009PastTime(unittest.TestCase):
    def test_a_past_planned_time_is_warned_about_under_the_box(self):
        src = page("content_studio")
        self.assertIn('data-slot="whenmsg"', src)
        self.assertIn("paintWhen()", src)
        self.assertIn("d.getTime() < Date.now()", src)


class TestSC011SC012SC021Composer(unittest.TestCase):
    def test_a_greyed_button_says_why(self):
        src = page("content_studio")
        self.assertIn('disabled title="${e(why(act))}"', src)

    def test_cancel_and_post_now_have_a_way_to_keep_it(self):
        src = page("content_studio")
        self.assertIn("secondary_action_label: keepLabel", src)
        self.assertIn('__("Keep it")', src)

    def test_a_plain_saved_mark_shows_after_any_save(self):
        src = page("content_studio")
        self.assertIn("this.justSaved = true;", src)
        self.assertIn('__("Saved")', src.split("paintStatus() {")[1])


class TestSC013HubAsksOnce(unittest.TestCase):
    def test_a_second_load_while_one_is_running_waits_for_it(self):
        src = page("content_hub")
        self.assertIn("if (this.reading) return this.reading;", src)


class TestSC018HubAgreesWithIntegrations(unittest.TestCase):
    def test_a_by_hand_channel_with_an_account_says_connected_and_by_hand(self):
        src = page("content_hub")
        self.assertIn("Connected. Posts from here are made by hand", src)
        self.assertIn("(c.accounts || []).length", src)


class TestSC020PlatformCardBadge(unittest.TestCase):
    def test_settings_cards_say_on_or_off_not_connected(self):
        src = (PAGES / "sales_channels" / "sales_channels.js").read_text(encoding="utf-8")
        self.assertIn("const state_word = (item, state, text) => (item.platform ? text || STATE_LABEL[state] : STATE_LABEL[state]);", src)
        self.assertEqual(src.count("${e(STATE_LABEL[state])}"), 0)


class TestSC023SC024Keyboard(unittest.TestCase):
    def test_a_focused_channel_chip_has_a_ring(self):
        self.assertIn(".rsa-ct-tab:has(input:focus-visible)", CSS_TEXT)
        self.assertIn("outline: 2px solid var(--ct-accent)", CSS_TEXT)

    def test_toggling_a_channel_keeps_the_keyboard_on_it(self):
        src = page("content_studio")
        self.assertIn("a redraw must not send the keyboard back to the top", src)


class TestAuraTheme(unittest.TestCase):
    """SC-025, SC-027: colours come from the Aura tokens and follow dark mode and the accent colour."""

    def lines_outside_definitions(self):
        return [ln for ln in CSS_TEXT.splitlines() if not re.match(r"\s*--ct-[a-z0-9-]+:", ln)]

    def test_no_colour_is_written_outside_the_token_definitions(self):
        for ln in self.lines_outside_definitions():
            self.assertNotRegex(ln, r"#[0-9a-fA-F]{3,8}\b", ln)
            self.assertNotRegex(ln, r"\b(rgb|rgba|hsl)\(", ln)

    def test_the_stylesheet_reads_the_aura_tokens(self):
        for token in ("--aura-accent", "--aura-solid", "--aura-hover", "--aura-line", "--aura-text", "--aura-muted", "--aura-ok-fg", "--aura-warn-fg", "--aura-bad-fg"):
            self.assertIn(token, CSS_TEXT)

    def test_the_accent_colour_drives_today_the_plus_buttons_and_selected_tabs(self):
        for sel in (".rsa-ct-day.today", ".rsa-ct-day .n button", ".rsa-ct-tab.on"):
            row = next(ln for ln in CSS_TEXT.splitlines() if sel in ln)
            self.assertIn("--ct-accent", row, sel)

    def test_font_sizes_use_the_desk_text_scale_not_fixed_pixels(self):
        for ln in self.lines_outside_definitions():
            for m in re.finditer(r"font-size:\s*([^;]+);", ln):
                self.assertIn("var(--text-", m.group(1), ln)

    def test_the_preview_phone_and_picture_boxes_are_not_white(self):
        for sel in (".rsa-ct-phone {", ".rsa-ct-tilecard .pic", ".rsa-ct-mediarow .m .pic", ".rsa-ct-thumb {"):
            row = next(ln for ln in CSS_TEXT.splitlines() if sel in ln)
            self.assertIn("var(--ct-", row, sel)


class TestSC026NoInlineStyles(unittest.TestCase):
    def test_no_page_script_writes_a_style_attribute_except_the_meter_width(self):
        files = [PAGES / n / f"{n}.js" for n in NAMES] + sorted(JSDIR.glob("*.js"))
        for p in files:
            for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if 'style="' in ln or "style='" in ln:
                    self.assertIn('style="width:${pct}%"', ln, f"{p.name}:{i}")


class TestSC019SC028Names(unittest.TestCase):
    def test_a_file_named_picture_gets_a_readable_title(self):
        src = shared("content_views")
        self.assertIn("function libraryTitle(r)", src)
        self.assertIn("libraryTitle(r)", src.split("function libraryCard")[1])

    def test_each_page_has_one_name_in_the_sidebar_title_and_buttons(self):
        core = shared("content_core")
        for route, name in (("content-hub", "Content Hub"), ("content-calendar", "Content Calendar"), ("content-studio", "Post Composer"),
                            ("content-library", "Content Library"), ("content-ideas", "Content Ideas"), ("content-performance", "Performance")):
            self.assertIn(f'["{route}", __("{name}")]', core)
            folder = route.replace("-", "_")
            self.assertIn(f'title: __("{name}")', page(folder))
            self.assertIn(f'set_title(__("{name}"))', page(folder))
        self.assertIn('__("Write a post")', page("content_hub"))
        self.assertNotIn("Write one post", page("content_hub"))


class TestBanglaRows(unittest.TestCase):
    NEW = ("Show the posts that need another try", "Posts that did not go out", "Connected. Posts from here are made by hand", "Picture from {0}",
           "Video from {0}", "Give your idea a few words.", "Give it a name.", "Not yet", "Choose where to post first.")

    def test_every_new_sentence_has_a_bangla_row_in_the_content_file(self):
        with open(APP / "translations" / "content_bn.csv", encoding="utf-8", newline="") as f:
            table = {r[0]: r[1] for r in csv.reader(f) if len(r) >= 2}
        for key in self.NEW:
            self.assertTrue(table.get(key), key)
            self.assertEqual(key.count("{0}"), table[key].count("{0}"), key)


class TestAssetsAreBumped(unittest.TestCase):
    def test_all_six_pages_load_the_new_files(self):
        for n in NAMES:
            self.assertIn('const V = "?v=20261217g";', page(n), n)


class TestSC016SocialAccountFormWords(unittest.TestCase):
    def test_the_form_banner_is_in_plain_words_and_names_a_way_forward(self):
        src = (APP / "reckon_sales_agent" / "doctype" / "sales_social_account" / "sales_social_account.js").read_text(encoding="utf-8")
        for word in ("long-lived", "w_organization_social", "access token", "IG user"):
            self.assertNotIn(word, src)
        self.assertIn("Press Check Connection, or connect it again from the Integrations page.", src)
        with open(APP / "translations" / "content_forms_bn.csv", encoding="utf-8", newline="") as f:
            table = {r[0]: r[1] for r in csv.reader(f) if len(r) >= 2}
        self.assertEqual(len(table), 3)
        self.assertTrue(all(table.values()))


class TestSC007LongNames(unittest.TestCase):
    def test_a_long_unbroken_name_wraps_inside_its_card(self):
        row = next(ln for ln in CSS_TEXT.splitlines() if ".rsa-ct-tilecard .meta" in ln)
        self.assertIn("overflow-wrap: anywhere", row)


class TestRound3Fixes(unittest.TestCase):
    def test_sc029_a_past_day_from_the_calendar_says_why_no_time_was_set(self):
        src = page("content_studio")
        self.assertIn("That day has already passed, so no time was set.", src)

    def test_sc030_a_long_name_in_the_delete_confirm_wraps(self):
        self.assertIn('<span class="rsa-ct-wrap">${e(r.title)}</span>', page("content_library"))
        self.assertRegex(CSS_TEXT, r"\.rsa-ct-wrap\s*\{[^}]*overflow-wrap:\s*anywhere")

    def test_sc031_the_raw_last_error_gets_a_plain_note(self):
        form = (APP / "reckon_sales_agent" / "doctype" / "sales_social_account" / "sales_social_account.js").read_text(encoding="utf-8")
        self.assertIn('set_df_property("last_error", "description"', form)

    def test_sc032_a_refused_drop_also_shows_a_toast_where_the_person_is_looking(self):
        src = page("content_calendar")
        self.assertIn('C().toast(stop.message, "orange")', src)
