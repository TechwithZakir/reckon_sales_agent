"""Media run log: cost from one price table, token capture from the providers, steps and totals, the finish alert text,
the service writing and announcing, and tenant isolation. Mocks and fixtures only: no paid AI call is ever made."""
import json
import types
import unittest
from types import SimpleNamespace

from media_fakes import FrappeThrow, api
from media_world import World

from reckon_sales_agent.contracts.media import MediaGenerationRequest
from reckon_sales_agent.media import runalert
from reckon_sales_agent.media import runlog as rl
from reckon_sales_agent.media.fake_llm import FakeLLM
from reckon_sales_agent.providers import ai_pricing as pr
from reckon_sales_agent.providers import llm as llm_mod
from reckon_sales_agent.providers import usage_capture as uc
from reckon_sales_agent.providers.usage_capture import CallRecord


def usage(i=1000, o=500, cr=0, cw=0):
    return SimpleNamespace(input_tokens=i, output_tokens=o, cache_read_input_tokens=cr, cache_creation_input_tokens=cw)


class MemRunStore:
    """In-memory ``RunStore`` shared by every recorder of a test; mimics the Frappe one (a carousel includes its slides)."""

    def __init__(self, world=None):
        self.rows: list[dict] = []
        self.totals: dict[str, rl.RunTotals] = {}
        self.world = world

    def add_step(self, company, run_doctype, run_name, user, step):
        step.seq = 1 + sum(1 for r in self.rows if (r["company"], r["doctype"], r["name"]) == (company, run_doctype, run_name))
        self.rows.append({"company": company, "doctype": run_doctype, "name": run_name, "user": user, "step": step})
        return f"{len(self.rows)}"

    def update_step(self, name, **fields):
        step = self.rows[int(name) - 1]["step"]
        for k, v in fields.items():
            setattr(step, k, rl.redact(v) if k == "detail" else v)

    def steps(self, company, run_doctype, run_name):
        names = {run_name}
        if self.world and run_doctype == "Media Generation Job":
            names |= {j for j, row in self.world.repo.jobs.items() if row.get("parent_job") == run_name}
        return [r["step"] for r in self.rows if r["company"] == company and r["doctype"] == run_doctype and r["name"] in names]

    def save_totals(self, run_doctype, run_name, t):
        self.totals[run_name] = t


class EmittingLLM(FakeLLM):
    """A fake model that reports tokens the way ``ClaudeProvider`` does."""
    kind, model, effort, company, feature = "anthropic", "claude-sonnet-5-5", "medium", "acme", "media"

    def complete_json(self, system, user, schema, max_tokens=4000):
        started = 0.0
        try:
            return super().complete_json(system, user, schema, max_tokens)
        finally:
            llm_mod.report_call(self, started, usage(2000, 300))


# --------------------------------------------------------------------------- price table and tokens

