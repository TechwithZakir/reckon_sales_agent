"""Publishing: channel adapter, API guards and the storage rule (no bench)."""
import inspect
import re
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from canva_fakes import ADMIN, MANAGER, NOBODY, USER, FrappeThrow, frappe_stub

from reckon_sales_agent.agents.social import FacebookPage, LinkedInOrganization, SocialError
from reckon_sales_agent.contracts.errors import PermissionDenied, ProviderRejected, ValidationFailed
from reckon_sales_agent.media.publishing.channels import FakeChannel, SocialClientChannel
from reckon_sales_agent.media.publishing.ports import PublishRequest

PKG = Path(__file__).parents[1] / "reckon_sales_agent" / "media" / "publishing"
TOKEN = "EAAB-SECRET-TOKEN-123"


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._b, self.headers, self.content = status, body if body is not None else {}, headers or {}, b"{}"

    def json(self):
        return self._b


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, **kw):
        self.calls.append(("POST", url, kw))
        return self.responses.pop(0)

    def put(self, url, **kw):
        self.calls.append(("PUT", url, kw))
        return self.responses.pop(0)


def req(**kw):
    base = dict(company="acme", caption="Hello", media=b"\x89PNG-bytes", mime_type="image/png")
    base.update(kw)
    return PublishRequest(**base)


class StorageRuleTests(unittest.TestCase):
    def test_publishing_code_never_writes_a_file_or_a_Frappe_File(self):
        for path in PKG.glob("*.py"):
            text = path.read_text("utf-8")
            self.assertNotRegex(text, r'["\']File["\']', path.name)
            self.assertNotRegex(text, r"open\([^)]*['\"][wa]b?['\"]", path.name)
            self.assertNotIn("write_bytes", text, path.name)
            self.assertNotIn("save_file", text, path.name)

    def test_only_the_workspace_manager_touches_scratch_space(self):
        text = (PKG / "service.py").read_text("utf-8")
        self.assertIn("workspaces.release(job)", text)                       # released in a finally block
        self.assertIn("finally:", text)


class AdapterTests(unittest.TestCase):
    def test_linkedin_gets_bytes_and_no_public_url(self):
        session = Session(Resp(200, {"value": {"uploadUrl": "https://up/x", "image": "urn:li:image:1"}}), Resp(200),
                          Resp(201, {}, {"x-restli-id": "urn:li:share:9"}))
        channel = SocialClientChannel("LinkedIn", LinkedInOrganization("123", TOKEN, session=session))
        result = channel.publish(req())
        self.assertEqual(result.external_id, "urn:li:share:9")
        self.assertEqual(session.calls[1][2]["data"], b"\x89PNG-bytes")

    def test_facebook_uploads_the_picture_itself(self):
        session = Session(Resp(200, {"post_id": "1_2"}))
        FacebookPage("PAGE", TOKEN, session=session)
        channel = SocialClientChannel("Facebook Page", FacebookPage("PAGE", TOKEN, session=session))
        self.assertEqual(channel.publish(req()).external_id, "1_2")
        _method, url, kw = session.calls[0]
        self.assertTrue(url.endswith("/PAGE/photos"))
        self.assertEqual(kw["files"]["source"][1], b"\x89PNG-bytes")
        self.assertNotIn("url", kw["data"])

    def test_instagram_is_a_hand_post_and_calls_nothing(self):
        session = Session()
        channel = SocialClientChannel("Instagram", SimpleNamespace(session=session))
        with self.assertRaises(ValidationFailed) as ctx:
            channel.publish(req())
        self.assertEqual(ctx.exception.code, "publish_manual")
        self.assertEqual(session.calls, [])

    def test_platform_error_is_plain_and_hides_links_and_tokens(self):
        session = Session(Resp(400, {"error": {"message": f"Invalid token {TOKEN} see https://graph.facebook.com/x?access_token={TOKEN}"}}))
        channel = SocialClientChannel("Facebook Page", FacebookPage("PAGE", TOKEN, session=session))
        with self.assertRaises(ProviderRejected) as ctx:
            channel.publish(req())
        text = f"{ctx.exception.message_for_user} {ctx.exception.detail}"
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("https://", text)

    def test_network_failures_are_retryable_and_hold_no_detail(self):
        class Boom:
            def post(self, *a, **k):
                raise ConnectionError(f"failed for https://x?access_token={TOKEN}")

        channel = SocialClientChannel("Facebook Page", FacebookPage("PAGE", TOKEN, session=Boom()))
        with self.assertRaises(Exception) as ctx:
            channel.publish(req())
        self.assertEqual(ctx.exception.code, "provider_unavailable")
        self.assertNotIn(TOKEN, f"{ctx.exception.message_for_user} {ctx.exception.detail}")

    def test_missing_bytes_is_refused_before_the_platform(self):
        session = Session()
        channel = SocialClientChannel("LinkedIn", LinkedInOrganization("1", TOKEN, session=session))
        with self.assertRaises(ValidationFailed):
            channel.publish(req(media=None))
        self.assertEqual(session.calls, [])

    def test_fake_channel_records_and_never_calls_out(self):
        fake = FakeChannel()
        self.assertTrue(fake.publish(req()).url.startswith("https://example.invalid/"))
        self.assertEqual(len(fake.posts), 1)
        self.assertTrue(issubclass(SocialError, Exception))


class FakePublishService:
    def __init__(self):
        self.calls = []
        self.fail = None

    def _do(self, name, *args):
        self.calls.append((name, args))
        if self.fail:
            raise self.fail
        return {"name": "mp1", "status": "draft"}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a, **k: self._do(name, *a, *k.values())


