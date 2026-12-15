"""In-memory store and services for the website widget tests (CA3). No Frappe, no network.

Two Companies exist by default so every test can prove a key, token or session of one never reaches the other.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from conv_fakes import FakeClock, FakeDrive  # noqa: E402

from reckon_sales_agent.conversations.types import ConvEvent, InboundMessage, ReceiveResult  # noqa: E402
from reckon_sales_agent.conversations.widget import abuse, review, service  # noqa: E402
from reckon_sales_agent.conversations.widget import session as sessions

UTC = timezone.utc
KEY_A = "AAAAAAAAAAAAAAAAAAAAAAAA"
KEY_B = "BBBBBBBBBBBBBBBBBBBBBBBB"


def site_key() -> bytes:
    return b"test-site-encryption-key-0123456789"


class MemoryStore:
    def __init__(self, clock: FakeClock):
        self.clock = clock
        self.configs = {}      # public key -> (cfg, inbox)
        self.by_inbox = {}     # (company, inbox) -> (cfg, inbox)
        self.sessions = {}
        self.messages = []     # dicts: id, company, session_id, type, text, at, status, private, sender_type
        self.tickets = {}
        self.blocked = []
        self._n = 0
        self.add_company("Company A", "INBOX-A", KEY_A, "https://a.example.com")
        self.add_company("Company B", "INBOX-B", KEY_B, "https://b.example.com")

    def add_company(self, company, inbox, key, origin, **cfg_extra):
        cfg = {"public_key": key, "allowed_origins": origin, "title": f"Support chat {inbox[-1]}", "colour": "blue",
               "position": "Right", "locale_default": "en", "collect_email_mode": "Off", "show_assistant_label": 1,
               **cfg_extra}
        box = {"name": inbox, "company": company, "enabled": 1, "channel_type": "Website", "title": inbox,
               "away_message": "", "allow_attachments": 0}
        self.configs[key] = (cfg, box)
        self.by_inbox[(company, inbox)] = (cfg, box)

    def config_by_key(self, public_key):
        found = self.configs.get(public_key)
        return found if found and sessions.allowed_list(found[0].get("allowed_origins")) and found[1]["enabled"] else None

    def config_by_inbox(self, company, inbox):
        found = self.by_inbox.get((company, inbox))
        return found if found and sessions.allowed_list(found[0].get("allowed_origins")) else None

    def get_session(self, session_id):
        return self.sessions.get(session_id)

    def create_session(self, company, inbox, session_id, ip_hash, user_agent, page_url, now):
        self.sessions[session_id] = {"session_id": session_id, "company": company, "inbox": inbox, "token_version": 1,
                                     "blocked": 0, "created_at": now, "expires_at": now + timedelta(hours=24),
                                     "ip_hash": ip_hash, "ua": user_agent, "page": page_url}

    def touch_session(self, session_id, now, expires_at):
        if session_id in self.sessions:
            self.sessions[session_id]["expires_at"] = expires_at

    def block_session(self, session_id, score):
        self.sessions[session_id]["blocked"] = 1
        self.blocked.append(session_id)

    def mark_captcha_passed(self, session_id):
        self.sessions[session_id]["captcha_passed"] = 1

    # ---- the spam review queue
    def hold_message(self, company, session_id, item):
        row = self.sessions.get(session_id)
        if row and row["company"] == company:
            row["held"] = review.add(row.get("held") or [], item)

    def held_for_session(self, company, session_id):
        row = self.sessions.get(session_id)
        if not row or row["company"] != company:
            return None
        return {"session_id": session_id, "inbox": row["inbox"]}, list(row.get("held") or [])

    def save_held(self, company, session_id, items, unblock):
        row = self.sessions[session_id]
        row["held"] = list(items)
        if unblock:
            row["blocked"] = 0

    def list_held(self, company, inbox, limit):
        return [({"session_id": r["session_id"], "inbox": r["inbox"]}, list(r["held"])) for r in self.sessions.values()
                if r["company"] == company and r.get("held") and (not inbox or r["inbox"] == inbox)][:limit]

    def count_held(self, company, inbox):
        return sum(len(r.get("held") or []) for r in self.sessions.values() if r["company"] == company and r["inbox"] == inbox)

    def conversation_for_session(self, company, session_id):
        has = any(m["company"] == company and m["session_id"] == session_id for m in self.messages)
        return f"CONV-{session_id[:6]}" if has else None

    def link_conversation(self, company, session_id, conversation):
        self.links = getattr(self, "links", {})
        self.links[(company, session_id)] = conversation

    def recent_incoming(self, company, session_id, limit):
        rows = [(m["text"], m["at"], m.get("external_id", "")) for m in reversed(self.messages) if m["company"] == company
                and m["session_id"] == session_id and m["type"] == "Incoming"]
        return rows[:limit]

    def list_messages(self, company, session_id, after, limit):
        out = []
        for m in self.messages:
            if m["company"] != company or m["session_id"] != session_id or m["private"]:
                continue
            if m["type"] == "Outgoing" and m["status"] not in ("Sent", "Delivered", "Read"):
                continue
            if after and m["at"].isoformat() <= after:
                continue
            out.append({"id": m["id"], "from": "you" if m["type"] == "Incoming" else "us", "text": m["text"],
                        "at": m["at"].isoformat(), "files": []})
        return out[:limit]

    def mark_seen(self, company, session_id, up_to):
        return 0

    def put_ticket(self, ticket, value, ttl):
        self.tickets[ticket] = dict(value)

    def get_ticket(self, ticket):
        return self.tickets.get(ticket)

    def pop_ticket(self, ticket):
        return self.tickets.pop(ticket, None)

    # ---- helpers used by tests
    def add_agent_reply(self, company, session_id, text, status="Sent", private=False):
        self._n += 1
        self.messages.append({"id": f"OUT-{self._n}", "company": company, "session_id": session_id, "type": "Outgoing",
                              "text": text, "at": self.clock.now, "status": status, "private": private})


class World:
    """Store + services + a recording intake that dedupes on ``(company, external_id)``."""

    def __init__(self):
        self.clock = FakeClock(datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
        self.store = MemoryStore(self.clock)
        self.drive = FakeDrive()
        self.received: list[tuple[str, InboundMessage]] = []
        self.published: list[tuple[str, ConvEvent]] = []
        self.mails: list[tuple[str, str, str]] = []
        self.csat_calls: list[tuple] = []
        self.intake_error: Exception | None = None
        self._seen: set[tuple[str, str]] = set()
        self._n = 0
        sessions.set_key_provider(site_key)
        abuse.set_backend(abuse.MemoryCounters(lambda: self.clock.now.timestamp()))
        self.svc = service.Services(store=self.store, receive=self._receive, upload=self._upload,
                                    publish=lambda c, e: self.published.append((c, e)), submit_csat=self._csat,
                                    send_mail=lambda to, subject, body: self.mails.append((to, subject, body)),
                                    now=self.clock, verify_captcha=self._captcha)
        self.captcha_answers = {"good-answer"}
        self.captcha_checked: list[str] = []

    def _receive(self, company, inbound):
        if self.intake_error:
            raise self.intake_error
        key = (company, inbound.external_id)
        if key in self._seen:
            return ReceiveResult(conversation="CONV", message=None, created_conversation=False, duplicate=True)
        self._seen.add(key)
        self._n += 1
        self.received.append((company, inbound))
        self.store.messages.append({"id": f"IN-{self._n}", "company": company, "session_id": inbound.thread_ref,
                                    "type": "Incoming", "text": inbound.text, "at": inbound.at, "status": "Received",
                                    "private": False, "external_id": inbound.external_id})
        return ReceiveResult(conversation="CONV", message=f"IN-{self._n}", created_conversation=self._n == 1, duplicate=False)

    def _upload(self, company, name, mime, data):
        return self.drive.upload_inbound_attachment(company, name, mime, data)

    def _captcha(self, company, inbox, answer):
        self.captcha_checked.append(answer)
        return answer in self.captcha_answers

    def _csat(self, token, rating, comment):
        self.csat_calls.append((token, rating, comment))
        return token == "good-token-good-token-1234"

    def open(self, key=KEY_A, token=None, ip="ip1"):
        return service.open_session(self.svc, key, token, ip, "Mozilla/5.0 Mobile", "https://a.example.com/x?y=1#z")

    def send(self, token, text="Hello there", client_id="c0000001", ip="ip1", **kw):
        return service.send_message(self.svc, token, text, client_id, ip, **kw)

    def close(self):
        sessions.set_key_provider(None)
        abuse.set_backend(None)
