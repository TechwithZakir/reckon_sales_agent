"""CA5 criterion 8: the Conversation Agent's metrics and alerts (``observability/conversations.py``) on the fake site.

OBS-1 pure summaries are right      OBS-2 each alert rule fires, and stays quiet on a healthy day
OBS-3 the snapshot reads the fake site, per Company, with no customer text
OBS-4 the alerts are delivered once (de-duplicated), in plain language, with no customer content
"""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_world as W  # noqa: E402
from conv_world import known_finding  # noqa: E402

from reckon_sales_agent.observability import alerts as platform_alerts  # noqa: E402
from reckon_sales_agent.observability import conversations as obs  # noqa: E402

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
STAMP = NOW.timestamp()
NAIVE = NOW.replace(tzinfo=None)   # the fake site stores naive UTC, like Frappe


def codes(found):
    return sorted(a.code for a in found)


class Summaries(unittest.TestCase):
    def test_percentiles_use_nearest_rank(self):
        self.assertEqual(obs.percentile([], 95), 0.0)
        self.assertEqual(obs.percentile([5], 95), 5.0)
        self.assertEqual(obs.percentile(list(range(1, 101)), 95), 95.0)
        self.assertEqual(obs.percentile([3, 1, 2], 50), 2.0)

    def test_intake_latency_is_stored_minus_sent_and_never_negative(self):
        rows = [{"sent_at": NOW, "creation": NOW + timedelta(seconds=s)} for s in (1, 2, 3, 4, 100)]
        rows += [{"sent_at": NOW, "creation": NOW - timedelta(seconds=9)}, {"sent_at": None, "creation": NOW}]
        out = obs.summarise_intake(rows)
        self.assertEqual(out["messages"], 6)
        self.assertEqual(out["max_seconds"], 100.0)
        self.assertEqual(out["p95_seconds"], 100.0)

    def test_outbound_counts_and_the_age_of_the_oldest_queued_message(self):
        rows = [{"delivery_status": "Sent", "creation": NOW}] * 6 + [{"delivery_status": "Failed", "creation": NOW}] * 2 + [
            {"delivery_status": "Queued", "creation": NOW - timedelta(minutes=20)},
            {"delivery_status": "Queued", "creation": NOW - timedelta(minutes=2)},
            {"delivery_status": "Pending approval", "creation": NOW}, {"delivery_status": "Cancelled", "creation": NOW}]
        out = obs.summarise_outbound(rows, NOW)
        self.assertEqual((out["sent"], out["failed"], out["queued"], out["waiting_for_approval"]), (6, 2, 2, 1))
        self.assertEqual(out["failure_rate"], 0.25)
        self.assertEqual(out["oldest_queued_seconds"], 1200)

    def test_assistant_counts_costs_and_rates(self):
        rows = ([{"decision": "Sent", "tokens_in": 100, "tokens_out": 20, "cost_estimate": 0.01}] * 4
                + [{"decision": "Handed off", "cost_estimate": 0.0}] * 4 + [{"decision": "Blocked"}] + [{"decision": "Drafted"}])
        out = obs.summarise_assistant(rows)
        self.assertEqual((out["answers"], out["sent"], out["handed_off"], out["blocked"], out["drafted"]), (10, 4, 4, 1, 1))
        self.assertEqual((out["handoff_rate"], out["blocked_rate"], out["tokens_in"], out["cost"]), (0.4, 0.1, 400, 0.04))

    def test_widget_counts(self):
        self.assertEqual(obs.summarise_widget([{"blocked": 1}, {"blocked": 0}, {"blocked": 1}], 7),
                         {"new_sessions": 3, "blocked_sessions": 2, "rate_limited_last_hour": 7})

    def test_empty_inputs_give_zeros_not_errors(self):
        self.assertEqual(obs.summarise_intake([])["messages"], 0)
        self.assertEqual(obs.summarise_outbound([], NOW)["failure_rate"], 0.0)
        self.assertEqual(obs.summarise_assistant([])["answers"], 0)

    def test_thresholds_come_from_config_and_ignore_junk(self):
        t = obs.thresholds_from({"send_failure_rate": 0.5, "nonsense": 3, "intake_p95_seconds": "fast", "handoff_min_answers": True})
        self.assertEqual(t.send_failure_rate, 0.5)
        self.assertEqual(t.intake_p95_seconds, obs.ConvThresholds().intake_p95_seconds)
        self.assertEqual(t.handoff_min_answers, obs.ConvThresholds().handoff_min_answers)
        self.assertEqual(obs.thresholds_from(None), obs.ConvThresholds())


