"""Language of a customer message: Bangla, English or Banglish (Bangla written in Latin letters). Owner: CA4. Pure.

A script check first (the share of Bengali letters), then a small word list for Banglish. The answer language follows
the customer; Banglish is answered in the language the Company chose (``Conv Assistant Settings.banglish_reply``).
"""

from __future__ import annotations

import re

from reckon_sales_agent.conversations.helpcenter.search import BENGALI, normalise

LATIN = re.compile(r"[A-Za-z]")
# Romanised Bangla words that are not English words. Two or more in one message make it Banglish.
BANGLISH_WORDS = frozenset(
    "ami amar amader apni apnar apnader kemon kemone koto daam dam taka tk kobe keno kothay kothai achhe ache nai nei hobe "
    "hobe hoy korbo korte korun chai chaichi lagbe pabo paben pathan pathaben bhai vai apu bolen bolun balen jante jaante "
    "kichu kichhu onek kintu ebong tai shob sob dhonnobad dhanyabad shuvo subho ekhon akhon pore porer dekhen dekhun dite "
    "dibo dilam nilam peyechi paini pai pelam order-er jonno jonyo sathe shathe kothaye ekta duto tinti bikri dokan".split()
)


def script_share(text: str) -> float:
    """Share of letters that are Bengali (0 to 1)."""
    bengali = len(BENGALI.findall(text or ""))
    latin = len(LATIN.findall(text or ""))
    total = bengali + latin
    return bengali / total if total else 0.0


def detect_language(text: str) -> str:
    """``bn``, ``en`` or ``banglish``. Text with no letters is ``en``."""
    share = script_share(text)
    if share >= 0.35:
        return "bn"
    if share > 0:
        return "bn" if share >= 0.2 else "en"
    tokens = [t for t in normalise(text) if LATIN.match(t)]
    hits = sum(1 for t in tokens if t in BANGLISH_WORDS)
    if hits >= 2 or (hits == 1 and len(tokens) <= 3):
        return "banglish"
    return "en"


def reply_language(detected: str, enabled: tuple[str, ...] = ("en", "bn"), banglish_reply: str = "Bangla") -> str:
    """The language to answer in: ``en`` or ``bn``. A language the Company has not turned on falls back to one it has."""
    wanted = {"bn": "bn", "en": "en", "banglish": "bn" if banglish_reply == "Bangla" else "en"}.get(detected, "en")
    if wanted in enabled:
        return wanted
    return enabled[0] if enabled else "en"


def parse_languages(value: str | None) -> tuple[str, ...]:
    codes = tuple(c for c in dict.fromkeys(p.strip().lower() for p in str(value or "en,bn").replace(" ", ",").split(","))
                  if c in ("en", "bn"))
    return codes or ("en",)


def matches_language(text: str, language: str) -> bool:
    """Whether an answer is written in ``language`` (Bangla needs Bengali script; English needs mostly Latin letters)."""
    share = script_share(text)
    if language == "bn":
        return share >= 0.5
    return share < 0.2
