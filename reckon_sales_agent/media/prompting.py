"""Turn a brief into the image prompt (pure; the optional LLM is a port). Skill text is rendered with untrusted values
quoted. Without an LLM the prompt is built deterministically, so sandbox smoke runs and tests need no model call.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from reckon_sales_agent.media.brand import BrandRules, brand_summary
from reckon_sales_agent.media.llm_skills import PromptOut, SkillRunner
from reckon_sales_agent.media.skills import SkillError, SkillRegistry

CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
MAX_PROMPT = 3500


class JsonLLM(Protocol):
    def complete_json(self, system: str, user: str, schema: dict, max_tokens: int = 4000) -> dict: ...


@dataclass(frozen=True)
class EngineeredPrompt:
    prompt: str
    text_in_image: str
    skill_pin: str
    used_llm: bool
    note: str = ""


def clean(text: str, limit: int = 4000) -> str:
    return CONTROL.sub(" ", text or "").strip()[:limit]


def deterministic_prompt(brief: str, rules: BrandRules | None, aspect_ratio: str, language: str, references: int) -> str:
    parts = [clean(brief, 1500)]
    if rules and rules.colours:
        parts.append("Colour palette: " + ", ".join(rules.colours) + ".")
    if rules and rules.tone:
        parts.append("Mood: " + clean(rules.tone, 200))
    if rules and rules.dont:
        parts.append("Avoid: " + "; ".join(clean(x, 80) for x in rules.dont[:5]) + ".")
    if references:
        parts.append("Keep the look of the supplied reference images.")
    parts.append(f"Compose for a {aspect_ratio} picture. Clean, professional marketing image. "
                 + ("Any words in the picture must be in Bangla and very short." if language == "Bangla"
                    else "Do not add small unreadable text."))
    return " ".join(parts)[:MAX_PROMPT]


def engineer_prompt(skills: SkillRegistry, brief: str, rules: BrandRules | None, language: str, aspect_ratio: str,
                    references: int, llm: JsonLLM | None = None, runner: SkillRunner | None = None) -> EngineeredPrompt:
    """The image prompt. With a model: the skill is rendered with the brief and brand as quoted data, the answer is
    validated (one retry), and on any failure the deterministic prompt is used with a plain ``note``."""
    fallback = deterministic_prompt(brief, rules, aspect_ratio, language, references)
    runner = runner or SkillRunner(skills, llm)
    values = {"brief": clean(brief), "brand_summary": brand_summary(rules), "language": language,
              "aspect_ratio": aspect_ratio, "reference_count": str(references)}
    run = runner.run("image-prompt-engineer", values, frozenset({"brief", "brand_summary"}), PromptOut, language, 1500)
    if run.data is None:
        return EngineeredPrompt(fallback, "", run.skill_pin, False, run.note)
    return EngineeredPrompt(clean(run.data.prompt, MAX_PROMPT), clean(run.data.text_in_image, 120), run.skill_pin, True)


__all__ = ["EngineeredPrompt", "engineer_prompt", "deterministic_prompt", "clean", "SkillError"]