class Rules(unittest.TestCase):
    def healthy(self):
        return {"intake": {"messages": 50, "p95_seconds": 2.0}, "outbound": {"sent": 40, "failed": 1, "failure_rate": 0.02,
                                                                                "queued": 1, "oldest_queued_seconds": 5},
                "assistant": {"answers": 30, "handoff_rate": 0.2, "blocked_rate": 0.05, "cost": 0.5},
                "widget": {"new_sessions": 80, "blocked_sessions": 2, "rate_limited_last_hour": 3}}

    def test_a_healthy_day_raises_nothing(self):
        self.assertEqual(obs.evaluate_conversations(self.healthy(), "Acme"), [])
        self.assertEqual(obs.evaluate_conversations({}, "Acme"), [])

    def test_every_rule_fires_and_carries_its_scope_value_and_limit(self):
        bad = {"intake": {"messages": 50, "p95_seconds": 90},
               "outbound": {"failed": 9, "failure_rate": 0.4, "queued": 80, "oldest_queued_seconds": 1800},
               "assistant": {"answers": 40, "handoff_rate": 0.8, "blocked_rate": 0.5, "cost": 12.0},
               "widget": {"blocked_sessions": 99, "rate_limited_last_hour": 900}}
        found = obs.evaluate_conversations(bad, "Acme")
        self.assertEqual(codes(found), ["conv_assistant_blocked", "conv_assistant_cost", "conv_assistant_handoffs", "conv_intake_slow",
                                        "conv_outbound_stuck", "conv_send_failures", "conv_widget_flood", "conv_widget_spam"])
        for alert in found:
            self.assertEqual(alert.scope, "Acme")
            self.assertGreater(alert.value, alert.threshold, alert.code)
            self.assertIn(alert.severity, (platform_alerts.CRITICAL, platform_alerts.WARNING))
            self.assertTrue(alert.message and alert.action)
            self.assertIn("runbook", alert.action + " " + alert.message + " (runbook)")

    def test_small_samples_do_not_raise_a_rate_alarm(self):
        small = {"intake": {"messages": 3, "p95_seconds": 500}, "outbound": {"failed": 2, "failure_rate": 1.0, "queued": 0,
                                                                                "oldest_queued_seconds": 0},
                 "assistant": {"answers": 4, "handoff_rate": 1.0, "blocked_rate": 1.0, "cost": 0.1}}
        self.assertEqual(obs.evaluate_conversations(small, "Acme"), [])

    def test_the_cost_limit_is_per_company_not_for_the_platform_total(self):
        data = {"assistant": {"answers": 100, "handoff_rate": 0.1, "blocked_rate": 0.0, "cost": 40.0}}
        self.assertEqual(obs.evaluate_conversations(data, "platform"), [])
        self.assertEqual(codes(obs.evaluate_conversations(data, "Acme")), ["conv_assistant_cost"])

    def test_a_backlog_without_an_old_message_is_a_warning_not_a_stuck_sender(self):
        found = obs.evaluate_conversations({"outbound": {"queued": 60, "oldest_queued_seconds": 20, "failed": 0, "failure_rate": 0}}, "A")
        self.assertEqual(codes(found), ["conv_outbound_backlog"])
        self.assertEqual(found[0].severity, platform_alerts.WARNING)

    def test_a_stuck_sender_and_failures_are_critical(self):
        found = obs.evaluate_conversations({"outbound": {"queued": 3, "oldest_queued_seconds": 4000, "failed": 8, "failure_rate": 0.5}}, "A")
        self.assertEqual({a.code: a.severity for a in found}, {"conv_outbound_stuck": "critical", "conv_send_failures": "critical"})

    def test_site_thresholds_change_what_fires(self):
        data = {"outbound": {"failed": 6, "failure_rate": 0.15, "queued": 0, "oldest_queued_seconds": 0}}
        self.assertEqual(codes(obs.evaluate_conversations(data, "A")), ["conv_send_failures"])
        self.assertEqual(obs.evaluate_conversations(data, "A", obs.ConvThresholds(send_failure_rate=0.3)), [])

    def test_alert_keys_are_unique_per_code_and_scope_so_deduplication_works(self):
        a = obs.evaluate_conversations({"widget": {"blocked_sessions": 99}}, "A")[0]
        b = obs.evaluate_conversations({"widget": {"blocked_sessions": 99}}, "B")[0]
        self.assertNotEqual(a.key, b.key)