class PricingTests(unittest.TestCase):
    def test_cost_is_tokens_times_the_one_price_table(self):
        t = pr.Tokens(input=1_000_000, output=100_000)
        self.assertEqual(pr.cost_usd("claude-sonnet-5-5", t), round(2.0 + 1.0, 6))   # $2 / $10 per million (Anthropic price page, Dec 2026)
        self.assertEqual(pr.cost_usd("claude-haiku-5-5", pr.Tokens(500_000, 200_000)), round(0.05 + 0.1, 6))

    def test_cache_tokens_are_priced_at_their_own_rates(self):
        t = pr.Tokens(input=0, output=0, cache_read=1_000_000, cache_write=1_000_000)
        self.assertEqual(pr.cost_usd("claude-sonnet-5-5", t), round(0.10 + 2.5, 6))

    def test_a_model_without_a_price_is_none_never_zero(self):
        self.assertIsNone(pr.cost_usd("some-new-model", pr.Tokens(10, 10)))

    def test_site_config_prices_replace_and_add_rows_and_bad_rows_are_ignored(self):
        table = pr.price_table({"claude-sonnet-5-5": {"input": 6, "output": 30}, "new": {"input": 1, "output": 2},
                                "bad": {"input": -1, "output": 1}, "worse": "x", "nan": {"input": float("nan"), "output": 1}})
        self.assertEqual(pr.cost_usd("claude-sonnet-5-5", pr.Tokens(1_000_000, 0), table), 6.0)
        self.assertEqual(pr.cost_usd("new", pr.Tokens(1_000_000, 1_000_000), table), 3.0)
        for gone in ("bad", "worse", "nan"):
            self.assertNotIn(gone, table)

    def test_tokens_are_read_from_anthropic_and_openai_shapes_and_odd_values_are_zero(self):
        self.assertEqual(pr.tokens_from_usage(usage(5, 6, 7, 8)), pr.Tokens(5, 6, 7, 8))
        self.assertEqual(pr.tokens_from_usage({"prompt_tokens": 9, "completion_tokens": 4}), pr.Tokens(9, 4, 0, 0))
        self.assertEqual(pr.tokens_from_usage(None), pr.Tokens())
        self.assertEqual(pr.tokens_from_usage({"input_tokens": "x", "output_tokens": -3}), pr.Tokens())

    def test_the_known_live_case_prices_in_the_right_range(self):
        # 609,000 input tokens on the top model: a few dollars, which is why one banner cost so much.
        cost = pr.cost_usd("claude-opus-5-5", pr.Tokens(609_000, 4_000))
        self.assertTrue(2.5 < cost < 4.0, cost)


# --------------------------------------------------------------------------- providers report their usage

class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error = response, error

    def create(self, **kw):
        if self.error:
            raise self.error
        return self.response


def anthropic_client(response=None, error=None):
    return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(response, error)), messages=FakeMessages(response, error))


def reply(text='{"a": 1}', stop="end_turn", u=None):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason=stop, usage=u or usage(1200, 340, 800, 100))


class ProviderUsageTests(unittest.TestCase):
    def test_claude_reports_model_effort_tokens_cache_cost_and_time(self):
        with uc.capture() as seen:
            p = llm_mod.ClaudeProvider("k", model="claude-sonnet-5-5", effort="high", client=anthropic_client(reply()))
            p.company, p.feature = "acme", "media"
            self.assertEqual(p.complete_json("s", "u", {"type": "object"}), {"a": 1})
        (r,) = seen
        self.assertEqual((r.provider, r.model, r.effort, r.feature, r.company), ("anthropic", "claude-sonnet-5-5", "high", "media", "acme"))
        self.assertEqual((r.input_tokens, r.output_tokens, r.cache_read_tokens, r.cache_write_tokens), (1200, 340, 800, 100))
        self.assertEqual(r.cost_usd, pr.cost_usd("claude-sonnet-5-5", pr.Tokens(1200, 340, 800, 100)))
        self.assertTrue(r.ok and r.duration_ms >= 0 and r.ended_at >= r.started_at)

    def test_a_cut_off_or_refused_answer_still_reports_the_tokens_it_used(self):
        with uc.capture() as seen:
            p = llm_mod.ClaudeProvider("k", client=anthropic_client(reply(stop="max_tokens")))
            with self.assertRaises(llm_mod.LLMError):
                p.complete_json("s", "u", {"type": "object"})
        self.assertFalse(seen[0].ok)
        self.assertEqual(seen[0].input_tokens, 1200)
        self.assertIn("cut off", seen[0].error)

    def test_a_usage_limit_error_is_reported_as_blocked_in_plain_words_without_the_raw_text(self):
        import anthropic

        err = anthropic.BadRequestError("x", response=SimpleNamespace(status_code=400, headers={}, request=SimpleNamespace()),
                                        body={"error": {"message": "You have reached your specified API usage limits. You will regain access on 2027-01-01"}})
        err.status_code = 400
        with uc.capture() as seen:
            p = llm_mod.ClaudeProvider("k", client=anthropic_client(error=err))
            with self.assertRaises(llm_mod.LLMError):
                p.complete_json("s", "u", {"type": "object"})
        (r,) = seen
        self.assertTrue(r.blocked and not r.ok)
        self.assertIn("AI is paused", r.error)
        self.assertEqual((r.input_tokens, r.cost_usd), (0, 0.0))

    def test_openai_compatible_reports_tokens(self):
        class Session:
            def post(self, *a, **k):
                return SimpleNamespace(status_code=200, json=lambda: {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                                                                     "usage": {"prompt_tokens": 70, "completion_tokens": 9}})
        with uc.capture() as seen:
            llm_mod.OpenAICompatibleProvider("k", "gpt-x", session=Session()).complete_json("s", "u", {})
        self.assertEqual((seen[0].provider, seen[0].input_tokens, seen[0].output_tokens), ("openai", 70, 9))
        self.assertIsNone(seen[0].cost_usd)             # no price for that model: never shown as free

    def test_a_broken_sink_never_fails_the_call(self):
        def boom(_r):
            raise RuntimeError("x")
        uc.add_sink(boom)
        self.addCleanup(uc.remove_sink, boom)
        p = llm_mod.ClaudeProvider("k", client=anthropic_client(reply()))
        self.assertEqual(p.complete_json("s", "u", {"type": "object"}), {"a": 1})

    def test_a_record_holds_no_prompt_answer_or_key(self):
        fields = set(CallRecord.__dataclass_fields__)
        self.assertTrue(fields.isdisjoint({"prompt", "system", "user", "answer", "text", "api_key", "key", "token"}))


