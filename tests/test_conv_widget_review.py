"""CA3: the spam review queue and the optional Turnstile human check (no Frappe, no network)."""
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

from conv_widget_fakes import KEY_A, KEY_B, World  # noqa: E402

from reckon_sales_agent.conversations.errors import ChannelError  # noqa: E402
from reckon_sales_agent.conversations.widget import config as widget_config  # noqa: E402
from reckon_sales_agent.conversations.widget import review, service  # noqa: E402
from reckon_sales_agent.providers import captcha  # noqa: E402

HIDE = "see https://a.example https://b.example https://c.example"
SPAM = "FREE MONEY click here https://a.example https://b.example https://c.example"


class ReviewQueue(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)
        self.token = self.w.open()["token"]
        self.sid = next(iter(self.w.store.sessions))

    def test_a_spam_message_is_held_not_delivered_and_the_visitor_sees_a_normal_answer(self):
        out = self.w.send(self.token, SPAM, prechat={"name": "Sam", "email": "sam@example.com"})
        self.assertIsNone(out["id"])
        self.assertEqual(self.w.received, [])
        views = review.held_views(self.w.store, "Company A", None)
        self.assertEqual(len(views), 1)
        self.assertEqual(views[0]["email"], "sam@example.com")
        self.assertNotIn("ip_hash", views[0])

    def test_approve_delivers_once_and_lets_the_session_back_in(self):
        self.w.send(self.token, SPAM)
        item = review.held_views(self.w.store, "Company A", None)[0]
        review.approve(self.w.store, self.w._receive, "Company A", item["session"], item["item"], self.w.clock())
        self.assertEqual(len(self.w.received), 1)
        self.assertEqual(self.w.received[0][1].external_id.split(":")[1], self.sid)
        self.assertEqual(review.held_views(self.w.store, "Company A", None), [])
        self.assertEqual(self.w.store.sessions[self.sid]["blocked"], 0)

    def test_dismiss_deletes_the_message_and_its_contact_details(self):
        self.w.send(self.token, SPAM, prechat={"email": "sam@example.com"})
        item = review.held_views(self.w.store, "Company A", None)[0]
        review.dismiss(self.w.store, "Company A", item["session"], item["item"])
        self.assertEqual(self.w.store.sessions[self.sid]["held"], [])
        self.assertEqual(self.w.received, [])
        with self.assertRaises(ChannelError):  # already handled
            review.dismiss(self.w.store, "Company A", item["session"], item["item"])

    def test_another_company_cannot_see_or_act_on_a_held_message(self):
        self.w.send(self.token, SPAM)
        item = review.held_views(self.w.store, "Company A", None)[0]
        self.assertEqual(review.held_views(self.w.store, "Company B", None), [])
        with self.assertRaises(ChannelError) as ctx:
            review.approve(self.w.store, self.w._receive, "Company B", item["session"], item["item"], self.w.clock())
        self.assertEqual(ctx.exception.message_for_user, review.NOT_FOUND)
        self.assertEqual(self.w.received, [])

    def test_the_queue_is_capped(self):
        items = []
        for n in range(review.MAX_HELD + 5):
            items = review.add(items, {"id": str(n)})
        self.assertEqual(len(items), review.MAX_HELD)
        self.assertEqual(items[-1]["id"], str(review.MAX_HELD + 4))

    def test_a_storage_failure_never_changes_the_visitors_answer(self):
        self.w.store.hold_message = lambda *a: (_ for _ in ()).throw(RuntimeError("down"))
        out = self.w.send(self.token, SPAM)
        self.assertIsNone(out["id"])


