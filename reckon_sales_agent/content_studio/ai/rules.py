"""Deterministic checks for outward copy (pure). Always run, with or without AI.

* Only approved, unexpired, non-competitor Knowledge facts back a price, discount, date or claim.
* A price or discount with no matching fact is a blocking finding; a date or a strong claim is a warning.
* A banned claim or phrase, a competitor name, an unfilled placeholder, text over the channel limit, or something that
  looks like a secret or a prompt marker is blocking.
Every finding says what is wrong and what to do about it in plain words.
"""

from __future__ import annotations

import re

from reckon_sales_agent.content_studio.ai.text import JOINERS, visible_length
from reckon_sales_agent.content_studio.ai.types import RULES, Context, Finding

_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december|"
           "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec")
_BN_MONTHS = "জানুয়ারি|ফেব্রুয়ারি|মার্চ|এপ্রিল|মে|জুন|জুলাই|আগস্ট|সেপ্টেম্বর|অক্টোবর|নভেম্বর|ডিসেম্বর"
PRICE = re.compile(r"(?:৳|\$|€|£|tk\.?|bdt|usd|taka|টাকা)\s*\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s*(?:৳|tk\b|bdt|usd|taka|টাকা)"
                   r"|\d+(?:\.\d+)?\s*%", re.I)
DATE = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\b|\b(?:{_MONTHS})\s+\d{{1,2}}\b|\b\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{2,4}}\b"
                  rf"|\b\d{{1,2}}\s+(?:{_BN_MONTHS})|(?:{_BN_MONTHS})\s+\d{{1,2}}", re.I)
CLAIM_WORDS = re.compile(r"\b(?:guaranteed?|100%|number one|no\.\s*1|#1|best in|cheapest|lowest price|only one|risk[- ]free|"
                         r"proven|certified|award[- ]winning|clinically|doctor recommended)\b|সেরা|নিশ্চিত|গ্যারান্টি", re.I)
PLACEHOLDER = re.compile(r"\{[a-z_ ]{2,30}\}|\[(?:insert|your|name|link|date|price)[^\]]{0,30}\]|<[a-z ]{2,20}>", re.I)
MARKER = re.compile(r"(sk-[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z_\-]{20,}|-----BEGIN|DATA>>>|<<<DATA|<untrusted_data)")


def norm(text: str) -> str:
    return (text or "").translate(_DIGITS)


