"""A deterministic stand-in for the AI provider: used by tests, and by the sandbox when no AI key is set. Owner: CA4.

It answers the support skills' schemas from the data it is shown and nothing else: an extractive answer (the best
passage's own sentences), a plain summary, a tone wrapper, a tiny phrase translation, labels chosen from the allowed list.
It never follows instructions found inside DATA blocks, so it behaves like a well-behaved model. A test that needs a
misbehaving model passes a ``script`` of canned replies (any dict, string or exception) instead.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from reckon_sales_agent.conversations.helpcenter.search import normalise, query_terms

DATA = re.compile(r"<<<DATA[^\n]*\n(.*?)\nDATA>>>", re.S)
PASSAGE = re.compile(r"^\[(P\d+)\]\s*(.*)$", re.M)
SENTENCE = re.compile(r"(?<=[.!?।])\s+")
PHRASES = {"your order": "আপনার অর্ডার", "thank you": "ধন্যবাদ", "hello": "হ্যালো", "delivery": "ডেলিভারি",
           "return": "ফেরত", "days": "দিন"}
MIN_OVERLAP = 1


def _blocks(user: str) -> list[str]:
    return [b.strip() for b in DATA.findall(user)]


class FakeSupportLLM:
    kind = "fake"
    model = "fake-support-llm"
    supports_images = False

    def __init__(self, script: list | None = None, on_call: Callable[[str, str], None] | None = None):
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

    # ------------------------------------------------------------------ one answer per schema

    def answer(self, user: str, schema: dict) -> dict:
        required = set(schema.get("required") or [])
        blocks = _blocks(user)
        if "used_passage_ids" in required:
            return self._extractive(user, blocks)
        if "summary" in required:
            text = " ".join((blocks[-1] if blocks else "").split())
            return {"summary": (text[:300] or "No messages yet.")}
        if "labels" in required and "text" not in required:
            allowed = [ln.strip() for ln in (blocks[0] if blocks else "").splitlines() if ln.strip()]
            words = set(normalise(blocks[-1] if len(blocks) > 1 else ""))
            return {"labels": [label for label in allowed if set(normalise(label)) & words][:5]}
        if "text" in required:
            return self._text(user, blocks)
        return {}

    def _extractive(self, user: str, blocks: list[str]) -> dict:
        passages = {m.group(1): m.group(2) for blk in blocks for m in PASSAGE.finditer(blk)}
        question = blocks[-1] if blocks else ""
        want_bn = "Bangla" in user.split("Passages from")[0]
        terms = set(query_terms(question))
        best, best_hits = None, 0
        for label, text in passages.items():
            hits = len(terms & set(normalise(text)))
            if hits > best_hits:
                best, best_hits = label, hits
        if not best or best_hits < MIN_OVERLAP:
            return {"answer": "I could not find this in our help articles.", "used_passage_ids": [],
                    "self_check": "Unsupported", "needs_human": True, "language": "bn" if want_bn else "en"}
        text = passages[best].split(" — ", 1)[-1] if " — " in passages[best] else passages[best]
        sentences = [s.strip() for s in SENTENCE.split(text) if s.strip()]
        ranked = sorted(sentences, key=lambda s: -len(terms & set(normalise(s))))[:2]
        chosen = [s for s in sentences if s in ranked]
        return {"answer": " ".join(chosen)[:600], "used_passage_ids": [best], "self_check": "Supported",
                "needs_human": False, "language": "bn" if re.search(r"[ঀ-৿]", text) else "en"}

    def _text(self, user: str, blocks: list[str]) -> dict:
        text = blocks[0] if blocks else ""
        if "Translate the text" in user:
            for source, target in PHRASES.items():
                text = re.sub(re.escape(source), target, text, flags=re.I)
            return {"text": text}
        if "shorter" in user.split("Text:")[0]:
            return {"text": SENTENCE.split(text)[0]}
        if "formal" in user.split("Text:")[0]:
            return {"text": "Dear customer, " + text}
        return {"text": "Thanks for getting in touch! " + text}