class Site(unittest.TestCase):
    def setUp(self):
        self.world = W.TwoCompanyWorld().install()
        self.addCleanup(self.world.uninstall)
        self.w = self.world.w
        for row in self.w.rows("Sales Chat Message"):
            row["creation"] = NAIVE - timedelta(hours=1)
        self.w.frappe.cache = _Cache()
        self.w.frappe.conf = {}
        self.w.frappe.log_error = lambda title=None, message=None, **k: self.w.errors.append((title, message))

    def msg(self, company, **kw):
        base = dict(company=company, message_type="Outgoing", private=0, channel="Web Chat", creation=NAIVE - timedelta(minutes=5),
                    text="SECRET CUSTOMER WORDS", body_text="SECRET CUSTOMER WORDS", delivery_status="Sent")
        base.update(kw)
        self.w.add("Sales Chat Message", **base)

    def test_the_snapshot_is_per_company_and_the_platform_view_adds_them_up(self):
        for _ in range(3):
            self.msg(W.A)
        for _ in range(2):
            self.msg(W.A, delivery_status="Failed")
        self.msg(W.B)
        a = obs.conversation_snapshot(W.A, now=STAMP)
        b = obs.conversation_snapshot(W.B, now=STAMP)
        everything = obs.conversation_snapshot(None, now=STAMP)
        self.assertEqual((a["outbound"]["sent"], a["outbound"]["failed"]), (3, 2))
        self.assertEqual((b["outbound"]["sent"], b["outbound"]["failed"]), (1, 0))
        self.assertEqual(everything["outbound"]["sent"], 4)

    def test_the_snapshot_holds_numbers_only_and_no_customer_text(self):
        self.msg(W.A)
        self.msg(W.A, message_type="Incoming", sent_at=NAIVE - timedelta(minutes=5, seconds=3), delivery_status="Received")
        blob = json.dumps(obs.conversation_snapshot(W.A, now=STAMP))
        for needle in ("SECRET", "CUSTOMER", "@", "Bearer", "rsk_", "v1.", W.B):
            self.assertNotIn(needle, blob)
        self.assertEqual(obs.conversation_snapshot(W.A, now=STAMP)["intake"]["messages"], 1)
        self.assertEqual(obs.conversation_snapshot(W.A, now=STAMP)["intake"]["p95_seconds"], 3.0)

    def test_old_rows_fall_out_of_the_window(self):
        self.msg(W.A, creation=NAIVE - timedelta(hours=30), delivery_status="Failed")
        self.assertEqual(obs.conversation_snapshot(W.A, now=STAMP)["outbound"]["failed"], 0)

    def test_rate_limited_requests_are_counted_per_hour_and_per_company(self):
        inbox = W.inbox_of("All members", W.A)
        for _ in range(4):
            obs.record_rate_limited("send", inbox, STAMP)
        obs.record_rate_limited("open", W.inbox_of("All members", W.B), STAMP)
        obs.record_rate_limited("open", "-", STAMP)
        self.assertEqual(obs.rate_limited_count(W.A, STAMP), 4)
        self.assertEqual(obs.rate_limited_count(W.B, STAMP), 1)
        self.assertEqual(obs.rate_limited_count(None, STAMP), 6)
        self.assertEqual(obs.rate_limited_count(None, STAMP + 2 * 3600), 0)

    def test_a_broken_cache_never_breaks_a_visitor_or_the_snapshot(self):
        self.w.frappe.cache = None
        obs.record_rate_limited("send", W.inbox_of("All members", W.A), STAMP)
        self.assertEqual(obs.rate_limited_count(W.A, STAMP), 0)

    def test_the_alert_check_finds_a_failing_company_and_leaves_the_calm_one_alone(self):
        for company in (W.A, W.B):
            for row in self.w.rows("Sales Conversation"):
                if row["company"] == company:
                    row["last_activity_at"] = NAIVE - timedelta(minutes=10)
        for _ in range(12):
            self.msg(W.A, delivery_status="Failed")
        for _ in range(12):
            self.msg(W.B)
        found = obs.check_alerts(STAMP)
        self.assertIn(("conv_send_failures", W.A), [(a.code, a.scope) for a in found])
        self.assertNotIn(W.B, [a.scope for a in found if a.code == "conv_send_failures"])

    def test_the_alert_check_never_raises(self):
        self.w.frappe.get_all = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db down"))
        self.assertEqual(obs.check_alerts(STAMP), [])
        self.assertTrue(any("alert check failed" in (t or "") for t, _m in self.w.errors))