@contextmanager
def publish_api(service=None, roles=USER, company="Acme", user="u@example.com"):
    state = {"roles": set(roles)}
    service = service or FakePublishService()
    stubs = frappe_stub(state)
    stubs["frappe"].db = SimpleNamespace(commit=lambda: state.__setitem__("commits", state.get("commits", 0) + 1))
    stubs["frappe"].utils = SimpleNamespace(get_datetime=lambda s: datetime.fromisoformat(s))
    stubs["frappe"].conf = {}
    stubs["frappe"].get_all = lambda *a, **k: []
    with patch.dict(sys.modules, stubs):
        sys.modules.pop("reckon_sales_agent.api_v1_publish", None)
        import reckon_sales_agent.api_v1_publish as mod

        stubs["frappe"].session.user = user
        with patch.object(mod, "default_publish_service", lambda: service), patch.object(mod, "_company", lambda: company):
            yield mod, service, state
    sys.modules.pop("reckon_sales_agent.api_v1_publish", None)


class ApiTests(unittest.TestCase):
    WRITES = ("create_publication", "submit_publication", "publish_now", "schedule_publication", "cancel_publication",
              "retry_publication")
    READS = ("list_channels", "list_publications", "get_publication", "get_publishing_metrics")

    def test_methods_company_and_rate_limits(self):
        with publish_api() as (mod, _, _):
            for name in self.WRITES:
                fn = getattr(mod, name)
                self.assertEqual(fn._whitelist.get("methods"), ["POST"], name)
                self.assertTrue(hasattr(fn, "_rate"), name)
            for name in self.READS:
                self.assertEqual(getattr(mod, name)._whitelist.get("methods"), ["GET"], name)
                self.assertFalse(getattr(mod, name)._whitelist.get("allow_guest"), name)
            for name in self.WRITES + self.READS:
                self.assertFalse({"company", "tenant", "tenant_id", "user", "status_override"}
                                 & set(inspect.signature(getattr(mod, name)).parameters), name)

    def test_plain_users_can_write_drafts_but_not_publish_schedule_cancel_retry_or_see_metrics(self):
        with publish_api(roles=USER) as (mod, svc, _):
            mod.create_publication("A1", 1, "LinkedIn", "Hello", "acc")
            mod.submit_publication("mp1")
            for call in (lambda: mod.publish_now("mp1"), lambda: mod.schedule_publication("mp1", "2030-01-01 10:00"),
                         lambda: mod.cancel_publication("mp1"), lambda: mod.retry_publication("mp1"),
                         lambda: mod.get_publishing_metrics()):
                with self.assertRaises(FrappeThrow):
                    call()
            self.assertEqual([c[0] for c in svc.calls], ["create", "submit"])

    def test_people_without_a_role_do_nothing(self):
        with publish_api(roles=NOBODY) as (mod, svc, _):
            for call in (lambda: mod.list_publications(), lambda: mod.create_publication("A1", 1, "LinkedIn", "x"),
                         lambda: mod.get_publication("mp1")):
                with self.assertRaises(FrappeThrow):
                    call()
            self.assertEqual(svc.calls, [])

    def test_managers_act_and_the_company_comes_from_the_server(self):
        for roles in (MANAGER, ADMIN):
            with publish_api(roles=roles, company="Acme") as (mod, svc, state):
                mod.publish_now("mp1")
                mod.schedule_publication("mp1", "2030-01-01 10:00")
                mod.cancel_publication("mp1")
                mod.retry_publication("mp1", 1)
                self.assertEqual([c[1][0] for c in svc.calls], ["Acme"] * 4)
                self.assertEqual(state["commits"], 4)

    def test_bad_input_is_refused_before_the_service(self):
        with publish_api(roles=MANAGER) as (mod, svc, _):
            for call in (lambda: mod.get_publication("../etc"), lambda: mod.get_publication(""),
                         lambda: mod.create_publication("A1", 0, "LinkedIn", "x"),
                         lambda: mod.create_publication("A1", "x", "LinkedIn", "x"),
                         lambda: mod.list_publications(status="bogus"),
                         lambda: mod.schedule_publication("mp1", "not a date")):
                with self.assertRaises(FrappeThrow):
                    call()
            self.assertEqual(svc.calls, [])

    def test_service_errors_show_only_plain_words(self):
        svc = FakePublishService()
        svc.fail = ValidationFailed("Plain words.", "detail with https://x?token=abc")
        with publish_api(svc, roles=MANAGER) as (mod, _, _):
            with self.assertRaises(FrappeThrow) as ctx:
                mod.publish_now("mp1")
            self.assertIn("Plain words.", str(ctx.exception))
            self.assertNotIn("token", str(ctx.exception))
        svc.fail = PermissionDenied("That post cannot be found.", "mp1 not in Beta")
        with publish_api(svc, roles=MANAGER) as (mod, _, _):
            with self.assertRaises(FrappeThrow) as ctx:
                mod.get_publication("mp1")
            self.assertNotIn("Beta", str(ctx.exception))

    def test_nothing_in_the_module_returns_a_token_or_reads_a_secret(self):
        src = (Path(__file__).parents[1] / "reckon_sales_agent" / "api_v1_publish.py").read_text("utf-8")
        self.assertIsNone(re.search(r"access_token|refresh_token|get_password", src))


if __name__ == "__main__":
    unittest.main()