# --------------------------------------------------------------------------- steps, totals, redaction

class StepTests(unittest.TestCase):
    def test_secrets_tokens_and_signed_addresses_are_removed_from_log_text(self):
        dirty = ("Use sk-ant-abcdefghij1234 and AIzaSyA1234567890abcdefghijk, Bearer abcdefghijklmnop, api_key=hunter2, "
                 "https://x.example/f?X-Goog-Signature=abc123&Expires=1 and " + "-----" + "BEGIN PRIVATE KEY-----\nzzz\n-----END PRIVATE KEY-----")
        clean = rl.redact(dirty)
        for secret in ("sk-ant", "AIzaSy", "abcdefghijklmnop", "hunter2", "X-Goog-Signature", "BEGIN"):
            self.assertNotIn(secret, clean)
        self.assertIn("[removed]", clean)

    def test_text_is_cut_and_control_characters_are_dropped(self):
        out = rl.redact("a\x00b\x07c " + "x" * 5000)
        self.assertLessEqual(len(out), rl.MAX_DETAIL)
        self.assertNotRegex(out, r"[\x00-\x08]")

    def test_totals_add_up_from_the_steps(self):
        a = rl.Step(rl.KIND_AI, "Plan", "", rl.DONE, model="claude-sonnet-5-5", effort="medium", input_tokens=1000, output_tokens=200,
                    cost_usd=0.006, started_at=100, ended_at=102)
        b = rl.Step(rl.KIND_AI, "Plan again", "", rl.FAILED, model="claude-haiku-5-5", effort="low", input_tokens=10, output_tokens=0,
                    cost_usd=0.00001, cache_read_tokens=50, started_at=103, ended_at=104)
        c = rl.Step(rl.KIND_IMAGE, "Drew", "", rl.DONE, cost_usd=0.04, started_at=105, ended_at=110)
        d = rl.Step(rl.KIND_RETRY, "Retry", "", rl.INFO, started_at=104, ended_at=104)
        t = rl.totals([a, b, c, d])
        self.assertEqual((t.input_tokens, t.output_tokens, t.cache_tokens, t.ai_calls), (1010, 200, 50, 2))
        self.assertEqual(t.ai_cost, 0.00601)
        self.assertEqual(t.total_cost, round(0.00601 + 0.04, 6))
        self.assertEqual((t.retries, t.failures, t.seconds), (1, 1, 10.0))
        self.assertEqual(t.models, "claude-sonnet-5-5 (medium), claude-haiku-5-5 (low)")

    def test_a_missing_price_is_counted_and_not_hidden(self):
        t = rl.totals([rl.Step(rl.KIND_AI, "x", model="mystery", cost_usd=None)])
        self.assertEqual((t.price_missing, t.ai_cost), (1, 0.0))
        self.assertEqual(rl.money(None), "price not set")

    def test_merge_adds_jobs_together(self):
        one = rl.totals([rl.Step(rl.KIND_AI, "a", model="m", effort="low", input_tokens=5, cost_usd=0.5, started_at=1, ended_at=2)])
        two = rl.totals([rl.Step(rl.KIND_AI, "b", model="m", effort="low", input_tokens=7, cost_usd=0.25, started_at=3, ended_at=9)])
        m = rl.merge([one, two])
        self.assertEqual((m.input_tokens, m.ai_cost, m.models, m.seconds), (12, 0.75, "m (low)", 8.0))

    def test_money_and_time_are_plain(self):
        self.assertEqual((rl.money(0), rl.money(2.5), rl.money(0.0042)), ("$0.00", "$2.50", "$0.0042"))
        self.assertEqual((rl.duration(0.2), rl.duration(45), rl.duration(125)), ("under a second", "45 seconds", "2 min 5 s"))

    def test_an_unknown_kind_or_status_becomes_a_note(self):
        s = rl.Step("weird", "t", status="odd")
        self.assertEqual((s.kind, s.status), (rl.KIND_NOTICE, rl.INFO))


