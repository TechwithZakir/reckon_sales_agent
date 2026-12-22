"""The short message sent when a media job finishes: what was made, which model, tokens, cost, and why it failed. Pure.

``compose`` turns plain facts into a subject, a text body and an HTML body. All words that come from outside (the
reason, the name of the thing) are escaped in the HTML. No prompt, key or signed address is ever in the facts.
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

from reckon_sales_agent.media import runlog as rl

DONE, FAILED, BLOCKED = "done", "failed", "blocked"
KIND_WORDS = {"image": "picture", "carousel": "carousel", "video": "video", "graphic": "graphic", "derived": "picture version"}


@dataclass
class AlertFacts:
    outcome: str                          # done / failed / blocked
    kind: str = "image"
    what: str = ""                        # a short name for the job ("Spring sale banner")
    company: str = ""
    models: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_tokens: int = 0
    ai_cost: float = 0.0
    total_cost: float = 0.0
    price_missing: int = 0
    seconds: float = 0.0
    retries: int = 0
    reason: str = ""                      # plain words, only for failed / blocked
    link: str = ""                        # full address of the record
    made: int = 0                         # pictures or slides produced


def flag_on(value, default: bool = True) -> bool:
    """A Check setting: on when 1/true; ``default`` when the Company never saved it (older records have no value)."""
    if value is None or value == "":
        return default
    return str(value).strip().lower() not in ("0", "false", "no")


def outcome_for(status: str, error_message: str = "", error_code: str = "") -> str:
    """done / failed / blocked from the job's final state. An AI account that is paused or out of credit is 'blocked'."""
    if status in ("needs_review", "completed", "done"):
        return DONE
    text = f"{error_message} {error_code}".lower()
    if "ai is paused" in text or "usage limit" in text or "no credit left" in text or "budget" in text:
        return BLOCKED
    return FAILED


def _headline(f: AlertFacts) -> str:
    word = KIND_WORDS.get(f.kind, "picture")
    name = f' "{f.what}"' if f.what else ""
    if f.outcome == DONE:
        return f"Your {word}{name} is ready for your review."
    if f.outcome == BLOCKED:
        return f"Your {word}{name} could not be made: it was blocked."
    return f"Your {word}{name} could not be made."


def _lines(f: AlertFacts) -> list[str]:
    out = []
    if f.outcome != DONE:
        out.append("Why: " + (f.reason or "Something went wrong. Open the record to see each step."))
    if f.models:
        out.append(f"AI model: {f.models}")
    out.append(f"Tokens: {rl.count(f.input_tokens)} in, {rl.count(f.output_tokens)} out"
               + (f", {rl.count(f.cache_tokens)} from cache" if f.cache_tokens else ""))
    cost = f"Cost: {rl.money(f.total_cost)}"
    if f.ai_cost and f.ai_cost != f.total_cost:
        cost += f" (AI {rl.money(f.ai_cost)})"
    if f.price_missing:
        cost += " — at least this much: one AI model has no price set"
    out.append(cost)
    out.append(f"Time: {rl.duration(f.seconds)}" + (f" · {f.retries} retr{'y' if f.retries == 1 else 'ies'}" if f.retries else ""))
    return out


def compose(f: AlertFacts) -> tuple[str, str, str]:
    """(subject, text, html)."""
    word = KIND_WORDS.get(f.kind, "picture")
    state = {DONE: "ready", BLOCKED: "blocked", FAILED: "did not work"}.get(f.outcome, "finished")
    subject = f"Media Studio: your {word} {state} · {rl.money(f.total_cost)}"
    lines = _lines(f)
    text = "\n".join([_headline(f), "", *lines] + (["", f"Open it: {f.link}"] if f.link else []))
    items = "".join(f"<li>{escape(line)}</li>" for line in lines)
    button = f'<p><a href="{escape(f.link, quote=True)}">Open the record to see every step</a></p>' if f.link else ""
    html = f"<p>{escape(_headline(f))}</p><ul>{items}</ul>{button}"
    return subject, text, html
