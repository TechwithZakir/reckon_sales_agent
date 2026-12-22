"""Deterministic stand-in for the AI writer (tests, and the sandbox when no AI key is set). It answers the
storyboard-creator and voiceover-writer prompts with valid, scene-based JSON built from the quoted brief. It never calls
a network and is only used when the service is allowed to use fakes."""

from __future__ import annotations

import re

BEATS = ("Open on the product in its everyday setting.", "Show the main benefit in use.",
         "Show a close-up of quality or detail.", "Show a happy customer.", "Show the offer or price clearly.",
         "End with the shop or website and a clear call to act.")


def _value(user: str, label: str, default: str = "") -> str:
    match = re.search(rf"{label}:?\s*(\d+(?:\.\d+)?|yes|no)", user)
    return match.group(1) if match else default


def _data(user: str, label: str) -> str:
    match = re.search(rf"{label}:\s*<<<DATA[^\n]*\n(.*?)\nDATA>>>", user, re.S)
    return " ".join(match.group(1).split()) if match else ""


class FakeStoryboardLLM:
    """``replies`` are returned (or raised, if exceptions) first, in order; after that the built-in plan is used."""

    def __init__(self, replies: list | None = None):
        self.replies, self.calls = list(replies or []), []

    def complete_json(self, system: str, user: str, schema: dict, max_tokens: int = 4000) -> dict:
        self.calls.append({"system": system, "user": user})
        if self.replies:
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        if "scenes" not in (schema.get("properties") or {}):                       # voiceover-writer
            words = (_data(user, "Narration") or "Visit us today.").split()
            return {"narration": " ".join(words[:8]).rstrip(".,") + "."}
        count = int(_value(user, "Use at most", "3"))
        designer = "layout" in ((schema.get("properties") or {}).get("scenes", {}).get("items", {}).get("properties") or {})
        target = float(_value(user, "Target length in seconds", "15"))
        talk = _value(user, "Voiceover wanted", "yes") == "yes"
        brief = _data(user, "Brief")[:200] or "our offer"
        each = round(target / count, 2)
        scenes = []
        if designer:
            for i in range(count):
                last = i == count - 1
                line = f"{brief[:60].rstrip('.')}." if i == 0 else BEATS[i % len(BEATS)]
                scenes.append({"layout": "cta" if last else "title", "headline": line[:60], "text": brief[:100],
                               "site": "example.com" if last else "", "seconds": each,
                               "narration": line if talk else ""})
            return {"title": brief[:60] or "Video", "scenes": scenes}
        for i in range(count):
            line = f"{brief[:60].rstrip('.')}." if i == 0 else BEATS[i % len(BEATS)]
            scenes.append({"visual_prompt": f"{BEATS[i % len(BEATS)]} Context: {brief[:120]}", "seconds": each,
                           "narration": line if talk else ""})
        return {"title": brief[:60] or "Video", "scenes": scenes}