class SinkTests(unittest.TestCase):
    def setUp(self):
        self.store = MemRunStore()
        self.rec = rl.RunRecorder(self.store, "acme", "Media Generation Job", "J1", "u")

    def record(self, **kw):
        return CallRecord(provider="anthropic", model="claude-sonnet-5-5", effort="medium", feature="media", company="acme",
                          input_tokens=100, output_tokens=20, cost_usd=0.001, **kw)

    def test_a_call_inside_a_job_becomes_a_labelled_step_and_updates_the_totals(self):
        with rl.run_scope(self.rec), rl.step_label("Writing the picture description", 2, "Asked again."):
            uc.emit(self.record())
        (row,) = self.store.rows
        self.assertEqual((row["step"].title, row["step"].attempt, row["step"].model), ("Writing the picture description", 2, "claude-sonnet-5-5"))
        self.assertEqual(self.store.totals["J1"].ai_calls, 1)

    def test_a_call_with_no_job_is_dropped_unless_it_is_media_work_with_a_company_recorder(self):
        uc.emit(self.record())
        self.assertEqual(self.store.rows, [])
        rl.set_company_recorder(lambda company: rl.RunRecorder(self.store, company, "", ""))
        self.addCleanup(rl.set_company_recorder, None)
        uc.emit(self.record())
        uc.emit(CallRecord(model="m", feature="outreach", company="acme"))           # not media: never logged here
        self.assertEqual([r["name"] for r in self.store.rows], [""])

    def test_a_call_for_another_company_never_lands_in_this_jobs_log(self):
        with rl.run_scope(self.rec):
            uc.emit(CallRecord(model="m", feature="media", company="beta", input_tokens=9))
        self.assertEqual(self.store.rows, [])

    def test_a_failing_store_never_reaches_the_caller(self):
        class Broken(MemRunStore):
            def add_step(self, *a):
                raise RuntimeError("db down")
        errors = []
        rec = rl.RunRecorder(Broken(), "acme", "Media Generation Job", "J1", on_error=lambda t, e: errors.append(t))
        with rl.run_scope(rec):
            uc.emit(self.record())
            rl.note(rl.KIND_CHECK, "x")
        self.assertEqual(len(errors), 2)

    def test_step_text_with_a_key_is_redacted_before_it_is_stored(self):
        with rl.run_scope(self.rec):
            rl.note(rl.KIND_NOTICE, "Started", "Your words: use sk-ant-secretsecret1234 please")
        self.assertNotIn("sk-ant", self.store.rows[0]["step"].detail)


# --------------------------------------------------------------------------- the skill runner and the service

def req(brief="A sunny shop front for our spring sale", **kw):
    return MediaGenerationRequest(brief=brief, **kw)


