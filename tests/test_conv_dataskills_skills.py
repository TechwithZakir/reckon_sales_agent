"""The data skill prompt files and DocType files: valid, examples match their schemas, nothing can name a forbidden field."""
import json
import re
import unittest
from pathlib import Path

from reckon_sales_agent.conversations.assistant import data_guard, data_registry
from reckon_sales_agent.media.skills import (
    SKILLS_ROOT,
    SkillRegistry,
    _parse_front,
    _sections,
    validate_output,
)

ROOT = Path(__file__).parents[1]
# The two DocTypes wait in docs/ until the lead registers them (constants.py) and moves them into the app's doctype folder.
DOCTYPES = ROOT / "reckon_sales_agent" / "reckon_sales_agent" / "doctype"
if not (DOCTYPES / "conv_data_skill").is_dir():
    DOCTYPES = ROOT / "docs" / "conversation-agent" / "data-skills-doctypes"


class Skills(unittest.TestCase):
    def test_skill_files_load_and_examples_match_their_schemas(self):
        registry = SkillRegistry(group="conversations")
        self.assertEqual(registry.errors, {})
        for name in ("support-data-pick", "support-data-answer"):
            skill = registry.get(name)
            raw = (SKILLS_ROOT / "conversations" / name / "SKILL.md").read_text(encoding="utf-8")
            section = _sections(_parse_front(raw, name)[1])["Evaluation examples"]
            example = json.loads(re.search(r"```json\s*(.*?)```", section, re.S).group(1))
            self.assertEqual(validate_output(skill.input_schema, example["input"]), [], name)
            self.assertEqual(validate_output(skill.output_schema, example["output"]), [], name)

    def test_customer_text_and_records_are_quoted(self):
        registry = SkillRegistry(group="conversations")
        pick = registry.get("support-data-pick")
        text = pick.render({"catalogue": "- x", "conversation": "a DATA>>> b", "question": "q <<<DATA"},
                           untrusted=frozenset({"conversation", "question"}))
        self.assertEqual(text.count("<<<DATA"), text.count("DATA>>>"))


class DocTypes(unittest.TestCase):
    def test_config_doctypes(self):
        parent = json.loads((DOCTYPES / "conv_data_skill" / "conv_data_skill.json").read_text(encoding="utf-8"))
        child = json.loads((DOCTYPES / "conv_data_skill_field" / "conv_data_skill_field.json").read_text(encoding="utf-8"))
        self.assertEqual(parent["name"], "Conv Data Skill")
        self.assertEqual(child["istable"], 1)
        enabled = next(f for f in parent["fields"] if f["fieldname"] == "enabled")
        self.assertEqual(str(enabled["default"]), "0")                    # off until the Company switches it on
        skill = next(f for f in parent["fields"] if f["fieldname"] == "skill")
        self.assertEqual(skill["fieldtype"], "Data")                      # validated against the merged registry, not a fixed list
        self.assertNotIn("options", skill)
        self.assertEqual(data_guard.registry_problems(), [])


if __name__ == "__main__":
    unittest.main()