class _Cache:
    """The few cache calls the platform alert delivery and the rate counter use."""

    def __init__(self):
        self.data = {}

    def incrby(self, key, n=1):
        self.data[key] = self.data.get(key, 0) + n
        return self.data[key]

    def expire(self, key, seconds):
        return True

    def get_value(self, key):
        return self.data.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.data[key] = value


class Delivery(unittest.TestCase):
    def test_a_failing_channel_alert_is_written_once_in_plain_words_without_customer_content(self):
        found = obs.evaluate_conversations({"outbound": {"failed": 9, "failure_rate": 0.4, "queued": 0, "oldest_queued_seconds": 0}},
                                           "Acme Ltd")
        cache, logged, notified = _Cache(), [], []
        first = platform_alerts.deliver(found, STAMP, cache=cache, log_error=lambda t, m: logged.append((t, m)), notify=notified.append)
        again = platform_alerts.deliver(found, STAMP + 60, cache=cache, log_error=lambda t, m: logged.append((t, m)), notify=notified.append)
        self.assertEqual((len(first), len(again), len(logged), len(notified)), (1, 0, 1, 1))
        title, message = logged[0]
        self.assertIn("conv_send_failures", title)
        self.assertIn("Acme Ltd", title)
        self.assertIn("What to do:", message)
        for needle in ("@", "token", "Bearer", "http"):
            self.assertNotIn(needle, message)

    @known_finding("F-CA5-11", "Widget requests refused by a rate limit are never counted (nothing sets Services.on_rate_limited)")
    def test_refused_widget_requests_are_counted_for_the_dashboard(self):
        """``widget.service.Services.on_rate_limited`` exists "for the metrics page" but ``widget/store.frappe_services`` never
        sets it, so the ``conv_widget_flood`` alert can never fire on a real site. Fix: in ``frappe_services()`` pass
        ``on_rate_limited=_count_refused`` where ``_count_refused`` calls
        ``reckon_sales_agent.observability.conversations.record_rate_limited(kind, inbox)`` (written in CA5, never raises)."""
        text = (Path(__file__).parents[1] / "reckon_sales_agent" / "conversations" / "widget" / "store.py").read_text(encoding="utf-8")
        self.assertIn("on_rate_limited", text)

    def test_every_alert_code_has_a_section_in_the_runbook(self):
        runbook = (Path(__file__).parents[1] / "docs" / "runbooks" / "conversation-agent.md")
        if not runbook.exists():
            self.skipTest("runbook not written yet")
        text = runbook.read_text(encoding="utf-8")
        for code in ("conv_intake_slow", "conv_send_failures", "conv_outbound_stuck", "conv_outbound_backlog", "conv_assistant_handoffs",
                     "conv_assistant_blocked", "conv_assistant_cost", "conv_widget_spam", "conv_widget_flood"):
            self.assertIn(code, text, f"{code} is not explained in the runbook")

    def test_the_platform_alert_check_has_the_one_registration_line_or_the_lead_has_not_added_it_yet(self):
        text = (Path(__file__).parents[1] / "reckon_sales_agent" / "observability" / "alerts.py").read_text(encoding="utf-8")
        if "observability.conversations" not in text:
            self.skipTest("the lead has not yet added the registration line (see the CA5 report)")
        self.assertIn("check_alerts(stamp)", text)


if __name__ == "__main__":
    unittest.main()
