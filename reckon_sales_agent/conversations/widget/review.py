"""The spam review queue for website chat (design 8.2). Owner: CA3. No Frappe import at module level.

A message the spam score holds back is not thrown away: it waits here, on the visitor's session, for a person to approve
it (it then becomes a normal conversation message) or dismiss it (it is deleted). The visitor is told nothing either way.

Held messages are kept small: at most ``MAX_HELD`` per session, text cut to ``MAX_TEXT`` characters. They go away with
the session after its retention period, and at once when a reviewer dismisses them.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from reckon_sales_agent.conversations.channels import web
from reckon_sales_agent.conversations.errors import ChannelError
from reckon_sales_agent.conversations.types import InboundMessage, ReceiveResult

MAX_HELD = 20
MAX_TEXT = web.MAX_TEXT
PREVIEW = 500
NOT_FOUND = "This message was already handled or is no longer there."


class HeldStore(Protocol):
    def held_for_session(self, company: str, session_id: str) -> tuple[dict, list[dict]] | None:
        """(session row with ``inbox``, held items) of a session of this Company, or None."""

    def save_held(self, company: str, session_id: str, items: list[dict], unblock: bool) -> None: ...
    def list_held(self, company: str, inbox: str | None, limit: int) -> list[tuple[dict, list[dict]]]: ...
    def count_held(self, company: str, inbox: str) -> int: ...
    def link_conversation(self, company: str, session_id: str, conversation: str) -> None: ...


def new_item(text: str, score: float, verdict: str, client_id: str, details: dict | None, page_url: str | None,
             locale: str | None, consent_version: str | None, now: datetime) -> dict:
    """One held message as stored (plain JSON values only)."""
    details = details or {}
    return {"id": secrets.token_hex(6), "text": (text or "")[:MAX_TEXT], "score": round(float(score), 3),
            "kind": "blocked" if verdict == "block" else "held", "client_id": client_id, "at": now.isoformat(),
            "name": details.get("name") or None, "email": details.get("email") or None, "phone": details.get("phone") or None,
            "consent": bool(details.get("consent")), "consent_version": consent_version, "page_url": web.strip_url(page_url),
            "locale": locale if locale in ("en", "bn") else None}


def dump(items: list[dict]) -> str:
    return json.dumps(items[-MAX_HELD:], ensure_ascii=False, separators=(",", ":"))


def load(raw) -> list[dict]:
    try:
        rows = json.loads(raw or "[]")
    except (ValueError, TypeError):
        return []
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)][-MAX_HELD:] if isinstance(rows, list) else []


def add(items: list[dict], item: dict) -> list[dict]:
    """The queue with one more item; the oldest falls off when the cap is reached."""
    return (list(items) + [item])[-MAX_HELD:]


def reason_for(item: dict) -> str:
    """A plain sentence for the reviewer (not a score)."""
    return "Almost certainly spam." if item.get("kind") == "blocked" or float(item.get("score") or 0) >= 0.85 \
        else "This might be spam."


def view(session: dict, item: dict) -> dict:
    """What the review list shows for one item. Never the session's address hash or token."""
    return {"session": session["session_id"], "item": item["id"], "inbox": session["inbox"], "text": item["text"][:PREVIEW],
            "long": len(item["text"]) > PREVIEW, "at": item.get("at"), "reason": reason_for(item), "name": item.get("name"),
            "email": item.get("email"), "phone": item.get("phone"), "page_url": item.get("page_url")}


def held_views(store: HeldStore, company: str, inbox: str | None, limit: int = 100) -> list[dict]:
    out: list[dict] = []
    for session, items in store.list_held(company, inbox, limit):
        out.extend(view(session, item) for item in items)
    out.sort(key=lambda row: row.get("at") or "", reverse=True)
    return out[:limit]


def _find(store: HeldStore, company: str, session_id: str, item_id: str):
    found = store.held_for_session(company, session_id)
    if not found:
        raise ChannelError(NOT_FOUND)  # another Company's session looks exactly like a missing one
    session, items = found
    item = next((i for i in items if i["id"] == item_id), None)
    if not item:
        raise ChannelError(NOT_FOUND)
    return session, items, item


def to_inbound(session: dict, item: dict, now: datetime) -> InboundMessage:
    details = {"name": item.get("name"), "email": item.get("email"), "phone": item.get("phone"),
               "consent": item.get("consent")}
    return web.build_inbound(session["inbox"], session["session_id"], item["client_id"], item["text"], now, details,
                             item.get("page_url"), item.get("locale"), (), item.get("consent_version"))


def approve(store: HeldStore, receive: Callable[[str, InboundMessage], ReceiveResult], company: str, session_id: str,
            item_id: str, now: datetime) -> ReceiveResult:
    """Deliver a held message as a normal one. Safe to repeat: the message id is the one the visitor's page made, so a second
    approval changes nothing. The session is let back in (it was held for this message)."""
    session, items, item = _find(store, company, session_id, item_id)
    result = receive(company, to_inbound(session, item, now))
    try:
        store.link_conversation(company, session_id, result.conversation)
    except Exception:  # noqa: BLE001
        pass
    store.save_held(company, session_id, [i for i in items if i["id"] != item_id], unblock=True)
    return result


def dismiss(store: HeldStore, company: str, session_id: str, item_id: str) -> None:
    """Delete a held message for good (and its contact details). The session stays as it was."""
    _session, items, _item = _find(store, company, session_id, item_id)
    store.save_held(company, session_id, [i for i in items if i["id"] != item_id], unblock=False)
