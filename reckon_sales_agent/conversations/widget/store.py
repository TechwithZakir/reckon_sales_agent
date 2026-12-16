"""The Frappe-backed store and service bundle for the website widget (design 8.2). Owner: CA3.

Everything that reads or writes the site for the widget goes through here, so ``service.py`` stays testable. Every query
that returns messages is filtered by Company and by the visitor session's own conversations; nothing here accepts a
Company from the caller's request.
"""

from __future__ import annotations

import html
import ipaddress
import json
from datetime import datetime, timedelta

import frappe

from reckon_sales_agent.conversations.widget import config as widget_config
from reckon_sales_agent.conversations.widget import review, service
from reckon_sales_agent.conversations.widget.service import Services

OUT_VISIBLE = ("Sent", "Delivered", "Read")
TICKET_PREFIX = "rsa_wt:"


def _plain(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=None) if isinstance(value, datetime) and value.tzinfo else value



def _with_rate_link(company: str, message: str, text: str) -> str:
    """A survey message keeps the marker {{rate_link}}; other channels get the one-use link when they send. The website
    chat reads the stored text, so the marker is swapped here (and dropped once the link has expired)."""
    from reckon_sales_agent.conversations import csat, messages

    if messages.RATE_LINK_MARKER not in text:
        return text
    link = csat.link_for_message(company, message)
    return text.replace(messages.RATE_LINK_MARKER, link or "").strip()