class ServiceLogTests(unittest.TestCase):
    def build(self, llm=None):
        self.w = World(llm=llm)
        self.addCleanup(self.w.cleanup)
        self.store = MemRunStore(self.w)
        self.alerts: list[tuple[str, str]] = []
        svc = self.w.service
        svc.runlog_for = lambda company, doctype, name, user: rl.RunRecorder(self.store, company, doctype, name, user)
        svc.notify_finished = lambda doctype, name: self.alerts.append((doctype, name))
        return svc

    def test_a_picture_job_logs_every_step_with_model_tokens_cost_and_tells_the_requester(self):
        svc = self.build(EmittingLLM())
        ref = svc.create_generation("acme", "usr@acme", req())
        self.w.run_queue()
        steps = self.store.steps("acme", "Media Generation Job", ref.job_id)
        titles = [s.title for s in steps]
        for expected in ("Started", "Writing the picture description", "Drew the picture", "Quality checks", "Ready for your review"):
            self.assertIn(expected, titles)
        ai = next(s for s in steps if s.kind == rl.KIND_AI)
        self.assertEqual((ai.model, ai.effort, ai.input_tokens, ai.output_tokens), ("claude-sonnet-5-5", "medium", 2000, 300))
        self.assertAlmostEqual(ai.cost_usd, pr.cost_usd("claude-sonnet-5-5", pr.Tokens(2000, 300)))
        totals = self.store.totals[ref.job_id]
        self.assertGreater(totals.total_cost, totals.ai_cost)               # picture price is on top of the AI price
        self.assertEqual(self.alerts, [("Media Generation Job", ref.job_id)])
        self.assertEqual([s.seq for s in steps], sorted(s.seq for s in steps))

    def test_the_ai_rows_of_the_usage_ledger_get_the_real_tokens(self):
        svc = self.build(EmittingLLM())
        svc.create_generation("acme", "usr@acme", req())
        self.w.run_queue()
        rows = [r for r in self.w.repo.written and self.w.budget.rows("acme", svc._period())]
        self.assertTrue(rows)                                                 # picture budget unchanged: AI rows are metric rows
        metric = [r for r in self.w.budget.metric_rows("acme", svc._period()) if r.category == "llm"]
        self.assertEqual((metric[0].input_tokens, metric[0].output_tokens), (2000, 300))
        self.assertEqual((metric[0].effort, metric[0].row_type), ("medium", "Metric"))
        self.assertEqual(round(sum(r.counted for r in metric), 6), 0.0)      # never counted as picture spend

    def test_an_unusable_answer_is_logged_as_a_failed_step_and_a_retry(self):
        svc = self.build(EmittingLLM(script=["not json", "still not"]))
        ref = svc.create_generation("acme", "usr@acme", req())
        self.w.run_queue()
        steps = self.store.steps("acme", "Media Generation Job", ref.job_id)
        self.assertEqual(sum(1 for s in steps if s.kind == rl.KIND_AI), 2)
        self.assertEqual(sum(1 for s in steps if s.kind == rl.KIND_RETRY), 1)
        self.assertTrue(any(s.status == rl.FAILED and "could not be used" in s.detail for s in steps))
        self.assertEqual(self.store.totals[ref.job_id].retries, 1)

    def test_a_failed_job_says_why_in_plain_words_and_still_announces(self):
        from reckon_sales_agent.contracts.errors import ProviderRejected
        svc = self.build(None)
        ref = svc.create_generation("acme", "usr@acme", req())
        provider = self.w.providers

        def boom(*a, **k):
            raise ProviderRejected("The image service did not accept this request.", "policy", code="provider_policy")
        orig = provider.__call__
        provider.__call__ = lambda entry: types.SimpleNamespace(generate=boom)
        try:
            self.w.queue.clear()
            self.w.queue.append((ref.job_id, "generate"))
            self.w.service.provider_factory = lambda entry: types.SimpleNamespace(generate=boom)
            self.w.run_queue()
        finally:
            provider.__call__ = orig
        self.assertEqual(self.w.repo.jobs[ref.job_id]["status"], "failed")
        steps = self.store.steps("acme", "Media Generation Job", ref.job_id)
        self.assertTrue(any(s.status == rl.FAILED and "did not accept" in s.detail for s in steps))
        self.assertEqual(self.alerts, [("Media Generation Job", ref.job_id)])

    def test_a_carousel_announces_once_when_its_last_slide_ends_and_its_totals_include_the_slides(self):
        svc = self.build(EmittingLLM())
        ref = svc.create_carousel("acme", "usr@acme", req("Spring sale slides for our shop", asset_type="carousel"), 3)
        self.w.run_queue()
        self.assertEqual(self.alerts, [("Media Generation Job", ref.job_id)])
        parent = rl.totals(self.store.steps("acme", "Media Generation Job", ref.job_id))
        slides = [j for j, row in self.w.repo.jobs.items() if row.get("parent_job") == ref.job_id]
        self.assertEqual(len(slides), 3)
        own = sum(rl.totals(self.store.steps("acme", "Media Generation Job", s)).total_cost for s in slides)
        self.assertGreaterEqual(parent.total_cost, own)
        self.assertTrue(any(s.title == "Planning the carousel slides" for s in self.store.steps("acme", "Media Generation Job", ref.job_id)))

    def test_a_cancelled_job_sends_no_alert_and_a_skipped_run_writes_nothing(self):
        svc = self.build(None)
        ref = svc.create_generation("acme", "usr@acme", req())
        svc.cancel_job("acme", "usr@acme", ref.job_id)
        self.w.run_queue()
        self.assertEqual(self.alerts, [])
        before = len(self.store.rows)
        svc.run_generation(ref.job_id)
        self.assertEqual(len(self.store.rows), before)

    def test_each_company_sees_only_its_own_steps(self):
        svc = self.build(EmittingLLM())
        mine = svc.create_generation("acme", "usr@acme", req())
        self.w.run_queue()
        self.assertTrue(self.store.steps("acme", "Media Generation Job", mine.job_id))
        self.assertEqual(self.store.steps("beta", "Media Generation Job", mine.job_id), [])

    def test_the_job_list_carries_the_usage_numbers(self):
        svc = self.build(EmittingLLM())
        ref = svc.create_generation("acme", "usr@acme", req())
        self.w.run_queue()
        self.w.repo.update_job(ref.job_id, ai_input_tokens=2000, ai_output_tokens=300, ai_cost=0.0105, total_run_cost=0.0505,
                               ai_models="claude-sonnet-5-5 (medium)", retry_count=1)
        row = svc.list_jobs("acme", "usr@acme")[0]["usage"]
        self.assertEqual((row["input_tokens"], row["output_tokens"], row["total_cost"], row["retries"]), (2000, 300, 0.0505, 1))


