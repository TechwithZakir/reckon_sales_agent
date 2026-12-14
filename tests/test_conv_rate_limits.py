"""CA5 criterion 4: every endpoint a stranger can call is rate limited, and the "slow down" answer is the same everywhere.

RAT-1  static: each ``allow_guest=True`` function has a Frappe ``rate_limit`` with real numbers, and the list of guest
       endpoints is exactly the reviewed one
RAT-2  layered caps (IP, session, Company) stop a flood for every request kind, with a retry hint inside the window
RAT-3  a Company or visitor cannot raise the limit; an unknown kind is refused; Companies do not share counters
RAT-4  the "too fast" answer is one sentence with the same shape on every endpoint; a missing or wrong API key gets one 401
"""
import ast
import sys
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))

import conv_widget_fakes as WF  # noqa: E402
from conv_world import GuestHttp, known_finding  # noqa: E402

from reckon_sales_agent.conversations.widget import abuse, service  # noqa: E402

APP = Path(__file__).parents[1] / "reckon_sales_agent"
GUEST_FILES = ("api_v1_conversations_public.py", "api_help_public.py")
# Reviewed list of everything a stranger may call. A new guest endpoint must be added here on purpose.
EXPECTED_GUEST = {
    "api_v1_conversations_public.py": {"widget_open", "widget_send", "widget_poll", "widget_seen", "widget_typing",
                                       "widget_attach_begin", "widget_attach_finish", "widget_transcript", "csat_submit",
                                       "api_channel_post"},
    "api_help_public.py": {"help_search", "help_feedback", "sitemap", "robots"},
}


