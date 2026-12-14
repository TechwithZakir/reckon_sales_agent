"""Every image skill ships an evaluation example that is valid against its own schemas (blueprint 7.2)."""

import json
import re
import unittest

from reckon_sales_agent.media.skills import (
    SKILLS_ROOT,
    SkillRegistry,
    _parse_front,
    _sections,
    validate_output,
)

IMAGE_SKILLS = ("image-prompt-engineer", "image-variation", "carousel-planner", "social-resizer", "product-advertiser",
                "campaign-packager", "creative-quality-checker", "brand-compliance-checker", "brand-analyzer",
                "campaign-strategist", "marketing-copywriter")


class SkillExampleTests(unittest.TestCase):
    def test_each_skill_has_an_example_that_matches_its_schemas(self):
        registry = SkillRegistry()
        self.assertEqual(registry.errors, {})
        for name in IMAGE_SKILLS:
            skill = registry.get(name)
            raw = (SKILLS_ROOT / "media" / name / "SKILL.md").read_text(encoding="utf-8")
            body = _parse_front(raw, name)[1]
            section = _sections(body)["Evaluation examples"]
            match = re.search(r"```json\s*(.*?)```", section, re.S)
            self.assertTrue(match, f"{name}: no evaluation example")
            example = json.loads(match.group(1))
            self.assertEqual(validate_output(skill.input_schema, example["input"]), [], f"{name} input")
            self.assertEqual(validate_output(skill.output_schema, example["output"]), [], f"{name} output")

    def test_the_blueprint_skill_folders_for_image_work_exist(self):
        names = set(SkillRegistry().names())
        self.assertTrue({"brand-analyzer", "campaign-strategist", "marketing-copywriter", "product-advertiser",
                         "image-prompt-engineer", "image-variation", "carousel-planner", "creative-quality-checker",
                         "brand-compliance-checker", "social-resizer", "campaign-packager"} <= names)


if __name__ == "__main__":
    unittest.main()
