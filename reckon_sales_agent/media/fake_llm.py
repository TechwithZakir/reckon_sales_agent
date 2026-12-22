"""A fake LLM for tests and for the sandbox when no AI key is set. Deterministic, offline, no SDK.

It answers the media skills' schemas with plain, valid JSON built only from the quoted data it is shown. It never
follows instructions found inside DATA blocks, so it behaves like a well-behaved model; tests that need a bad model
pass a ``script`` of canned replies instead.
"""

from __future__ import annotations

import re
from collections.abc import Callable

DATA = re.compile(r"<<<DATA[^\n]*\n(.*?)\nDATA>>>", re.S)
HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
BANGLA_WORDS = ["আমাদের সেবা", "সহজ সমাধান", "সময় বাঁচান", "নিশ্চিন্তে কিনুন", "আজই যোগাযোগ করুন"]
SLIDE_LANGUAGE = re.compile(r"Language of the slide words:\s*(\w+)")
COUNT = re.compile(r"exactly (\d+) slides")


def _blocks(user: str) -> list[str]:
    return [b.strip() for b in DATA.findall(user)]


class FakeLLM:
    kind = "fake"
    model = "fake-llm"
    supports_images = False

    def __init__(self, script: list | None = None, on_call: Callable[[str, str], None] | None = None):
        """``script``: replies handed out one per call (a dict, a string, or an Exception to raise); after it runs out
        the normal fake answer is used."""
        self.script = list(script or [])
        self.calls: list[dict] = []
        self.on_call = on_call

    def complete_json(self, system: str, user: str, schema: dict, max_tokens: int = 4000) -> dict:
        self.calls.append({"system": system, "user": user, "schema": schema})
        if self.on_call:
            self.on_call(system, user)
        if self.script:
            reply = self.script.pop(0)
            if isinstance(reply, Exception):
                raise reply
            if isinstance(reply, str):
                from reckon_sales_agent.providers.llm import parse_json

                return parse_json(reply)
            return reply
        return self.answer(user, schema)

    # ------------------------------------------------------------------ answers

    def answer(self, user: str, schema: dict) -> dict:
        required = set(schema.get("required") or [])
        blocks = _blocks(user)
        if "slides" in required:
            return self._slides(user, blocks)
        if "svg" in required:
            return self._svg(user, blocks)
        if "prompt" in required:
            brief = (blocks[-1] if blocks else "a clean marketing picture")[:600]
            brand = blocks[0] if len(blocks) > 1 else ""
            colours = ", ".join(HEX.findall(brand))
            text = f"A clean, professional marketing picture: {brief}."
            if colours:
                text += f" Colour palette: {colours}."
            return {"prompt": text + " Soft natural light, simple composition. No text.", "text_in_image": "", "avoid": []}
        if "colours" in required:
            notes = blocks[0] if blocks else ""
            return {"colours": list(dict.fromkeys(HEX.findall(notes)))[:8], "tone": "", "do": [], "dont": [],
                    "banned_claims": []}
        if "compliant" in required:
            return {"compliant": True, "findings": []}
        if "plans" in required:
            targets = [t.strip() for t in re.findall(r"Targets:\s*(.*)", user)[0].split(",")] if "Targets:" in user else []
            return {"plans": [{"target": t, "method": "crop_centre", "note": ""} for t in targets[:5]]}
        return {}

    def _svg(self, user: str, blocks: list[str]) -> dict:
        """A plain card with the brief's first words: enough for the sandbox to show the whole Claude-drawn path."""
        from xml.sax.saxutils import escape

        size = re.search(r"Canvas:\s*(\d+) x (\d+)", user)
        width, height = (int(size.group(1)), int(size.group(2))) if size else (1080, 1080)
        brief = escape((blocks[-1] if blocks else "Your picture")[:60])
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
               f'<rect width="{width}" height="{height}" fill="#f4f8fc"/>'
               f'<rect x="{width * 0.08:.0f}" y="{height * 0.3:.0f}" width="{width * 0.84:.0f}" height="{height * 0.4:.0f}" rx="32" fill="#0b78ab"/>'
               f'<text x="{width * 0.12:.0f}" y="{height * 0.5:.0f}" font-size="{max(28, width // 20)}" fill="#ffffff">{brief}</text></svg>')
        return {"svg": svg, "alt_text": "A simple branded card."}

    def _slides(self, user: str, blocks: list[str]) -> dict:
        count = int(COUNT.search(user).group(1)) if COUNT.search(user) else 5
        match = SLIDE_LANGUAGE.search(user)
        language = match.group(1) if match else "English"
        brief = (blocks[-1] if blocks else "our offer")[:120]
        slides = []
        for n in range(1, count + 1):
            if language == "Bangla":
                title, body = BANGLA_WORDS[(n - 1) % len(BANGLA_WORDS)], "আমাদের সঙ্গে থাকুন।"
            else:
                title = "Why it matters" if n == 1 else "Take the next step" if n == count else f"Point {n - 1}"
                body = (brief if n == 1 else "One clear idea for this slide.")[:180]
            slides.append({"title": title, "body": body, "image_brief": f"Slide {n}: {title}. Same style on every slide."})
        return {"slides": slides}
