"""A picture asked for from a post: working, ready or failed, in plain words (no bench)."""
import unittest

from content_world import ContentWorld

from reckon_sales_agent.content_studio import media_progress as mp
from reckon_sales_agent.contracts.errors import SalesAgentError


class PureTests(unittest.TestCase):
    def test_states(self):
        for s in ("queued", "generating", "quality_check", "uploading", "", "something-new"):
            self.assertEqual(mp.state_of(s), "working", s)
        for s in ("needs_review", "completed", "approved"):
            self.assertEqual(mp.state_of(s), "ready", s)
        for s in ("failed", "cancelled"):
            self.assertEqual(mp.state_of(s), "failed", s)

    def test_ready_without_a_picture_keeps_waiting(self):
        self.assertEqual(mp.view("J", "image", {"status": "needs_review"})["state"], "working")

    def test_ready_shows_the_picture_and_clean_notes(self):
        out = mp.view("J", "image", {"status": "needs_review", "asset": "A1", "revision": 2,
                                     "quality_notes": ["Text is easy to read.", "see https://x.example/y?token=1", "Logo is clear."]})
        self.assertEqual(out["state"], "ready")
        self.assertEqual(out["pictures"], [{"asset": "A1", "revision": 2, "kind": "image", "slide": 0, "approved": False}])
        self.assertTrue(out["needs_approval"])
        done = mp.view("J", "image", {"status": "needs_review", "asset": "A1", "revision": 2}, None, {"A1": "approved"})
        self.assertFalse(done["needs_approval"])
        self.assertEqual(out["notes"], ["Text is easy to read.", "Logo is clear."])

    def test_carousel_lists_every_slide(self):
        slides = [{"asset": "A1", "revision": 1}, {"asset": "A2", "revision": 1}]
        out = mp.view("J", "carousel", {"status": "needs_review"}, slides)
        self.assertEqual([p["asset"] for p in out["pictures"]], ["A1", "A2"])

    def test_failure_is_plain_and_never_carries_a_link(self):
        self.assertEqual(mp.view("J", "image", {"status": "failed", "error": "The model was busy."})["error"], "The model was busy.")
        self.assertEqual(mp.view("J", "image", {"status": "failed", "error": "GET https://a.example?key=1"})["error"],
                         mp.GENERIC_PROBLEM)
        self.assertEqual(mp.view("J", "image", {"status": "failed"})["error"], mp.GENERIC_PROBLEM)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.w = ContentWorld()
        self.addCleanup(self.w.cleanup)
        self.svc, self.d = self.w.svc, self.w.deps
        self.name = self.svc.create_item("acme", "usr@acme", "Eid", variants=[self.w.fb_post()])["name"]
        self.job = self.svc.request_media("acme", "usr@acme", self.name, "image", confirm=True)["job_id"]

    def code(self, fn, *a):
        with self.assertRaises(SalesAgentError) as ctx:
            fn(*a)
        return ctx.exception.code

    def test_working_then_ready(self):
        self.assertEqual(self.svc.get_media_request("acme", "usr@acme", self.name, self.job)["state"], "working")
        self.d.media_requests.outcome = {"status": "needs_review", "asset": "A1", "revision": 1}
        out = self.svc.get_media_request("acme", "usr@acme", self.name, self.job)
        self.assertEqual((out["state"], out["pictures"][0]["asset"]), ("ready", "A1"))

    def test_only_requests_made_from_this_post_can_be_looked_up(self):
        self.assertEqual(self.code(self.svc.get_media_request, "acme", "usr@acme", self.name, "JOB-999"), "content_not_found")

    def test_another_company_cannot_look_it_up(self):
        self.assertEqual(self.code(self.svc.get_media_request, "beta", "usr@beta", self.name, self.job), "content_not_found")


if __name__ == "__main__":
    unittest.main()