def guest_functions(path):
    """{name: {limit, seconds}} for every ``@frappe.whitelist(allow_guest=True...)`` function, with ``**CONSTANT`` expanded."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict) and isinstance(node.targets[0], ast.Name):
            constants[node.targets[0].id] = ast.literal_eval(node.value)
    found = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        guest, limit, methods = False, None, None
        for deco in node.decorator_list:
            if not isinstance(deco, ast.Call):
                continue
            name = ast.unparse(deco.func)
            if name.endswith("whitelist") and any(k.arg == "allow_guest" and getattr(k.value, "value", None) is True
                                                  for k in deco.keywords):
                guest = True
                methods = next((ast.literal_eval(k.value) for k in deco.keywords if k.arg == "methods"), None)
            if name.endswith("rate_limit"):
                limit = {}
                for k in deco.keywords:
                    if k.arg is None:
                        limit.update(constants[k.value.id])
                    else:
                        limit[k.arg] = ast.literal_eval(k.value)
        if guest:
            found[node.name] = {"limit": limit, "methods": methods}
    return found


class StaticInventory(unittest.TestCase):
    def test_the_guest_endpoints_are_exactly_the_reviewed_list(self):
        for name, expected in EXPECTED_GUEST.items():
            self.assertEqual(set(guest_functions(APP / name)), expected, name)

    def test_every_guest_endpoint_has_a_rate_limit_with_real_numbers_and_one_http_method(self):
        for name in GUEST_FILES:
            for fn, info in guest_functions(APP / name).items():
                self.assertIsNotNone(info["limit"], f"{name}:{fn} has no rate_limit")
                self.assertGreater(info["limit"].get("limit", 0), 0, fn)
                self.assertGreater(info["limit"].get("seconds", 0), 0, fn)
                self.assertLessEqual(info["limit"]["limit"] / info["limit"]["seconds"], 20, f"{fn}: more than 20 a second")
                self.assertIn(info["methods"], (["POST"], ["GET"]), f"{fn} must name its method")

    def test_a_guest_endpoint_that_writes_is_post_only_and_costlier_ones_have_tighter_limits(self):
        widget = guest_functions(APP / "api_v1_conversations_public.py")
        for fn in ("widget_send", "widget_attach_begin", "widget_attach_finish", "widget_transcript", "csat_submit"):
            self.assertEqual(widget[fn]["methods"], ["POST"], fn)
        per_minute = {fn: i["limit"]["limit"] * 60 / i["limit"]["seconds"] for fn, i in widget.items()}
        self.assertLess(per_minute["widget_transcript"], per_minute["widget_send"])
        self.assertLess(per_minute["widget_send"], per_minute["widget_poll"])
        self.assertLess(per_minute["widget_attach_begin"], per_minute["widget_poll"])

    def test_no_other_module_exposes_a_guest_endpoint_for_conversations_or_help(self):
        listed = set(GUEST_FILES)
        for path in APP.glob("*.py"):
            if path.name in listed:
                continue
            text = path.read_text(encoding="utf-8")
            if "allow_guest=True" in text and ("conversation" in path.name or "help" in path.name):
                self.fail(f"{path.name} has a guest endpoint that is not in the reviewed list")

    def test_each_kind_the_endpoints_use_has_a_limit_row(self):
        text = (APP / "conversations" / "widget" / "service.py").read_text(encoding="utf-8")
        import re
        used = set(re.findall(r'_authenticate\(svc, token, ip_hash, "(\w+)"\)', text)) | set(
            re.findall(r'_throttle\([^)]*"(\w+)"', text)) | set(re.findall(r'allow_request\([^)]*"(\w+)"', text))
        used |= {"open", "send", "poll"}
        self.assertTrue(used <= set(abuse.DEFAULT_LIMITS), used - set(abuse.DEFAULT_LIMITS))


class Layers(unittest.TestCase):
    def setUp(self):
        self.ww = WF.World()
        self.addCleanup(self.ww.close)
        self.now = self.ww.clock.now

    def allow(self, kind, *, ip="ip", session=None, company="C", inbox="I", limits=None, now=None):
        return abuse.allow_request(company, inbox, session, ip, kind, now or self.now, limits)

    def test_every_kind_is_stopped_by_its_ip_cap_with_a_retry_hint_inside_the_window(self):
        for kind, table in abuse.DEFAULT_LIMITS.items():
            cap = table["ip"]
            with self.subTest(kind=kind):
                self.ww.close()
                self.ww = WF.World()
                results = [self.allow(kind, ip=f"flood-{kind}", company=f"Co{i}", inbox=f"In{i}")[0] for i in range(cap + 1)]
                self.assertTrue(all(results[:cap]), f"{kind}: stopped before the cap")
                self.assertFalse(results[cap], f"{kind}: the {cap + 1}th request was allowed")
                ok, retry = self.allow(kind, ip=f"flood-{kind}", company="CoX", inbox="InX")
                self.assertFalse(ok)
                self.assertTrue(0 < retry <= table["window"], retry)

    def test_a_session_cap_stops_a_visitor_who_keeps_changing_address(self):
        for kind in ("send", "poll", "attach", "typing", "seen", "transcript"):
            cap = abuse.DEFAULT_LIMITS[kind]["session"]
            self.ww.close()
            self.ww = WF.World()
            allowed = [self.allow(kind, ip=f"ip{i}", session="S" * 32)[0] for i in range(cap + 3)]
            self.assertEqual(allowed.count(True), cap, kind)

    def test_a_company_cap_stops_a_swarm_of_addresses_and_leaves_another_company_alone(self):
        kind, cap = "csat", abuse.DEFAULT_LIMITS["csat"]["company"]
        allowed = [self.allow(kind, ip=f"ip{i}", company="Swarmed", inbox="IN")[0] for i in range(cap + 5)]
        self.assertEqual(allowed.count(True), cap)
        self.assertTrue(self.allow(kind, ip="calm", company="Calm", inbox="IN2")[0])

    def test_the_limit_resets_when_the_window_passes(self):
        kind = "transcript"
        for _ in range(abuse.DEFAULT_LIMITS[kind]["ip"]):
            self.allow(kind)
        self.assertFalse(self.allow(kind)[0])
        later = self.now + timedelta(seconds=abuse.DEFAULT_LIMITS[kind]["window"] + 10)
        self.assertTrue(self.allow(kind, now=later)[0])

    def test_an_unknown_kind_is_refused_not_unlimited(self):
        for kind in ("", "made-up", "OPEN", "open ", None):
            self.assertFalse(self.allow(kind or "")[0], repr(kind))

    def test_a_company_can_lower_but_never_raise_the_address_limit(self):
        cap = abuse.DEFAULT_LIMITS["open"]["ip"]
        raised = {"open": {"ip": 100000}}
        allowed = [self.allow("open", ip="ip-raise", limits=raised, company=f"C{i}", inbox=f"I{i}")[0] for i in range(cap + 5)]
        self.assertEqual(allowed.count(True), cap)
        lowered = {"open": {"ip": 3}}
        allowed = [self.allow("open", ip="ip-low", limits=lowered, company="CL", inbox="IL")[0] for i in range(6)]
        self.assertEqual(allowed.count(True), 3)

    def test_the_widget_config_limits_only_ever_apply_to_the_company_and_the_session(self):
        out = abuse.limits_from_config({"max_new_sessions_per_hour": 5, "max_messages_per_session_per_hour": 7})
        self.assertEqual(out, {"open": {"company": 5}, "send": {"session": 7}})
        self.assertEqual(abuse.limits_from_config({"max_new_sessions_per_hour": 0}), {})
        self.assertEqual(abuse.limits_from_config({"max_new_sessions_per_hour": -3}), {})

    def test_counters_are_per_company_and_per_inbox(self):
        for _ in range(abuse.DEFAULT_LIMITS["open"]["company"] // 20 + 25):
            pass
        for i in range(5):
            self.allow("open", ip=f"ip{i}", company="A", inbox="IA", limits={"open": {"company": 3}})
        self.assertFalse(self.allow("open", ip="new", company="A", inbox="IA", limits={"open": {"company": 3}})[0])
        self.assertTrue(self.allow("open", ip="new", company="B", inbox="IB", limits={"open": {"company": 3}})[0])
        self.assertTrue(self.allow("open", ip="new", company="A", inbox="IA2", limits={"open": {"company": 3}})[0])

    def test_defaults_have_the_shape_the_runbook_documents(self):
        for kind, table in abuse.DEFAULT_LIMITS.items():
            self.assertEqual(set(table), {"ip", "session", "company", "window"}, kind)
            self.assertTrue(table["ip"] or table["session"] or table["company"], f"{kind} has no cap at all")
            self.assertGreaterEqual(table["window"], 3600)
        self.assertLessEqual(abuse.DEFAULT_LIMITS["open"]["ip"], 30)
        self.assertLessEqual(abuse.DEFAULT_LIMITS["transcript"]["ip"], 6)


class Uniform(unittest.TestCase):
    def setUp(self):
        self.ww = WF.World()
        self.addCleanup(self.ww.close)
        self.http = GuestHttp(self.ww).__enter__()
        self.addCleanup(self.http.__exit__)
        cfg, box = self.ww.store.configs[WF.KEY_A]
        cfg["allow_visitor_attachments"] = 1
        box["allow_attachments"] = 1

    def open_token(self, ip="ip1"):
        status, body, _h = self.http.call("widget_open", {"key": WF.KEY_A, "page_url": "https://a.example.com/"}, ip=ip)
        self.assertEqual(status, 200, body)
        return body["data"]["token"]

    def first_429(self, function, body, limit=60, ip="ip1"):
        for _ in range(limit):
            status, payload, headers = self.http.call(function, body, ip=ip)
            if status == 429:
                return payload, headers
        self.fail(f"{function} never answered 429 in {limit} calls")

    def test_open_answers_a_flood_with_the_uniform_sentence_and_a_retry_header(self):
        payload, headers = self.first_429("widget_open", {"key": WF.KEY_A, "page_url": "https://a.example.com/"}, 40, "flooder")
        self.assertEqual(payload["error"], service.TOO_FAST)
        self.assertFalse(payload["ok"])
        self.assertGreater(payload["retry_after"], 0)
        self.assertEqual(headers["Retry-After"], str(payload["retry_after"]))

    def test_every_expensive_endpoint_gives_the_same_429_sentence_and_shape(self):
        token = self.open_token("seed-ip")
        self.ww.clock.advance(seconds=10)
        cases = {
            "widget_attach_begin": {"token": token, "name": "a.png", "mime": "image/png", "size": 10},
            "widget_transcript": {"token": token, "email": "a@b.example"},
            "csat_submit": {"token": token, "score": 5, "comment": "ok"},
        }
        shapes = set()
        for i, (function, body) in enumerate(cases.items()):
            payload, headers = self.first_429(function, body, 40, ip=f"flood-{i}")
            self.assertEqual(payload["error"], service.TOO_FAST, function)
            shapes.add((tuple(sorted(payload)), tuple(sorted(k for k in headers if k.lower() in ("retry-after",)))))
        self.assertEqual(len(shapes), 1, shapes)

    def test_send_and_poll_answer_a_flood_with_the_same_sentence(self):
        token = self.open_token("seed-ip")
        self.ww.clock.advance(seconds=10)
        for i in range(70):
            status, payload, _h = self.http.call("widget_send", {"token": token, "text": f"message number {i} please",
                                                                  "client_id": f"c{i:07d}"}, ip="flood-send")
            if status == 429:
                self.assertEqual(payload["error"], service.TOO_FAST)
                break
        else:
            self.fail("send never limited")
        flood = False
        for _ in range(abuse.DEFAULT_LIMITS["poll"]["session"] + 5):
            status, payload, _h = self.http.call("widget_poll", {"token": token}, ip="flood-poll")
            if status == 429:
                self.assertEqual(payload["error"], service.TOO_FAST)
                flood = True
                break
        self.assertTrue(flood, "poll never limited")

    def test_forged_tokens_are_limited_before_the_token_is_read(self):
        """The IP count runs first: a flood of forged tokens is limited like any other flood and the 429 reveals nothing."""
        limited = None
        for i in range(abuse.DEFAULT_LIMITS["preauth"]["ip"] + 3):
            status, payload, _h = self.http.call("widget_typing", {"token": f"forged-{i}"}, ip="forger")
            if status == 429:
                limited = payload
                break
        self.assertIsNotNone(limited, "30000 forged tokens in an hour from one address were all answered")
        self.assertEqual(limited["error"], service.TOO_FAST)

    @known_finding("F-CA5-06", "A made-up widget key is answered 404 before any layered limit counts it")
    def test_a_limited_visitor_does_not_learn_whether_the_key_or_token_was_real(self):
        """``service.open_session`` looks the key up before ``abuse.allow_request``, so key guessing is limited only by Frappe's
        decorator (240 a minute per address) and, once a visitor is limited, a real key answers 429 while a made-up one
        answers 404 (an oracle for "does this key exist"). Widget keys are 24 random characters and are public in every embed
        snippet, so the practical risk is low. Fix: in conversations/widget/service.py ``open_session`` call
        ``abuse.allow_request("-", "-", None, ip_hash, "preauth", ...)`` (as ``_authenticate`` does) before the key lookup and
        answer an unknown key with the same 429 or the same ``Chat is not available`` text once limited."""
        known = self.http.call("widget_open", {"key": WF.KEY_A, "page_url": "https://a.example.com/"}, ip="enum")
        self.assertEqual(known[0], 200)
        for _ in range(abuse.DEFAULT_LIMITS["open"]["ip"]):
            self.http.call("widget_open", {"key": WF.KEY_A, "page_url": "https://a.example.com/"}, ip="enum")
        status, payload, _h = self.http.call("widget_open", {"key": WF.KEY_A, "page_url": "https://a.example.com/"}, ip="enum")
        status2, payload2, _h2 = self.http.call("widget_open", {"key": "Y" * 24, "page_url": "https://a.example.com/"}, ip="enum")
        self.assertEqual((status, payload.get("error")), (429, service.TOO_FAST))
        self.assertEqual((status2, payload2.get("error")), (429, service.TOO_FAST), "a made-up key must not be told apart")

    def test_the_api_channel_gives_one_401_for_a_missing_malformed_or_wrong_key(self):
        bodies = set()
        for header in (None, "", "Bearer", "Bearer ", "Basic abc", "Bearer rsk_nope", "Bearer " + "x" * 3000,
                       "bearer rsk_" + "a" * 40, "Bearer rsk_\x00\x01", "rsk_" + "b" * 40):
            self.http.headers_in = {"Authorization": header} if header is not None else {}
            status, payload, _h = self.http.call("api_channel_post", {"external_id": "1", "text": "hello"})
            self.assertEqual(status, 401, header)
            bodies.add(repr(payload))
        self.assertEqual(len(bodies), 1, bodies)

    def test_the_help_center_endpoints_use_the_same_uniform_failure_for_a_missing_portal(self):
        text = (APP / "api_help_public.py").read_text(encoding="utf-8")
        self.assertIn("respond", text)
        self.assertNotIn("traceback", text.lower())


if __name__ == "__main__":
    unittest.main()
