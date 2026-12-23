"""Supervisor plan building: objective in, ordered plan out (design 4.1). Pure, no bench."""
import sys
import unittest
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).parents[1]))

from reckon_sales_agent.runtime import nodes  # noqa: E402
from reckon_sales_agent.runtime.planner import CampaignObjective, build_plan, plan_stages  # noqa: E402

FULL = {"objective": "Win 5 new distributors in Chattogram", "campaign_id": "CAMP-1", "prospects": ["P1", "P2"],
        "creatives": "image_and_video", "send": True}


def actions(plan):
    return [t["action"] for t in plan]


class PlannerTests(unittest.TestCase):
    def test_full_objective_gives_the_six_stages_in_order(self):
        plan = build_plan(FULL)
        self.assertEqual(actions(plan), ["research_company", "research_company", "generate_draft", "generate_media",
                                         "generate_video", "launch_campaign", "send_approved_message",
                                         "analyze_campaign"])
        self.assertEqual(plan_stages(plan), ["research", "content", "media", "approval", "send", "analytics"])

    def test_the_plan_is_what_the_api_accepts_unchanged(self):
        plan = build_plan(FULL)
        self.assertEqual(nodes.validate_plan([{k: t[k] for k in ("action", "input_data", "requires_review")}
                                              for t in plan]), plan)

    def test_customer_facing_steps_always_wait_for_a_person(self):
        plan = build_plan({**FULL, "launch": True, "send": True})
        gated = {t["action"]: t["requires_review"] for t in plan}
        self.assertTrue(gated["launch_campaign"] and gated["send_approved_message"])
        self.assertTrue(nodes.plan_needs_approval(plan))

    def test_a_caller_cannot_unset_review_on_a_customer_facing_step(self):
        plan = nodes.validate_plan([{"action": "send_approved_message", "input_data": {"campaign": "C"},
                                     "requires_review": False}])
        self.assertTrue(plan[0]["requires_review"])

    def test_no_prospects_means_market_research_first(self):
        plan = build_plan({"objective": "Find buyers for our rice", "campaign_id": "C1", "launch": False})
        self.assertEqual(actions(plan)[:2], ["research_market", "generate_draft"])

    def test_creatives_come_before_the_launch_approval(self):
        plan = actions(build_plan({**FULL, "send": False}))
        self.assertLess(plan.index("generate_media"), plan.index("launch_campaign"))
        self.assertLess(plan.index("generate_draft"), plan.index("generate_media"))

    def test_canva_is_never_a_step(self):
        self.assertFalse([a for a in nodes.ACTIONS if "canva" in a])
        self.assertFalse([t for t in build_plan(FULL) if "canva" in t["action"]])

    def test_video_aspect_falls_back_to_a_video_ratio(self):
        plan = build_plan({**FULL, "creatives": "video", "aspect_ratio": "1.91:1"})
        self.assertEqual(next(t for t in plan if t["action"] == "generate_video")["input_data"]["aspect_ratio"], "9:16")

    def test_launching_needs_a_campaign(self):
        with self.assertRaisesRegex(ValueError, "campaign"):
            build_plan({"objective": "Win buyers", "prospects": ["P1"]})

    def test_research_only_objective_needs_no_campaign(self):
        plan = build_plan({"objective": "Look into two companies", "prospects": ["P1"], "launch": False})
        self.assertEqual(actions(plan), ["research_company"])

    def test_bad_input_is_refused(self):
        with self.assertRaises(ValidationError):
            CampaignObjective(objective="x")  # too short
        with self.assertRaises(ValidationError):
            CampaignObjective(objective="Fine objective", company="Other")  # no company from the browser

    def test_the_plan_stays_within_the_task_limit(self):
        plan = build_plan({**FULL, "prospects": [f"P{i}" for i in range(8)]})
        self.assertLessEqual(len(plan), 20)

    def test_media_input_carries_the_campaign_and_brief(self):
        media = next(t for t in build_plan(FULL) if t["action"] == "generate_media")["input_data"]
        self.assertEqual(media["campaign"], "CAMP-1")
        self.assertEqual(media["brief"], FULL["objective"])


if __name__ == "__main__":
    unittest.main()