# --------------------------------------------------------------------------- the finish alert text

class AlertTextTests(unittest.TestCase):
    def facts(self, **kw):
        base = dict(outcome="done", kind="image", what="Spring sale", models="claude-sonnet-5-5 (medium)", input_tokens=12345,
                    output_tokens=678, ai_cost=0.0123, total_cost=0.0523, seconds=42, link="https://erp.example/desk/media-generation-job/J1")
        base.update(kw)
        return runalert.AlertFacts(**base)

    def test_a_finished_picture_says_what_model_tokens_cost_and_links_to_the_record(self):
        subject, text, html = runalert.compose(self.facts())
        self.assertIn("ready", subject)
        self.assertIn("$0.0523", subject)
        for expected in ("claude-sonnet-5-5 (medium)", "12,345 in, 678 out", "Cost: $0.0523 (AI $0.0123)", "Time: 42 seconds",
                         "https://erp.example/desk/media-generation-job/J1"):
            self.assertIn(expected, text)
        self.assertIn('href="https://erp.example/desk/media-generation-job/J1"', html)

    def test_a_failure_gives_the_reason_in_plain_words(self):
        _s, text, _h = runalert.compose(self.facts(outcome="failed", reason="The image service did not accept this request."))
        self.assertIn("could not be made", text)
        self.assertIn("Why: The image service did not accept this request.", text)

    def test_a_blocked_job_is_told_apart(self):
        paused = "AI is paused: the AI account has reached its usage limit and comes back on 2027-01-01. Ask your administrator."
        self.assertEqual(runalert.outcome_for("failed", paused), runalert.BLOCKED)
        self.assertEqual(runalert.outcome_for("failed", "The image service did not respond."), runalert.FAILED)
        self.assertEqual(runalert.outcome_for("needs_review"), runalert.DONE)
        subject, text, _h = runalert.compose(self.facts(outcome="blocked", reason=paused))
        self.assertIn("blocked", subject)
        self.assertIn("AI is paused", text)

    def test_words_from_outside_are_escaped_in_the_html(self):
        _s, _t, html = runalert.compose(self.facts(outcome="failed", reason="<script>alert(1)</script>", what="<b>x</b>"))
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b>x</b>", html)

    def test_a_missing_price_says_the_cost_is_a_minimum(self):
        _s, text, _h = runalert.compose(self.facts(price_missing=1))
        self.assertIn("at least this much", text)

    def test_the_company_setting_defaults_to_on_for_records_that_never_saved_it(self):
        for on in (None, "", 1, "1", True):
            self.assertTrue(runalert.flag_on(on))
        for off in (0, "0", False):
            self.assertFalse(runalert.flag_on(off))