class FrappeStore:
    # ---- configuration
    def config_by_key(self, public_key: str):
        return widget_config.load_by_key(public_key)

    def config_by_inbox(self, company: str, inbox: str):
        row = frappe.db.get_value("Conv Widget Config", {"company": company, "inbox": inbox}, "*", as_dict=True)
        box = frappe.db.get_value("Conv Inbox", inbox, ["name", "company", "enabled", "channel_type", "title", "away_message",
                                                        "allow_attachments", "business_hours", "language_default"],
                                  as_dict=True)
        if not row or not box or box.company != company or not box.enabled or box.channel_type != "Website":
            return None
        if not widget_config._session.allowed_list(row.get("allowed_origins")):
            return None  # an empty allowlist switches the chat off, for sessions already open too
        return dict(row), dict(box)

    # ---- sessions
    def get_session(self, session_id: str):
        row = frappe.db.get_value("Conv Visitor Session", {"session_id": session_id},
                                  ["name", "session_id", "company", "inbox", "token_version", "blocked", "created_at",
                                   "expires_at"], as_dict=True)
        return dict(row) if row else None

    def create_session(self, company, inbox, session_id, ip_hash, user_agent, page_url, now):
        frappe.get_doc({"doctype": "Conv Visitor Session", "company": company, "session_id": session_id, "inbox": inbox,
                        "created_at": _plain(now), "last_seen": _plain(now), "ip_hash": ip_hash,
                        "user_agent_class": user_agent, "page_url_first": page_url, "spam_score": 0, "blocked": 0,
                        "token_version": 1, "expires_at": _plain(now + timedelta(hours=24))}).insert(ignore_permissions=True)

    def touch_session(self, session_id, now, expires_at):
        name = frappe.db.get_value("Conv Visitor Session", {"session_id": session_id}, "name")
        if name:
            frappe.db.set_value("Conv Visitor Session", name, {"last_seen": _plain(now), "expires_at": _plain(expires_at)},
                                update_modified=False)

    def block_session(self, session_id, score):
        name = frappe.db.get_value("Conv Visitor Session", {"session_id": session_id}, "name")
        if name:
            frappe.db.set_value("Conv Visitor Session", name, {"blocked": 1, "spam_score": score}, update_modified=False)

    def mark_captcha_passed(self, session_id):
        name = frappe.db.get_value("Conv Visitor Session", {"session_id": session_id}, "name")
        if name:
            frappe.db.set_value("Conv Visitor Session", name, "captcha_passed", 1, update_modified=False)

    # ---- held-back messages (the spam review queue); always by Company
    def hold_message(self, company, session_id, item):
        row = frappe.db.get_value("Conv Visitor Session", {"session_id": session_id, "company": company},
                                  ["name", "held_json"], as_dict=True)
        if not row:
            return
        items = review.add(review.load(row.held_json), item)
        frappe.db.set_value("Conv Visitor Session", row.name, {"held_json": review.dump(items), "held_count": len(items)},
                            update_modified=True)

    def held_for_session(self, company, session_id):
        row = frappe.db.get_value("Conv Visitor Session", {"session_id": session_id, "company": company},
                                  ["session_id", "inbox", "held_json"], as_dict=True)
        return ({"session_id": row.session_id, "inbox": row.inbox}, review.load(row.held_json)) if row else None

    def save_held(self, company, session_id, items, unblock):
        name = frappe.db.get_value("Conv Visitor Session", {"session_id": session_id, "company": company}, "name")
        if not name:
            return
        values = {"held_json": review.dump(items) if items else "", "held_count": len(items)}
        if unblock:
            values.update({"blocked": 0, "spam_score": 0})
        frappe.db.set_value("Conv Visitor Session", name, values, update_modified=True)

    def list_held(self, company, inbox, limit):
        filters = {"company": company, "held_count": [">", 0]}
        if inbox:
            filters["inbox"] = inbox
        rows = frappe.get_all("Conv Visitor Session", filters=filters, fields=["session_id", "inbox", "held_json"],
                              order_by="modified desc", limit=limit)
        return [({"session_id": r.session_id, "inbox": r.inbox}, review.load(r.held_json)) for r in rows]

    def count_held(self, company, inbox):
        rows = frappe.get_all("Conv Visitor Session", filters={"company": company, "inbox": inbox, "held_count": [">", 0]},
                              fields=["held_count"], limit=500)
        return sum(int(r.held_count or 0) for r in rows)

    # ---- the visitor's own thread (always by session, always by Company)
    def _session_name(self, company: str, session_id: str):
        return frappe.db.get_value("Conv Visitor Session", {"session_id": session_id, "company": company}, "name")

    def _conversations(self, company: str, session_id: str) -> list[str]:
        name = self._session_name(company, session_id)
        if not name:
            return []
        return frappe.get_all("Sales Conversation", filters={"company": company, "visitor_session": name}, pluck="name",
                              limit=20)

    def conversation_for_session(self, company, session_id):
        name = self._session_name(company, session_id)
        if not name:
            return None
        return frappe.db.get_value("Sales Conversation", {"company": company, "visitor_session": name}, "name",
                                   order_by="modified desc")

    def link_conversation(self, company, session_id, conversation):
        """Tie a conversation to this visitor's session (once), so the visitor's thread can be found again."""
        name = self._session_name(company, session_id)
        if not name or not conversation:
            return
        row = frappe.db.get_value("Sales Conversation", {"name": conversation, "company": company}, "visitor_session")
        if row is None and not frappe.db.exists("Sales Conversation", {"name": conversation, "company": company}):
            return
        if not row:
            frappe.db.set_value("Sales Conversation", conversation, "visitor_session", name, update_modified=False)

    def recent_incoming(self, company, session_id, limit):
        convs = self._conversations(company, session_id)
        if not convs:
            return []
        rows = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": ["in", convs],
                                                             "message_type": "Incoming"},
                              fields=["body_text", "text", "creation", "external_id"], order_by="creation desc", limit=limit)
        return [((r.body_text or r.text or ""), _to_utc(r.creation), r.external_id or "") for r in rows]

    def list_messages(self, company, session_id, after, limit):
        convs = self._conversations(company, session_id)
        if not convs:
            return []
        filters = {"company": company, "conversation": ["in", convs], "private": 0,
                   "message_type": ["in", ["Incoming", "Outgoing"]]}
        if after:
            try:
                filters["creation"] = [">", _plain(datetime.fromisoformat(after.replace("Z", "+00:00")))]
            except ValueError:
                pass
        rows = frappe.get_all("Sales Chat Message", filters=filters,
                              fields=["name", "message_type", "sender_type", "body_text", "text", "creation",
                                      "delivery_status", "attachments_json"], order_by="creation asc", limit=limit)
        out, delivered = [], []
        for r in rows:
            if r.message_type == "Outgoing" and r.delivery_status not in OUT_VISIBLE:
                continue  # drafts, waiting approval, failed and cancelled replies are never shown to the visitor
            if r.message_type == "Outgoing" and r.delivery_status == "Sent":
                delivered.append(r.name)
            out.append({"id": r.name, "from": "you" if r.message_type == "Incoming" else (
                "assistant" if r.sender_type == "Assistant" else "us"),
                "text": _with_rate_link(company, r.name, r.body_text or r.text or ""), "at": r.creation.isoformat() if hasattr(r.creation, "isoformat") else str(r.creation),
                "files": _files(r.attachments_json)})
        for name in delivered:  # the visitor's page now has it
            frappe.db.set_value("Sales Chat Message", name, "delivery_status", "Delivered", update_modified=False)
        return out

    def mark_seen(self, company, session_id, up_to):
        convs = self._conversations(company, session_id)
        if not convs:
            return 0
        anchor = frappe.db.get_value("Sales Chat Message", {"name": up_to, "company": company, "conversation": ["in", convs]},
                                     "creation")
        if not anchor:
            return 0
        names = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": ["in", convs],
                                                              "message_type": "Outgoing", "private": 0,
                                                              "delivery_status": ["in", ["Sent", "Delivered"]],
                                                              "creation": ["<=", anchor]}, pluck="name", limit=200)
        for name in names:
            frappe.db.set_value("Sales Chat Message", name, "delivery_status", "Read", update_modified=False)
        return len(names)

    # ---- upload tickets (short-lived, in the cache)
    def put_ticket(self, ticket, value, ttl):
        frappe.cache.set_value(TICKET_PREFIX + ticket, value, expires_in_sec=ttl)

    def get_ticket(self, ticket):
        return frappe.cache.get_value(TICKET_PREFIX + ticket)

    def pop_ticket(self, ticket):
        value = frappe.cache.get_value(TICKET_PREFIX + ticket)
        frappe.cache.delete_value(TICKET_PREFIX + ticket)
        return value