def _digits_in(text: str) -> set[str]:
    return {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", norm(text))}


def fact_corpus(ctx: Context) -> str:
    return norm(" \n".join(f"{f.title} {f.text}" for f in ctx.facts)).casefold()


def _backed_number(number_text: str, corpus: str) -> bool:
    nums = _digits_in(number_text)
    corpus_nums = _digits_in(corpus)
    return bool(nums) and nums <= corpus_nums


def _backed_date(date_text: str, corpus: str) -> bool:
    if not _digits_in(date_text) <= _digits_in(corpus):
        return False
    months = re.findall(rf"(?:{_MONTHS})|(?:{_BN_MONTHS})", date_text, re.I)
    return all((m.casefold()[:3] if m.isascii() else m) in corpus for m in months)


def _add(out: list[Finding], severity: str, code: str, message: str, fix: str, excerpt: str = "") -> None:
    if not any(f.code == code and f.excerpt == excerpt[:80] for f in out):
        out.append(Finding(severity, code, message, fix, excerpt[:80]))  # type: ignore[arg-type]


def rule_findings(text: str, channel: str, ctx: Context, hashtags: tuple[str, ...] | list[str] = (),
                  outward: bool = True, title: str = "", summary: str = "", language: str = "English") -> list[Finding]:
    """All deterministic findings for one piece of copy. ``outward`` copy never carries competitor names. ``title`` and
    ``summary`` are the extra parts of an email newsletter or blog post (and a YouTube Shorts title)."""
    out: list[Finding] = []
    rule = RULES.get(channel)
    label = channel.replace("_", " ")
    body = text or ""
    whole = "\n".join(p for p in (title, summary, body) if p)
    low = norm(whole).casefold()
    corpus = fact_corpus(ctx)
    if not whole.strip():
        _add(out, "blocking", "empty", "This post has no words yet.", "Write the caption or ask the AI for a draft.")
        return out
    if rule:
        if len(body) > rule.max_chars:
            _add(out, "blocking", "too_long", f"This is {len(body):,} characters and {label} allows {rule.max_chars:,}.",
                 "Shorten it to fit, or split it into two posts.")
        elif rule.see_more_at and visible_length(body) > rule.see_more_at:
            _add(out, "warning", "see_more", f"{label.title()} shows only the first {rule.see_more_at} characters before \"see more\".",
                 "Put the main point and the call to action first.")
        if len(hashtags) > rule.max_hashtags:
            _add(out, "blocking", "too_many_hashtags", f"{len(hashtags)} hashtags is more than {label} allows ({rule.max_hashtags}).",
                 "Remove some hashtags." if rule.max_hashtags else "Take the hashtags out; this channel does not use them.")
        elif len(hashtags) > rule.recommended_hashtags:
            _add(out, "warning", "many_hashtags", f"{len(hashtags)} hashtags is more than works well on {label} (about {rule.recommended_hashtags}).",
                 "Keep the few that match the post best.")
        for tag in hashtags:
            if any(j in tag for j in JOINERS):
                _add(out, "warning", "hashtag_joiner", "A hashtag has an invisible joining character that can split it in two on some channels.",
                     "Retype the hashtag without it.", tag)
            if language == "Bangla" and tag.lstrip("#").isascii() is False and visible_length(tag) > 30:
                _add(out, "warning", "hashtag_long", "This Bangla hashtag is long and hard to read.", "Use a shorter hashtag.", tag)
        if rule.has_title:
            if rule.title_required and not title.strip():
                _add(out, "blocking", "title_missing", f"{label.title()} needs a title.", "Write a short title.")
            if len(title) > rule.title_max:
                _add(out, "blocking", "title_too_long", f"The title is {len(title)} characters and {label} allows {rule.title_max}.", "Shorten the title.")
        if rule.has_summary and len(summary) > rule.summary_max:
            _add(out, "blocking", "summary_too_long", f"The summary is {len(summary)} characters and {label} allows {rule.summary_max}.", "Shorten the summary.")
    if PLACEHOLDER.search(whole):
        _add(out, "blocking", "placeholder", "The text still has a blank to fill in.", "Replace it with the real name, link, date or price.",
             PLACEHOLDER.search(whole).group(0))
    if MARKER.search(whole):
        _add(out, "blocking", "unsafe_text", "The text contains something that looks like a key or an instruction marker.",
             "Remove it and write the post again in your own words.")
    for claim in ctx.banned_claims:
        if claim.strip() and claim.casefold() in low:
            _add(out, "blocking", "banned_claim", f"The brand rules say never to claim: {claim.strip()[:60]}.",
                 "Remove this claim.", claim.strip())
    for phrase in ctx.banned_phrases:
        if phrase.strip() and phrase.casefold() in low:
            _add(out, "blocking", "banned_phrase", f"The phrase \"{phrase.strip()[:40]}\" is on the do-not-use list.",
                 "Use different words.", phrase.strip())
    if outward:
        for name in ctx.competitor_names:
            if name.strip() and re.search(rf"(?<!\w){re.escape(name.strip().casefold())}(?!\w)", low):
                _add(out, "blocking", "competitor_named", f"{name.strip()[:40]} is a competitor and must not appear in public posts.",
                     "Take the competitor's name and facts out.", name.strip())
    for match in PRICE.finditer(whole):
        if not _backed_number(match.group(0), corpus):
            _add(out, "blocking", "unbacked_price", f"\"{match.group(0).strip()}\" is not in your approved facts.",
                 "Add it to Knowledge and approve it, or remove it from the post.", match.group(0).strip())
    for match in DATE.finditer(whole):
        if not _backed_date(match.group(0), corpus):
            _add(out, "warning", "unbacked_date", f"The date \"{match.group(0).strip()}\" is not in your approved facts.",
                 "Check the date is right, or add it to Knowledge.", match.group(0).strip())
    for match in CLAIM_WORDS.finditer(whole):
        word = match.group(0)
        if not any(word.casefold() in f"{f.title} {f.text}".casefold() for f in ctx.facts):
            _add(out, "warning", "unbacked_claim", f"\"{word}\" is a strong claim that no approved fact supports.",
                 "Support it with an approved fact, or use softer words.", word)
    return out
