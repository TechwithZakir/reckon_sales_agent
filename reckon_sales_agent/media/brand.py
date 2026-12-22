"""Brand rules for media (pure; RSA-505). Brand text and reference content are data, never instructions."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

from reckon_sales_agent.media.quality import parse_hex

_ID = re.compile(r"^[A-Za-z0-9_\-]{10,200}$")


class BrandRules(BaseModel):
    colours: list[str] = Field(default_factory=list, max_length=8)
    tone: str = Field(default="", max_length=300)
    do: list[str] = Field(default_factory=list, max_length=20)
    dont: list[str] = Field(default_factory=list, max_length=20)
    banned_claims: list[str] = Field(default_factory=list, max_length=50)
    logo_required: bool = False
    logo_drive_file_id: str = ""

    @field_validator("colours")
    @classmethod
    def _colours(cls, values):
        bad = [v for v in values if parse_hex(v) is None]
        if bad:
            raise ValueError("colours must be hex values like #1A2B3C")
        return values

    @field_validator("logo_drive_file_id")
    @classmethod
    def _logo(cls, value):
        if value and not _ID.match(value):
            raise ValueError("logo reference is not a Drive file id")
        return value


def brand_summary(rules: BrandRules | None) -> str:
    """Short text for prompts. Empty rules give an honest 'no brand rules' line."""
    if rules is None:
        return "No brand rules were provided."
    lines = []
    if rules.colours:
        lines.append("Brand colours: " + ", ".join(rules.colours))
    if rules.tone:
        lines.append("Tone: " + rules.tone)
    if rules.do:
        lines.append("Do: " + "; ".join(rules.do))
    if rules.dont:
        lines.append("Do not: " + "; ".join(rules.dont))
    if rules.banned_claims:
        lines.append("Never claim: " + "; ".join(rules.banned_claims))
    return "\n".join(lines) or "No brand rules were provided."


def banned_claims_in(text: str, rules: BrandRules | None) -> list[str]:
    """Banned claims that appear in ``text`` (case-insensitive, whole-phrase)."""
    if not rules or not text:
        return []
    low = text.casefold()
    return [c for c in rules.banned_claims if c.strip() and c.casefold() in low]

def is_claude_drawn(entry) -> bool:
    """True for the registry entry whose pictures Claude draws as SVG (no image price: its cost is the AI call)."""
    return entry.spec.provider == "anthropic" and entry.spec.model == "claude-svg-designer"


def fake_only_warning(allowed: list[str]) -> str:
    """Plain words when the Company's allowed-services list holds only the test picture maker, else an empty string."""
    if allowed and all(str(p).strip().lower() == "fake" for p in allowed):
        return ("This business allows only the test picture maker, so pictures are blank test images. "
                "Clear the allowed AI services on the Brand screen to use real picture services.")
    return ""
