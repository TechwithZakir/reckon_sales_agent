"""Carousel planning (pure; RSA-507). The plan is a list of slides, each with words and a picture brief, shown to the
person and priced before any picture is generated. With no LLM the plan is built deterministically from the brief.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.brand import BrandRules, brand_summary
from reckon_sales_agent.media.llm_skills import CarouselOut, SkillRunner, check_carousel_language
from reckon_sales_agent.media.prompting import JsonLLM, clean
from reckon_sales_agent.media.skills import SkillRegistry

DEFAULT_SLIDES, MIN_SLIDES, MAX_SLIDES = 5, 2, 10


@dataclass(frozen=True)
class Slide:
    number: int
    title: str
    body: str
    image_brief: str

    def as_dict(self) -> dict:
        return {"number": self.number, "title": self.title, "body": self.body, "image_brief": self.image_brief}


@dataclass
class CarouselPlan:
    slides: list[Slide] = field(default_factory=list)
    skill_pin: str = ""
    used_llm: bool = False
    note: str = ""


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?।])\s+|\n+", text) if len(s.strip()) > 2]


def deterministic_plan(brief: str, slide_count: int) -> list[Slide]:
    points = _sentences(clean(brief, 2000)) or [clean(brief, 200)]
    slides: list[Slide] = []
    for n in range(1, slide_count + 1):
        if n == 1:
            title, body = points[0][:80], ""
        elif n == slide_count:
            title, body = "Take the next step", "Get in touch to learn more."
        else:
            point = points[(n - 1) % len(points)]
            title, body = f"Point {n - 1}", point[:200]
        slides.append(Slide(n, title, body, f"{title}. {body or points[0]}"[:600]))
    return slides


def plan_carousel(skills: SkillRegistry, brief: str, language: str, rules: BrandRules | None,
                  slide_count: int = DEFAULT_SLIDES, llm: JsonLLM | None = None,
                  runner: SkillRunner | None = None) -> CarouselPlan:
    """Slide-by-slide words and picture briefs in English or Bangla. The model's plan is accepted only when it has
    exactly ``slide_count`` slides written in the chosen language; otherwise the deterministic plan is used, with a
    plain ``note`` saying so."""
    if not MIN_SLIDES <= slide_count <= MAX_SLIDES:
        raise ValidationFailed(f"A carousel needs between {MIN_SLIDES} and {MAX_SLIDES} slides.", "slide count")
    runner = runner or SkillRunner(skills, llm)
    values = {"brief": clean(brief), "slide_count": str(slide_count), "language": language,
              "brand_summary": brand_summary(rules)}
    run = runner.run("carousel-planner", values, frozenset({"brief", "brand_summary"}), CarouselOut, language, 2500,
                     lambda parsed: check_carousel_language(parsed, language, slide_count))
    if run.data is None:
        return CarouselPlan(deterministic_plan(brief, slide_count), run.skill_pin, False, run.note)
    slides = [Slide(i, clean(s.title, 80), clean(s.body, 200), clean(s.image_brief, 600))
              for i, s in enumerate(run.data.slides, start=1)]
    return CarouselPlan(slides, run.skill_pin, True)
