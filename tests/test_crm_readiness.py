"""CRM readiness: campaign counts, the score and the suggestion."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from reckon_sales_agent.campaigns import readiness as r

APP = Path(__file__).resolve().parents[1] / "reckon_sales_agent"


def stats(events=(), members=(), messages=None, inbound=()):
    if messages is None:
        messages = [{"name": "M1", "status": "Sent", "channel": "Email", "sent_on": "2027-01-01 10:00:00"}]
    return r.campaign_stats(list(members), messages, [{"event_type": e, "message": "M1"} for e in events], list(inbound))


class CountsTest(unittest.TestCase):
    def test_only_real_sends_and_campaigns_count(self):
        messages = [{"name": "M1", "status": "Sent", "channel": "Email"},
                    {"name": "M2", "status": "Dry Run", "channel": "Email"},
                    {"name": "M3", "status": "Sent", "channel": "Call Task"}]
        members = [{"campaign": "A", "status": "Active"}, {"campaign": "A", "status": "Completed"},
                   {"campaign": "B", "status": "Ineligible"}]
        got = stats(members=members, messages=messages)
        self.assertEqual((got["campaigns"], got["sent"]), (1, 1))

    def test_repeated_events_count_once_per_message(self):
        got = stats(["opened", "opened", "read", "clicked", "clicked", "replied", "positive_reply"])
        self.assertEqual((got["opened"], got["clicked"], got["replied"]), (1, 1, 1))

    def test_an_automatic_reply_is_not_an_answer(self):
        got = stats(["replied"], members=[{"campaign": "A", "reply_classification": "irrelevant"}])
        self.assertEqual(r.assess(got, fit_score=90)["suggestion"], r.NOT_YET)

    def test_writing_to_us_after_a_campaign_counts_as_a_reply(self):
        got = stats(inbound=[{"text": "Send me details please", "at": "2027-01-01 11:00:00"}])
        self.assertEqual(got["replied"], 1)
        self.assertTrue(got["interested"])

    def test_an_older_message_or_an_auto_reply_does_not(self):
        got = stats(inbound=[{"text": "hello", "at": "2026-12-01 09:00:00"},
                             {"text": "I am out of office", "at": "2027-01-01 11:00:00"}])
        self.assertEqual(got["replied"], 0)


class SuggestionTest(unittest.TestCase):
    def test_opens_alone_never_make_someone_ready(self):
        many = [{"name": f"M{i}", "status": "Sent", "channel": "Email"} for i in range(5)]
        got = r.campaign_stats([], many, [{"event_type": "opened", "message": m["name"]} for m in many], [])
        out = r.assess(got, fit_score=100)
        self.assertEqual(out["suggestion"], r.FOLLOW_UP)
        self.assertLess(out["score"], r.READY_SCORE)
        self.assertEqual(r.assess(got, fit_score=10)["suggestion"], r.NOT_YET)

    def test_a_reply_is_ready_even_without_a_fit_score(self):
        self.assertEqual(r.assess(stats(["replied"]))["suggestion"], r.READY)
        self.assertEqual(r.assess(stats(["positive_reply"]))["score"], 65)

    def test_a_click_is_ready_only_with_a_good_fit(self):
        self.assertEqual(r.assess(stats(["clicked"]), fit_score=20)["suggestion"], r.FOLLOW_UP)
        self.assertEqual(r.assess(stats(["clicked"]), fit_score=72.3), {
            "score": 52, "suggestion": r.READY, "reason": r.REASONS["score"]})

    def test_replies_and_clicks_outrank_opens(self):
        opened, clicked, replied = (r.assess(stats([e]), fit_score=50)["score"] for e in ("opened", "clicked", "replied"))
        self.assertTrue(opened < clicked < replied)

    def test_do_not_contact_is_never_suggested(self):
        for out in (r.assess(stats(["positive_reply"]), fit_score=100, do_not_contact=True),
                    r.assess(stats(["positive_reply", "unsubscribed"]), fit_score=100),
                    r.assess(stats(["complained"]), in_crm=True),
                    r.assess(stats(inbound=[{"text": "STOP", "at": "2027-01-02"}]), fit_score=100)):
            self.assertEqual((out["suggestion"], out["score"]), (r.DO_NOT_CONTACT, 0))

    def test_not_interested_is_not_ready(self):
        got = stats(["replied", "clicked"], members=[{"campaign": "A", "reply_classification": "not_interested"}])
        out = r.assess(got, fit_score=90)
        self.assertEqual(out["suggestion"], r.NOT_YET)
        self.assertLessEqual(out["score"], 10)

    def test_already_in_crm_and_set_aside(self):
        self.assertEqual(r.assess(stats(["replied"]), in_crm=True)["suggestion"], r.IN_CRM)
        self.assertEqual(r.assess(stats(["replied"]), review_status="Rejected")["suggestion"], r.SET_ASIDE)


class DuplicatesTest(unittest.TestCase):
    def test_same_email_or_name_is_reported_once_and_merged_records_are_left_out(self):
        rows = [{"name": "1", "business_name": "A", "email": "x@y.com", "normalized_name": "a"},
                {"name": "2", "business_name": "A", "email": "X@y.com", "normalized_name": "a"},
                {"name": "3", "business_name": "A", "normalized_name": "a", "merged_into": "1"},
                {"name": "4", "business_name": "B", "normalized_name": "b"}]
        groups = r.duplicate_groups(rows)
        self.assertEqual([(g["same"], [x["name"] for x in g["records"]]) for g in groups], [("email", ["1", "2"])])


class WiringTest(unittest.TestCase):
    def test_the_list_shows_and_filters_the_new_fields(self):
        meta = json.loads((APP / "reckon_sales_agent/doctype/sales_prospect/sales_prospect.json").read_text(encoding="utf-8"))
        fields = {f["fieldname"]: f for f in meta["fields"]}
        for name in ("crm_readiness", "crm_score", "campaigns_count", "messages_sent", "messages_opened",
                     "messages_clicked", "replies_count"):
            self.assertEqual(fields[name].get("in_list_view"), 1, name)
            self.assertEqual(fields[name].get("read_only"), 1, name)
        self.assertEqual(fields["crm_readiness"].get("in_standard_filter"), 1)
        self.assertEqual(fields["crm_readiness"]["options"].split("\n")[1:], list(r.SUGGESTIONS))

    def test_the_numbers_cannot_be_typed_in_by_a_tenant(self):
        source = (APP / "reckon_sales_agent/doctype/sales_prospect/sales_prospect.py").read_text(encoding="utf-8")
        for name in ("crm_readiness", "crm_score", "replies_count"):
            self.assertIn(f'"{name}"', source)


if __name__ == "__main__":
    unittest.main()
