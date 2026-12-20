"""Webhook endpoints (design 14.2) with a stubbed Frappe: mapping to a job, idempotency, safe errors, no secrets logged."""
import json
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.webhooks import verify as wv  # noqa: E402

SECRET = "whsec_media_value"
NOW = 1_800_000_000


class Store:
    def __init__(self):
        self.seen = set()

    def first_time(self, key, ttl):
        if key in self.seen:
            return False
        self.seen.add(key)
        return True

    def forget(self, key):
        self.seen.discard(key)


@contextmanager
def endpoint(jobs=None, secret=SECRET, fail_enqueue=False):
    frappe = ModuleType("frappe")
    frappe.whitelist = lambda *a, **k: (lambda fn: setattr(fn, "_whitelist", k) or fn)
    frappe.local = SimpleNamespace(response={}, site="test.local")
    frappe.session = SimpleNamespace(user="Administrator")  # a queued job runs as the system user, never Guest
    logs = []
    frappe.logger = lambda name: SimpleNamespace(info=lambda *a: logs.append(a[0] % a[1:]))
    rl = ModuleType("frappe.rate_limiter")

    def rate_limit(limit, seconds):
        return lambda fn: setattr(fn, "_rate", (limit, seconds)) or fn

    rl.rate_limiter = None
    rl.rate_limit = rate_limit
    frappe.rate_limiter = rl
    with patch.dict(sys.modules, {"frappe": frappe, "frappe.rate_limiter": rl}):
        sys.modules.pop("reckon_sales_agent.api_v1_webhooks", None)
        import reckon_sales_agent.api_v1_webhooks as mod

        state = SimpleNamespace(body=b"", header=None, length=None, queued=[], logs=logs, store=Store())

        def enqueue(*args):
            if fail_enqueue:
                raise RuntimeError("queue down")
            state.queued.append(args)

        with patch.object(mod, "_raw_body", lambda: state.body[: wv.DEFAULT_MAX_BYTES + 1]), \
                patch.object(mod, "_declared_length", lambda: state.length), \
                patch.object(mod, "_signature_header", lambda: state.header), \
                patch.object(mod, "_secrets", lambda provider: [secret]), \
                patch.object(mod, "_store", lambda: state.store), \
                patch.object(mod, "_find_company", lambda doctype, name: (jobs or {}).get(name)), \
                patch.object(mod, "_enqueue", enqueue):
            state.response = frappe.local.response
            yield mod, state
    sys.modules.pop("reckon_sales_agent.api_v1_webhooks", None)


def event(**over):
    base = {"event_id": "evt_1", "type": "job.completed", "job_id": "JOB-1", "occurred_at": "2026-12-13T10:00:00Z"}
    base.update(over)
    return json.dumps(base).encode()


def send(state, mod, body, secret=SECRET, ts=None, provider="media"):
    state.body = body
    state.header = wv.header_value(secret, body, ts if ts is not None else __import__("time").time())
    return mod.receive(provider)


class ReceiveTests(unittest.TestCase):
    def test_a_good_event_is_mapped_to_its_company_and_queued_once(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, st):
            out = send(st, mod, event())
            self.assertEqual(out, {"status": "accepted"})
            self.assertEqual(st.response["http_status_code"], 200)
            self.assertEqual(st.queued, [("media", "JOB-1", "job.completed", "evt_1", "Acme")])

    def test_the_company_comes_from_the_job_never_from_the_sender(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, st):
            out = send(st, mod, event(tenant_id="Other_Co"))
            self.assertEqual(out["status"], "ignored")
            self.assertEqual(st.queued, [])

    def test_a_repeated_event_id_is_a_duplicate_and_does_nothing(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, st):
            send(st, mod, event())
            second = send(st, mod, event(occurred_at="2026-12-13T10:00:01Z"))  # different bytes, same event_id
            self.assertEqual(second["status"], "duplicate")
            self.assertEqual(len(st.queued), 1)

    def test_an_exact_replay_is_refused_with_409(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, st):
            body = event()
            now = __import__("time").time()
            send(st, mod, body, ts=now)
            out = mod.receive("media")  # same header again
            self.assertEqual(st.response["http_status_code"], 409)
            self.assertEqual(out["status"], "rejected")
            self.assertEqual(len(st.queued), 1)

    def test_bad_signature_stale_timestamp_and_oversize_are_refused_before_anything_is_read(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, st):
            out = send(st, mod, event(), secret="wrong")
            self.assertEqual(st.response["http_status_code"], 401)
            self.assertEqual(out["status"], "rejected")
            send(st, mod, event(event_id="evt_2"), ts=NOW)  # 2027 vs now: stale
            self.assertEqual(st.response["http_status_code"], 401)
            st.length = wv.DEFAULT_MAX_BYTES + 1
            send(st, mod, event(event_id="evt_3"))
            self.assertEqual(st.response["http_status_code"], 413)
            self.assertEqual(st.queued, [])

    def test_a_body_without_a_length_header_is_still_capped(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, st):
            send(st, mod, b"x" * (wv.DEFAULT_MAX_BYTES + 500))
            self.assertEqual(st.response["http_status_code"], 413)

    def test_an_unconfigured_provider_is_off_and_an_unknown_one_is_404(self):
        with endpoint({"JOB-1": "Acme"}, secret="") as (mod, st):
            send(st, mod, event(), secret="x")
            self.assertEqual(st.response["http_status_code"], 503)
        with endpoint() as (mod, st):
            self.assertEqual(mod.receive("../../etc")["status"], "unknown")
            self.assertEqual(st.response["http_status_code"], 404)

    def test_an_unknown_job_is_acknowledged_so_the_sender_stops_retrying(self):
        with endpoint({}) as (mod, st):
            self.assertEqual(send(st, mod, event())["status"], "ignored")
            self.assertEqual(st.response["http_status_code"], 200)

    def test_a_queue_failure_lets_the_sender_retry_and_forgets_the_event(self):
        with endpoint({"JOB-1": "Acme"}, fail_enqueue=True) as (mod, st):
            self.assertEqual(send(st, mod, event())["status"], "try_again")
            self.assertEqual(st.response["http_status_code"], 503)
            self.assertNotIn("rsa_wh_event:media:evt_1", st.store.seen)

    def test_nothing_secret_is_logged_or_returned(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, st):
            bad = send(st, mod, event(), secret="wrong")
            send(st, mod, event(event_id="evt_9"))
            blob = json.dumps(bad) + " ".join(st.logs)
            self.assertNotIn(SECRET, blob)
            self.assertNotIn("wrong", blob)
            self.assertNotIn(st.header, blob)

    def test_the_endpoints_are_guest_post_only_and_rate_limited(self):
        with endpoint() as (mod, _):
            for name in ("media_event", "video_event", "canva_event"):
                fn = getattr(mod, name)
                self.assertEqual(fn._whitelist, {"allow_guest": True, "methods": ["POST"]})
                self.assertTrue(fn._rate[0] >= 100)


class WorkerTests(unittest.TestCase):
    def test_the_worker_rechecks_the_company_and_ignores_a_moved_job(self):
        with endpoint({"JOB-1": "Acme"}) as (mod, _):
            self.assertEqual(mod.process_event("media", "JOB-1", "t", "e", "Other"), "ignored")
            self.assertEqual(mod.process_event("canva", "JOB-1", "t", "e", "Acme"), "acknowledged")


if __name__ == "__main__":
    unittest.main()