# --------------------------------------------------------------------------- API: only the person's own Company

class RunLogApiTests(unittest.TestCase):
    def test_a_job_of_another_company_looks_like_a_job_that_does_not_exist(self):
        with api() as (mod, _s, _state):
            mod._job_company = lambda doctype, name: "beta"
            mod._is_platform_staff = lambda: False
            mod._run_log = lambda company, doctype, name: {"steps": [], "totals": {}}
            with self.assertRaises(FrappeThrow) as ctx:
                mod.get_run_log("J1")
            self.assertIn("cannot be found", ctx.exception.message)
            mod._is_platform_staff = lambda: True                      # platform staff read any Company's log, as on the desk
            seen = []
            mod._run_log = lambda company, doctype, name: seen.append(company) or {"steps": [], "totals": {}}
            mod.get_run_log("J1")
            self.assertEqual(seen, ["beta"])
            mod._job_company = lambda doctype, name: None              # a job that does not exist
            with self.assertRaises(FrappeThrow):
                mod.get_run_log("J9")

    def test_a_job_of_my_company_returns_its_log_and_the_company_comes_from_the_server(self):
        with api() as (mod, _s, _state):
            seen = []
            mod._job_company = lambda doctype, name: mod._company()
            mod._run_log = lambda company, doctype, name: seen.append((company, doctype, name)) or {"steps": [], "totals": {}}
            mod.get_run_log("J1", "video")
            self.assertEqual(seen[0][1:], ("Video Generation Job", "J1"))
            self.assertEqual(seen[0][0], mod._company())
            self.assertEqual(mod.get_run_log._whitelist.get("methods"), ["GET"])
            self.assertNotIn("company", mod.get_run_log.__code__.co_varnames[: mod.get_run_log.__code__.co_argcount])

    def test_a_person_without_media_access_is_refused(self):
        with api(roles=["Guest"]) as (mod, _s, _state):
            mod._job_company = lambda doctype, name: mod._company()
            with self.assertRaises(FrappeThrow):
                mod.get_run_log("J1")


