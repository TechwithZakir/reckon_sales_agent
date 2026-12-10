"""Canva sign-in callback: where the person lands, plain error flags, no Company from the browser (no bench)."""
import unittest
from urllib.parse import parse_qs, unquote, urlparse

from canva_fakes import MANAGER, NOBODY, USER, FakeCanvaService, canva_api

from reckon_sales_agent.contracts import ProviderUnavailable


def landing(response):
    assert response.status == 302
    url = urlparse(response.headers["Location"])
    return url.path, {k: v[0] for k, v in parse_qs(url.query).items()}


class CallbackTests(unittest.TestCase):
    def test_a_good_sign_in_lands_on_media_studio_with_the_connected_flag(self):
        with canva_api(roles=MANAGER) as (mod, svc, state):
            path, query = landing(mod.oauth_callback(code="c1", state="good-state"))
            self.assertEqual((path, query), ("/desk/media-studio", {"canva": "connected"}))
            self.assertEqual(svc.finished, [("good-state", "c1")])
            self.assertEqual(state.get("commits"), 1)

    def test_a_bad_state_comes_back_as_a_plain_error_flag(self):
        with canva_api(roles=MANAGER) as (mod, svc, state):
            path, query = landing(mod.oauth_callback(code="c1", state="forged"))
            self.assertEqual(path, "/desk/media-studio")
            self.assertEqual(query["canva_error"], "The sign-in took too long. Please start again.")
            self.assertEqual(svc.finished, [])
            self.assertEqual(state.get("rollbacks"), 1)

    def test_canva_saying_no_or_missing_code_is_a_plain_error(self):
        with canva_api(roles=MANAGER) as (mod, svc, _):
            for kwargs in ({"error": "access_denied", "state": "s"}, {"state": "s"}, {"code": "c"}):
                _, query = landing(mod.oauth_callback(**kwargs))
                self.assertEqual(query["canva_error"], "Canva was not connected.")
            self.assertEqual(svc.calls, [])

    def test_only_managers_can_finish_a_connection(self):
        for roles in (USER, NOBODY):
            with canva_api(roles=roles) as (mod, svc, _):
                _, query = landing(mod.oauth_callback(code="c", state="good-state"))
                self.assertEqual(query["canva_error"], "You cannot connect Canva.")
                self.assertEqual(svc.calls, [])

    def test_a_company_in_the_request_is_ignored(self):
        with canva_api(roles=MANAGER) as (mod, svc, _):
            mod.oauth_callback(code="c", state="good-state", company="Other", tenant="Other")
            self.assertEqual(svc.finished, [("good-state", "c")])

    def test_unexpected_failures_give_plain_words_and_no_details(self):
        svc = FakeCanvaService()
        svc.fail = ProviderUnavailable("Canva is busy. Try again in a minute.", detail="trace secret")
        with canva_api(svc, roles=MANAGER) as (mod, _, _):
            _, query = landing(mod.oauth_callback(code="c", state="good-state"))
            self.assertEqual(query["canva_error"], "Canva is busy. Try again in a minute.")
            self.assertNotIn("secret", unquote(query["canva_error"]))

    def test_error_text_is_cut_to_a_short_length(self):
        svc = FakeCanvaService()
        svc.fail = ProviderUnavailable("x" * 500)
        with canva_api(svc, roles=MANAGER) as (mod, _, _):
            _, query = landing(mod.oauth_callback(code="c", state="good-state"))
            self.assertLessEqual(len(query["canva_error"]), 200)


if __name__ == "__main__":
    unittest.main()