class Turnstile(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.addCleanup(self.w.close)

    def _on(self, mode):
        self.w.store.add_company("Company A", "INBOX-A", KEY_A, "https://a.example.com", captcha_mode=mode,
                                 turnstile_site_key="0x4AAAAAAAsitekey")
        return self.w.open()["token"]

    def test_public_config_has_the_site_key_only_when_on(self):
        self.assertIsNone(self.w.open()["config"]["captcha"])
        self._on("Always")
        cfg = self.w.open()["config"]["captcha"]
        self.assertEqual(cfg["site_key"], "0x4AAAAAAAsitekey")
        self.assertNotIn("secret", str(self.w.open()["config"]).lower())

    def test_off_means_no_check_even_with_a_key(self):
        self.w.store.add_company("Company A", "INBOX-A", KEY_A, "https://a.example.com", turnstile_site_key="0x4AAAAAAAsitekey")
        token = self.w.open()["token"]
        self.assertIsNotNone(self.w.send(token)["id"])
        self.assertEqual(self.w.captcha_checked, [])

    def test_always_asks_first_then_remembers_the_session(self):
        token = self._on("Always")
        with self.assertRaises(service.WidgetError) as ctx:
            self.w.send(token)
        self.assertEqual((ctx.exception.status, ctx.exception.code), (428, "captcha_needed"))
        self.assertEqual(self.w.received, [])
        with self.assertRaises(service.WidgetError) as bad:
            self.w.send(token, captcha="wrong")
        self.assertEqual(bad.exception.code, "captcha_needed")
        self.assertIsNotNone(self.w.send(token, captcha="good-answer")["id"])
        self.assertIsNotNone(self.w.send(token, "Second one", client_id="c0000002")["id"])  # not asked again
        self.assertEqual(self.w.captcha_checked, ["wrong", "good-answer"])

    def test_on_suspicion_leaves_clean_messages_alone_and_lifts_the_hold_for_a_person(self):
        token = self._on("On suspicion")
        self.assertIsNotNone(self.w.send(token)["id"])
        self.assertEqual(self.w.captcha_checked, [])
        self.w.clock.now += timedelta(seconds=30)  # not a burst
        with self.assertRaises(service.WidgetError):
            self.w.send(token, HIDE, client_id="c0000002")
        out = self.w.send(token, HIDE, client_id="c0000002", captcha="good-answer")
        self.assertIsNotNone(out["id"])  # a person proved they are one: delivered, not held
        self.assertEqual(review.held_views(self.w.store, "Company A", None), [])

    def test_a_honeypot_bot_is_never_offered_a_challenge(self):
        token = self._on("On suspicion")
        out = self.w.send(token, "hello", signals={"honeypot": "x"}, captcha="good-answer")
        self.assertIsNone(out["id"])
        self.assertEqual(self.w.captcha_checked, [])
        self.assertEqual(len(review.held_views(self.w.store, "Company A", None)), 1)

    def test_a_provider_error_is_not_verified(self):
        token = self._on("Always")

        def boom(*a):
            raise RuntimeError("down")

        self.w.svc.verify_captcha = boom
        with self.assertRaises(service.WidgetError) as ctx:
            self.w.send(token, captcha="good-answer")
        self.assertEqual(ctx.exception.status, 400)

    def test_the_other_company_is_not_affected(self):
        self._on("Always")
        token_b = self.w.open(key=KEY_B)["token"]
        self.assertIsNotNone(self.w.send(token_b)["id"])


class Settings(unittest.TestCase):
    def test_keys_are_checked_and_the_secret_is_kept_out_of_the_cleaned_values(self):
        values = widget_config.clean_widget_values({"captcha_mode": "Always", "turnstile_site_key": " 0x4AAAAAAAsite "})
        self.assertEqual(values["captcha_mode"], "Always")
        self.assertEqual(values["turnstile_site_key"], "0x4AAAAAAAsite")
        self.assertNotIn("turnstile_secret", widget_config.clean_widget_values({"turnstile_secret": "0x4AAAAAAAsecretvalue"}))
        with self.assertRaises(ChannelError):
            widget_config.clean_widget_values({"turnstile_site_key": "bad key!"})
        with self.assertRaises(ChannelError):
            widget_config.clean_secret({"turnstile_secret": "short"})
        self.assertIsNone(widget_config.clean_secret({"turnstile_secret": "  "}))
        self.assertEqual(widget_config.clean_secret({"turnstile_secret": "0x4AAAAAAAsecretvalue"}), "0x4AAAAAAAsecretvalue")

    def test_the_real_verifier_fails_closed(self):
        v = captcha.TurnstileVerifier()
        self.assertFalse(v.verify("", "answer"))
        self.assertFalse(v.verify("0x4AAAAAAAsecretvalue", "has a space"))
        self.assertFalse(v.verify("0x4AAAAAAAsecretvalue", ""))


if __name__ == "__main__":
    unittest.main()
