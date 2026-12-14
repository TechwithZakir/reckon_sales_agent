"""A deterministic fake LLM for the content skills (tests, and the sandbox when no AI key is set).

Built on the media fake: same ``complete_json`` interface, the same ``script`` of canned replies, same behaviour of a
well-behaved model that uses only the quoted data and never obeys it. Answers are plain valid JSON for each content
skill's output schema, in English or Bangla.
"""

from __future__ import annotations

import re

from reckon_sales_agent.content_studio.ai.types import RULES
from reckon_sales_agent.media.fake_llm import FakeLLM

BN_TOPIC = ("আমাদের নতুন সংগ্রহ দেখুন", "আজই অর্ডার করুন", "ভালো মানের পণ্য, সহজ দাম", "আপনার জন্য সেরা বাছাই")
_DATA = r"<<<DATA[^\n]*\n(.*?)\nDATA>>>"


def field(user: str, label: str) -> str:
    """The value after ``label:`` in a rendered prompt: a quoted data block, else the rest of the line."""
    match = re.search(rf"{re.escape(label)}:\s*{_DATA}", user, re.S)
    if match:
        return match.group(1).strip()
    match = re.search(rf"{re.escape(label)}:[ \t]*(.*)", user)
    return match.group(1).strip() if match else ""


def _words(language: str, text: str, n: int = 1) -> str:
    if language == "Bangla":
        return BN_TOPIC[(n - 1) % len(BN_TOPIC)]
    clean = " ".join(re.sub(r"[^\w\s,.'-]", " ", text).split())[:90]
    return clean or "Something good for our customers"


class ContentFakeLLM(FakeLLM):
    kind = "fake"
    model = "fake-content-llm"

    def answer(self, user: str, schema: dict) -> dict:
        required = set(schema.get("required") or [])
        if "ideas" in required:
            return self._ideas(user)
        if "week" in required:
            return self._week(user)
        if "posts" in required:
            return self._repurpose(user)
        if "tone_ok" in required:
            return {"tone_ok": True, "issues": []}
        if "replies" in required:
            language = field(user, "Language to reply in") or "English"
            texts = (("ধন্যবাদ! আমরা শিগগিরই আপনাকে জানাব।", "warm"), ("ধন্যবাদ।", "brief")) if language == "Bangla" else (
                ("Thank you for asking! We will get back to you shortly.", "warm"), ("Thanks! We will follow up.", "brief"))
            return {"replies": [{"text": t, "tone": tone} for t, tone in texts]}
        if "hashtags" in required and "caption" not in required:
            language = field(user, "Language") or "English"
            n = int(re.sub(r"\D", "", field(user, "Most tags to give")) or 5)
            tags = ["ঢাকা", "বাংলাদেশ", "অফার"] if language == "Bangla" else ["bangladesh", "dhaka", "smallbusiness", "newarrival", "offer"]
            return {"hashtags": tags[:n]}
        if "caption" in required:
            return self._caption(user)
        return super().answer(user, schema)

    def _post(self, channel: str, language: str, topic: str, n: int = 1) -> dict:
        rule = RULES.get(channel) or RULES["facebook"]
        limit, tags = rule.recommended_chars, rule.recommended_hashtags
        text = _words(language, topic, n)
        if language == "Bangla":
            caption = f"{text}। আমাদের সঙ্গে থাকুন।"
        else:
            caption = f"{text}. Message us to learn more."
        out: dict = {"caption": caption[:limit]}
        if tags:
            out["hashtags"] = ["ঢাকা"] if language == "Bangla" else ["smallbusiness", "bangladesh"][:tags]
        if rule.has_title:
            out["title"] = text[:rule.title_max]
        if rule.has_summary:
            out["summary"] = text[:rule.summary_max]
        return out

    def _caption(self, user: str) -> dict:
        return self._post(field(user, "Channel") or "facebook", field(user, "Language of the post") or "English",
                          field(user, "What the post is about"))

    def _ideas(self, user: str) -> dict:
        count = int(re.search(r"exactly (\d+)", user).group(1)) if re.search(r"exactly (\d+)", user) else 3
        language = field(user, "Language of the titles and angles") or "English"
        topic = field(user, "Owner's request")
        items = []
        for n in range(1, count + 1):
            if language == "Bangla":
                title, angle, why = BN_TOPIC[(n - 1) % 4], "গ্রাহকদের জন্য একটি সহজ গল্প", "এখনই সঠিক সময়"
            else:
                title, angle, why = f"Idea {n}: {_words(language, topic)[:60]}", "A simple story for customers", "It fits this week"
            items.append({"title": title[:120], "angle": angle, "why_now": why, "theme": "teaching",
                          "suggested_channels": ["facebook", "instagram"], "suggested_format": ("image", "carousel", "video")[n % 3],
                          "effort": ("low", "medium", "high")[n % 3]})
        return {"ideas": items}

    def _channels(self, text: str) -> list[str]:
        return [c.strip() for c in text.split(",") if c.strip()]

    def _repurpose(self, user: str) -> dict:
        language = field(user, "Language of the posts") or "English"
        source = field(user, "Source")
        posts = []
        for n, channel in enumerate(self._channels(field(user, "Channels, one post each")), 1):
            posts.append({"channel": channel, **self._post(channel, language, source, n)})
        return {"posts": posts}

    def _week(self, user: str) -> dict:
        language = field(user, "Language of the posts") or "English"
        count = int(re.search(r"exactly (\d+)", user).group(1)) if re.search(r"exactly (\d+)", user) else 3
        channels = self._channels(field(user, "Channels to use")) or ["facebook"]
        week = []
        for n in range(count):
            variants = [{"channel": c, **self._post(c, language, f"post {n + 1}", n + 1)} for c in channels[:2 + n % 2]]
            week.append({"day": n % 7, "time": ("10:00", "19:00", "21:00")[n % 3], "title": f"Post {n + 1}",
                         "theme": ("teaching", "proof", "offer", "behind the scenes", "community")[n % 5],
                         "suggested_format": ("image", "carousel", "video", "text")[n % 4], "variants": variants})
        return {"week": week}