class DocTypeTests(unittest.TestCase):
    ROOT = __import__("pathlib").Path(__file__).parents[1] / "reckon_sales_agent"

    def load(self, folder):
        return json.loads((self.ROOT / "reckon_sales_agent" / "doctype" / folder / f"{folder}.json").read_text(encoding="utf-8"))

    def test_the_run_log_is_company_owned_read_only_and_cannot_be_written_by_users(self):
        from reckon_sales_agent import constants
        doc = self.load("media_run_log")
        self.assertIn("Media Run Log", constants.COMPANY_DOCTYPES)           # tenant permission and company checks apply
        fields = {f["fieldname"]: f for f in doc["fields"]}
        for name in ("company", "kind", "title", "detail", "model", "effort", "input_tokens", "output_tokens", "cache_read_tokens",
                     "cache_write_tokens", "cost_usd", "duration_ms", "started_at", "ended_at", "attempt", "status"):
            self.assertIn(name, fields)
            self.assertEqual(fields[name].get("read_only"), 1, name)
        tenant = [p for p in doc["permissions"] if p["role"].startswith("Reckon Sales Agent")]
        self.assertTrue(tenant)
        self.assertFalse([p for p in tenant if p.get("create") or p.get("write") or p.get("delete")])
        self.assertTrue((self.ROOT / "reckon_sales_agent" / "doctype" / "media_run_log" / "media_run_log.py").is_file())

    def test_both_job_types_carry_the_same_usage_fields_and_a_log_section(self):
        for folder in ("media_generation_job", "video_generation_job"):
            fields = {f["fieldname"]: f for f in self.load(folder)["fields"]}
            for name in ("ai_models", "ai_calls", "ai_input_tokens", "ai_output_tokens", "ai_cache_tokens", "ai_cost", "total_run_cost",
                         "retry_count", "revision_count", "run_started", "run_finished", "run_seconds", "run_log_html"):
                self.assertIn(name, fields, f"{folder}.{name}")
            self.assertEqual(fields["run_log_html"]["fieldtype"], "HTML")

    def test_the_usage_ledger_and_the_media_ledger_gained_the_ai_detail(self):
        ledger = {f["fieldname"] for f in self.load("sales_usage_ledger")["fields"]}
        self.assertTrue({"model", "feature", "input_tokens", "output_tokens", "cache_tokens", "cost_usd"} <= ledger)
        usage = {f["fieldname"] for f in self.load("media_generation_usage")["fields"]}
        self.assertTrue({"effort", "cache_read_tokens", "cache_write_tokens"} <= usage)

    def test_the_company_alert_settings_are_on_by_default_and_open_to_company_admins(self):
        doc = self.load("sales_agent_settings")
        fields = {f["fieldname"]: f for f in doc["fields"]}
        self.assertEqual(str(fields["media_alert_enabled"]["default"]), "1")
        self.assertEqual(str(fields["media_alert_to_requester"]["default"]), "1")
        for name in ("media_alert_enabled", "media_alert_to_requester", "media_alert_recipients"):
            self.assertFalse(fields[name].get("permlevel"), name)             # same level as the digest settings
            self.assertNotEqual(fields[name].get("read_only"), 1)
        self.assertEqual(fields["media_alert_enabled"].get("permlevel", 0), fields["digest_recipients"].get("permlevel", 0))

    def test_every_changed_doctype_has_a_newer_modified_date_so_migrate_applies_it(self):
        for folder in ("media_run_log", "media_generation_job", "video_generation_job", "media_generation_usage", "sales_usage_ledger",
                       "sales_agent_settings"):
            self.assertGreaterEqual(self.load(folder)["modified"][:10], "2026-12-22", folder)

    def test_the_forms_load_the_log_script_and_the_page_scripts_ask_for_it(self):
        hooks = (self.ROOT / "hooks.py").read_text(encoding="utf-8")
        for doctype in ("Media Generation Job", "Video Generation Job", "Media Asset"):
            self.assertIn(f'"{doctype}": "public/js/rsa_run_log.js"', hooks)
        for page in ("media_studio", "video_studio"):
            js = (self.ROOT / "reckon_sales_agent" / "page" / page / f"{page}.js").read_text(encoding="utf-8")
            self.assertIn("rsa_run_log.js", js)
        script = (self.ROOT / "public" / "js" / "rsa_run_log.js").read_text(encoding="utf-8")
        self.assertIn("escape_html", script)
        self.assertNotIn(".html(`${", script.replace("\n", " ").replace("$el.html(`<div class=\"rsa-runlog\">${render(log)}</div>`)", ""))


if __name__ == "__main__":
    unittest.main()