def _files(raw) -> list[dict]:
    try:
        rows = json.loads(raw or "[]")
    except ValueError:
        return []
    return [{"name": str(r.get("name") or "")[:100], "size": int(r.get("size") or 0)} for r in rows if isinstance(r, dict)][:10]


# --------------------------------------------------------------------------- services


def _receive(company, inbound):
    from reckon_sales_agent.conversations import intake

    frappe.set_user("Administrator")  # the system records a verified visitor's message for the Company
    try:
        return intake.receive_message(company, inbound)
    except Exception:
        frappe.db.rollback()
        raise


def _upload(company, name, mime, data):
    from reckon_sales_agent.conversations.channels.base import drive_upload

    return drive_upload(company, name, mime, data)


def _publish(company, event):
    from reckon_sales_agent.conversations import realtime

    realtime.publish(company, event)


def _csat(token, rating, comment):
    from reckon_sales_agent.conversations import csat

    frappe.set_user("Administrator")
    return csat.submit(token, rating, comment)


def _mail(to, subject, body):
    safe = "<div style=\"white-space:pre-wrap\">" + html.escape(body) + "</div>"
    frappe.sendmail(recipients=[to], subject=subject, message=safe, now=False, delayed=True)


def frappe_services() -> Services:
    return Services(store=FrappeStore(), receive=_receive, upload=_upload, publish=_publish, submit_csat=_csat,
                    send_mail=_mail, now=_utcnow, on_rate_limited=_count_limited, verify_captcha=_verify_captcha)


def _verify_captcha(company: str, inbox: str, answer: str) -> bool:
    """Ask the human-check provider about a visitor's answer. The secret is read here, used once, never returned or logged."""
    from frappe.utils.password import get_decrypted_password

    from reckon_sales_agent.providers import captcha

    name = frappe.db.get_value("Conv Widget Config", {"company": company, "inbox": inbox}, "name")
    secret = get_decrypted_password("Conv Widget Config", name, "turnstile_secret", raise_exception=False) if name else None
    return bool(secret) and captcha.get_verifier().verify(secret, answer)


def _count_limited(kind: str, inbox: str) -> None:
    from reckon_sales_agent.observability import conversations as observability

    observability.record_rate_limited(kind, inbox)


def _utcnow() -> datetime:
    from datetime import timezone

    return datetime.now(timezone.utc)


def _to_utc(value):
    """A record time (naive, in the site's time zone) as an aware UTC time."""
    from datetime import timezone
    from zoneinfo import ZoneInfo

    value = frappe.utils.get_datetime(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(frappe.utils.get_system_timezone()))
    return value.astimezone(timezone.utc)


def client_ip() -> str:
    """The caller's address for rate limiting: the first valid address of ``X-Forwarded-For`` (set by the proxy), else the socket's."""
    forwarded = frappe.get_request_header("X-Forwarded-For") or ""
    for part in forwarded.split(","):
        try:
            return str(ipaddress.ip_address(part.strip()))
        except ValueError:
            continue
    return str(getattr(frappe.local, "request_ip", None) or "0.0.0.0")


def ip_hash_today() -> str:
    from reckon_sales_agent.conversations.widget import abuse

    return abuse.hash_ip(client_ip(), _utcnow().strftime("%Y-%m-%d"))


__all__ = ["FrappeStore", "frappe_services", "client_ip", "ip_hash_today", "service"]
