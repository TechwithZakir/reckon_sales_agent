"""Alert rules (design 16): every rule fires over its threshold, stays quiet under it, and never leaks content."""
import json
import unittest

from reckon_sales_agent.observability.alerts import (
    Alert,
    Thresholds,
    deliver,
    evaluate,
    thresholds_from,
)
from reckon_sales_agent.observability.metrics import OpsSnapshot, Section


def snap(company=None, **sections):
    s = OpsSnapshot(generated_at=1000.0, company=company)
    for name, data in sections.items():
        s.sections[name] = Section(name, True, "company" if company else "platform", data)
    return s


def codes(alerts):
    return {a.code for a in alerts}


class RuleTests(unittest.TestCase):
    def test_a_quiet_system_raises_nothing(self):
        quiet = snap(queue={"depth": 1, "oldest_age_seconds": 5, "failed_jobs": 0},
                     database={"database_errors_last_hour": 0, "worker_failures_last_hour": 0},
                     runtime={"stale_running": 0, "failure_rate": 0.0, "total": 3},
                     media={"provider_errors": {"429": 0}, "fallback_rate": 0.0, "provider_calls": 5, "orphaned_temp_files": 0},
                     drive={"revoked_connections": 0, "upload_failures": 0, "upload_failure_rate": 0.0, "cleanup_failures": 0},
                     publishing={"scheduled_overdue": 0, "failed_last_24h": 0},
                     release={"manifest": True, "smoke_status": "passed"})
        self.assertEqual(evaluate(quiet, cost_today=1.0), [])

    def test_each_rule_fires_over_its_threshold(self):
        t = Thresholds()
        cases = {
            "queue_age": snap(queue={"oldest_age_seconds": t.queue_age_seconds + 1}),
            "queue_depth": snap(queue={"depth": t.queue_depth + 1}),
            "worker_failed_jobs": snap(queue={"failed_jobs": t.failed_jobs + 1}),
            "database_errors": snap(database={"database_errors_last_hour": t.database_errors_per_hour}),
            "worker_failures": snap(database={"worker_failures_last_hour": t.worker_failures_per_hour}),
            "stuck_runs": snap(runtime={"stale_running": 1}),
            "run_failure_rate": snap(runtime={"failure_rate": 0.9, "total": 10}),
            "provider_errors": snap(media={"provider_errors": {"429": 30}}),
            "fallback_rate": snap(media={"fallback_rate": 0.9, "provider_calls": 20}),
            "orphaned_temp_files": snap(media={"orphaned_temp_files": 99}),
            "drive_revoked": snap(drive={"revoked_connections": 1}),
            "drive_upload_failures": snap(drive={"upload_failures": 5, "upload_failure_rate": 0.5}),
            "cleanup_failures": snap(drive={"cleanup_failures": 2}),
            "publish_overdue": snap(publishing={"scheduled_overdue": 1}),
            "publish_failures": snap(publishing={"failed_last_24h": 9}),
            "release_smoke": snap(release={"manifest": True, "smoke_status": "failed"}),
        }
        for code, snapshot in cases.items():
            self.assertIn(code, codes(evaluate(snapshot)), code)

    def test_cost_spike_needs_the_media_section_and_a_cost(self):
        s = snap(media={"provider_errors": {}})
        self.assertIn("cost_spike", codes(evaluate(s, cost_today=500.0)))
        self.assertNotIn("cost_spike", codes(evaluate(s, cost_today=1.0)))
        self.assertNotIn("cost_spike", codes(evaluate(s, cost_today=None)))

    def test_small_samples_do_not_cry_wolf(self):
        self.assertEqual(evaluate(snap(runtime={"failure_rate": 1.0, "total": 2})), [])
        self.assertEqual(evaluate(snap(media={"fallback_rate": 1.0, "provider_calls": 2})), [])
        self.assertEqual(evaluate(snap(drive={"upload_failures": 1, "upload_failure_rate": 1.0})), [])

    def test_a_company_alert_is_scoped_to_that_company(self):
        alerts = evaluate(snap("Acme", drive={"revoked_connections": 1}))
        self.assertEqual({a.scope for a in alerts}, {"Acme"})
        self.assertEqual(alerts[0].severity, "critical")

    def test_texts_are_plain_and_have_an_action(self):
        everything = snap(queue={"oldest_age_seconds": 9999, "depth": 999, "failed_jobs": 99},
                          database={"database_errors_last_hour": 9, "worker_failures_last_hour": 99},
                          runtime={"stale_running": 2, "failure_rate": 0.9, "total": 20},
                          media={"provider_errors": {"429": 99}, "fallback_rate": 0.9, "provider_calls": 99, "orphaned_temp_files": 99},
                          drive={"revoked_connections": 2, "upload_failures": 9, "upload_failure_rate": 0.9, "cleanup_failures": 3},
                          publishing={"scheduled_overdue": 2, "failed_last_24h": 9},
                          release={"manifest": True, "smoke_status": "failed"})
        for alert in evaluate(everything, cost_today=999.0):
            self.assertTrue(alert.message.endswith(".") and alert.action, alert.code)
            self.assertNotRegex(alert.message + alert.action, r"Traceback|Exception|ya29|token|\bHTTP \d{3}|\b[45]\d\d\b error")

    def test_thresholds_can_be_overridden_by_site_config_and_junk_is_ignored(self):
        t = thresholds_from({"queue_age_seconds": 60, "queue_depth": "many", "nonsense": 1, "release_smoke_bad": True})
        self.assertEqual(t.queue_age_seconds, 60)
        self.assertEqual(t.queue_depth, Thresholds().queue_depth)
        self.assertIn("queue_age", codes(evaluate(snap(queue={"oldest_age_seconds": 120}), t)))


class FakeCache:
    def __init__(self):
        self.store = {}

    def get_value(self, key):
        return self.store.get(key)

    def set_value(self, key, value, expires_in_sec=None):
        self.store[key] = value


class DeliveryTests(unittest.TestCase):
    def test_an_alert_is_written_once_per_window_then_again_for_a_new_scope(self):
        logged, notified, cache = [], [], FakeCache()
        a = Alert("queue_age", "critical", "Background work waited.", "Check workers.")
        first = deliver([a, a], cache=cache, log_error=lambda t, m: logged.append((t, m)), notify=notified.append)
        self.assertEqual(len(first), 1)
        self.assertEqual(len(logged), 1)
        self.assertEqual(len(notified), 1)
        self.assertEqual(deliver([a], cache=cache, log_error=lambda t, m: logged.append((t, m)), notify=notified.append), [])
        other = Alert("queue_age", "critical", "x.", "y.", scope="Acme")
        self.assertEqual(len(deliver([other], cache=cache, log_error=lambda t, m: None, notify=lambda a: None)), 1)

    def test_the_error_log_entry_has_no_customer_content(self):
        logged = []
        deliver([Alert("drive_revoked", "critical", "1 Google Drive connection(s) need to be connected again.", "Reconnect.", "Acme", 1, 1)],
                cache=FakeCache(), log_error=lambda t, m: logged.append(json.dumps([t, m])), notify=lambda a: None)
        self.assertNotRegex(logged[0], r"ya29|token|@")

    def test_check_never_raises_even_without_a_site(self):
        from reckon_sales_agent.observability import alerts

        self.assertEqual(alerts.check(), [])


if __name__ == "__main__":
    unittest.main()
