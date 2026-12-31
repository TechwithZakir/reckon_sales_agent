"""Support assistant admin services for the Desk page: settings, knowledge sources, per-inbox mode, test console, review.

Every function takes the Company first (resolved on the server by the API) and re-checks each record against it. Settings
and sources need the ``manage_assistant`` action; turning Auto reply on needs ``enable_auto_reply`` (Company admins only),
a typed confirmation and leaves an audit entry. Business hours can never be switched off for auto replies (decision D5).
"""

from __future__ import annotations

import json

from reckon_sales_agent.contracts.errors import PermissionDenied, ValidationFailed
from reckon_sales_agent.conversations.assistant import whatsapp
from reckon_sales_agent.conversations.i18n import Msg

CONFIRM_PHRASE = "AUTO REPLY"
SOURCE_KINDS = ("Uploaded document", "Web page", "FAQ", "Knowledge item", "Help articles")
INBOX_MODES = ("Off", "Copilot only", "Draft for approval", "Auto reply")
AUTO_CHANNELS = ("Website", "Messenger", "Instagram")
TEXT_FIELDS = {"name_shown": 60, "tone": 120, "guidelines": 4000, "blocked_topics": 1000, "handoff_message": 600,
               "synonyms": 4000, "allowed_link_domains": 1000, "web_allowed_domains": 1000, "languages": 20,
               "greeting_en": 120, "greeting_bn": 120}
INT_FIELDS = {"auto_resolve_after_hours": (1, 720), "max_ai_turns_per_conversation": (0, 1000), "auto_reply_min_citations": (1, 5),
              "daily_ai_cap": (0, 100000), "human_wait_minutes": (0, 1440)}
FLAG_FIELDS = ("enabled", "copilot_enabled", "auto_resolve_enabled", "bangla_for_bd_numbers")
RETRIEVAL_MODES = ("Keyword and Claude", "All articles to Claude", "Vector search")
REVIEW_RATINGS = ("Good", "Bad", "None")
MAX_URL = 2000


def clean_settings(data: dict) -> dict:
    """The settings a person may change, checked. ``auto_reply_enabled`` is handled separately (it needs more)."""
    out: dict = {}
    for key, limit in TEXT_FIELDS.items():
        if key in data:
            text = str(data.get(key) or "").replace("\x00", "").strip()
            if len(text) > limit:
                raise ValidationFailed(Msg("That text is too long (at most {0} characters).", limit))
            out[key] = text
    for key, (low, high) in INT_FIELDS.items():
        if key in data:
            try:
                value = int(data.get(key) or 0)
            except (TypeError, ValueError):
                raise ValidationFailed("Please enter a number.") from None
            if not low <= value <= high:
                raise ValidationFailed(Msg("Please enter a number from {0} to {1}.", low, high))
            out[key] = value
    for key in FLAG_FIELDS:
        if key in data:
            out[key] = 1 if str(data.get(key)).lower() in ("1", "true", "yes") else 0
    if "banglish_reply" in data:
        if data["banglish_reply"] not in ("Bangla", "English"):
            raise ValidationFailed("Choose Bangla or English.")
        out["banglish_reply"] = data["banglish_reply"]
    if "retrieval_mode" in data:
        if data["retrieval_mode"] not in RETRIEVAL_MODES:
            raise ValidationFailed("Choose one of the ways to find articles.")
        out["retrieval_mode"] = data["retrieval_mode"]
    if "retrieval_floor" in data:
        try:
            floor = float(data.get("retrieval_floor") or 0)
        except (TypeError, ValueError):
            raise ValidationFailed("Please enter a number between 0 and 1.") from None
        if not 0 <= floor <= 1:
            raise ValidationFailed("Please enter a number between 0 and 1.")
        out["retrieval_floor"] = floor
    if "languages" in out:
        wanted = [x for x in out["languages"].replace(" ", "").split(",") if x in ("en", "bn")]
        out["languages"] = ",".join(dict.fromkeys(wanted)) or "en,bn"
    return out


def confirmation_ok(text) -> bool:
    return " ".join(str(text or "").upper().split()) == CONFIRM_PHRASE


def _frappe():
    import frappe

    return frappe


def _audit(company: str, ctx, event: str, detail: dict) -> None:
    from reckon_sales_agent.conversations import service

    service.audit(company, None, event, ctx.user, "User", detail)


# --------------------------------------------------------------------------- settings


def get_settings(company: str) -> dict:
    from reckon_sales_agent.conversations.assistant.frappe_ports import settings_dict
    from reckon_sales_agent.conversations.assistant.usage import usage_summary

    s = settings_dict(company)
    s.update(usage=usage_summary(company), auto_reply_phrase=CONFIRM_PHRASE)
    return s


def save_settings(company: str, ctx, data: dict, confirm: str | None = None) -> dict:
    from reckon_sales_agent.conversations import permissions

    frappe = _frappe()
    permissions.assert_can(ctx, "manage_assistant")
    clean = clean_settings(data)
    row = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "name")
    doc = frappe.get_doc("Conv Assistant Settings", row) if row else frappe.new_doc("Conv Assistant Settings")
    if not row:
        doc.company = company
    before = int(doc.get("auto_reply_enabled") or 0)
    if "auto_reply_enabled" in data:
        want = 1 if str(data["auto_reply_enabled"]).lower() in ("1", "true", "yes") else 0
        if want and not before:
            permissions.assert_can(ctx, "enable_auto_reply")
            if not confirmation_ok(confirm):
                raise ValidationFailed(Msg("To turn on automatic replies, type {0} to confirm.", CONFIRM_PHRASE))
        clean["auto_reply_enabled"] = want
    doc.update(clean)
    doc.flags.ignore_permissions = True
    doc.save() if row else doc.insert()
    if "auto_reply_enabled" in clean and clean["auto_reply_enabled"] != before:
        _audit(company, ctx, "auto_reply_on" if clean["auto_reply_enabled"] else "auto_reply_off", {"settings": doc.name})
    if clean.get("auto_reply_enabled") == 0 and before:
        # Switching it off must take effect everywhere: no inbox may stay on Auto reply
        for inbox in frappe.get_all("Conv Inbox", filters={"company": company, "assistant_mode": "Auto reply"}, pluck="name",
                                    limit=500):
            frappe.db.set_value("Conv Inbox", inbox, "assistant_mode", "Draft for approval")
        frappe.db.set_value("Conv Assistant Settings", doc.name, "whatsapp_json", "")      # every WhatsApp switch goes back to off
    return get_settings(company)


# --------------------------------------------------------------------------- inbox modes


def list_inbox_modes(company: str) -> list[dict]:
    frappe = _frappe()
    raw = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "whatsapp_json")
    out = []
    for r in frappe.get_all("Conv Inbox", filters={"company": company},
                            fields=["name", "title", "channel_type", "assistant_mode"], limit=200):
        item = {"id": r["name"], "title": r["title"], "channel": r["channel_type"], "mode": r["assistant_mode"] or "Off",
                "auto_possible": r["channel_type"] in AUTO_CHANNELS}
        if r["channel_type"] == "WhatsApp":      # WhatsApp has its own switches (WA4); the mode list never offers "Auto reply" here
            cfg = whatsapp.parse_config(raw, r["name"])
            item["whatsapp"] = {"auto": int(cfg.auto), "trust_new": int(cfg.trust_new), "dry_run": int(cfg.dry_run)}
        out.append(item)
    return out


def set_whatsapp_inbox(company: str, ctx, inbox: str, auto: bool, trust_new: bool, dry_run: bool) -> dict:
    """The owner's switches for automatic replies on one WhatsApp inbox. Turning ``auto`` on needs the owner's right to enable
    automatic replies and the Company switch to be on; turning it off puts the inbox back to drafts for approval."""
    from reckon_sales_agent.conversations import permissions

    frappe = _frappe()
    permissions.assert_can(ctx, "manage_assistant")
    row = frappe.db.get_value("Conv Inbox", inbox, ["company", "channel_type"], as_dict=True)
    if not row or row["company"] != company:
        raise PermissionDenied("You do not have access to that inbox.")
    if row["channel_type"] != "WhatsApp":
        raise ValidationFailed("These switches are only for WhatsApp inboxes.")
    name = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "name")
    raw = frappe.db.get_value("Conv Assistant Settings", name, "whatsapp_json") if name else ""
    before = whatsapp.parse_config(raw, inbox)
    after = whatsapp.InboxConfig(auto=bool(auto), trust_new=bool(trust_new) and bool(auto), dry_run=bool(dry_run))
    if (after.auto and not before.auto) or (after.trust_new and not before.trust_new) or (before.dry_run and not after.dry_run):
        permissions.assert_can(ctx, "enable_auto_reply")      # anything that makes it freer is the owner's call
    if after.auto:
        if not frappe.db.get_value("Conv Assistant Settings", {"company": company}, "auto_reply_enabled"):
            raise ValidationFailed("Turn on automatic replies in the assistant settings first.")
    if not name:
        doc = frappe.new_doc("Conv Assistant Settings")
        doc.company = company
        doc.flags.ignore_permissions = True
        doc.insert()
        name = doc.name
    frappe.db.set_value("Conv Assistant Settings", name, "whatsapp_json", whatsapp.dump_config(raw, inbox, after))
    frappe.db.set_value("Conv Inbox", inbox, "assistant_mode", "Auto reply" if after.auto else "Draft for approval")
    _audit(company, ctx, "whatsapp_auto_reply_switches", {"inbox": inbox, "auto": int(after.auto), "trust_new": int(after.trust_new),
                                                          "dry_run": int(after.dry_run)})
    return {"auto": int(after.auto), "trust_new": int(after.trust_new), "dry_run": int(after.dry_run)}


def set_inbox_mode(company: str, ctx, inbox: str, mode: str) -> None:
    from reckon_sales_agent.conversations import permissions

    frappe = _frappe()
    permissions.assert_can(ctx, "manage_assistant")
    if mode not in INBOX_MODES:
        raise ValidationFailed("Choose one of the modes in the list.")
    row = frappe.db.get_value("Conv Inbox", inbox, ["company", "channel_type"], as_dict=True)
    if not row or row["company"] != company:
        raise PermissionDenied("You do not have access to that inbox.")
    if mode == "Auto reply":
        permissions.assert_can(ctx, "enable_auto_reply")
        if row["channel_type"] == "WhatsApp":
            raise ValidationFailed("Use the WhatsApp switches under this inbox to turn on automatic replies.")
        if row["channel_type"] not in AUTO_CHANNELS:
            raise ValidationFailed("Automatic replies are not available on this kind of inbox. Use drafts for approval.")
        if not frappe.db.get_value("Conv Assistant Settings", {"company": company}, "auto_reply_enabled"):
            raise ValidationFailed("Turn on automatic replies in the assistant settings first.")
    if row["channel_type"] == "WhatsApp" and mode != "Auto reply":      # leaving Auto reply switches the WhatsApp reply-by-itself off too
        name = frappe.db.get_value("Conv Assistant Settings", {"company": company}, "name")
        if name:
            raw = frappe.db.get_value("Conv Assistant Settings", name, "whatsapp_json")
            cfg = whatsapp.parse_config(raw, inbox)
            frappe.db.set_value("Conv Assistant Settings", name, "whatsapp_json",
                                whatsapp.dump_config(raw, inbox, whatsapp.InboxConfig(False, False, cfg.dry_run)))
    frappe.db.set_value("Conv Inbox", inbox, "assistant_mode", mode)
    _audit(company, ctx, "inbox_assistant_mode", {"inbox": inbox, "mode": mode})


# --------------------------------------------------------------------------- knowledge sources


def list_sources(company: str) -> list[dict]:
    frappe = _frappe()
    rows = frappe.get_all("Conv Knowledge Source", filters={"company": company},
                          fields=["name", "title", "source_type", "status", "chunk_count", "last_indexed_at", "error",
                                  "source_url", "language", "help_portal", "file_name", "stale", "stale_since", "embedding_state",
                                  "refresh_days"],
                          order_by="modified desc", limit=300)
    from reckon_sales_agent.conversations.assistant.knowledge import source_state

    return [{**{"state": s["state"], "state_tone": s["tone"], "state_text": s["text"],
                                                        "state_template": s["template"], "state_args": s["args"]}, **{
             "id": r["name"], "title": r["title"], "kind": r["source_type"], "status": r["status"],
             "chunks": int(r["chunk_count"] or 0), "last_indexed_at": str(r["last_indexed_at"] or ""),
             "error": r["error"] or "", "url": r["source_url"] or "", "language": r["language"] or "",
             "portal": r["help_portal"] or "", "file_name": r["file_name"] or "", "stale": bool(r.get("stale")),
             "meaning": r.get("embedding_state") or "Not used"}} for r in rows
            for s in [source_state(r)]]


def knowledge_overview(company: str, ctx) -> dict:
    """The knowledge numbers for the Support assistant page, in plain words. Needs the ``manage_assistant`` right."""
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant import knowledge

    permissions.assert_can(ctx, "manage_assistant")
    return knowledge.plain_summary(knowledge.knowledge_summary(company))


def _queue_index(company: str, source: str) -> None:
    _frappe().enqueue("reckon_sales_agent.conversations.assistant.knowledge.index_source", queue="long", company=company,
                      source=source, enqueue_after_commit=True, job_id=f"kb-index:{source}", deduplicate=True)


def crawl_website(company: str, ctx, url: str, limit: int = 25, discover=None) -> dict:
    """Add every public page of a website as a "Web page" source (pages already added are skipped)."""
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant import knowledge
    from reckon_sales_agent.conversations.helpcenter.render import url_host

    frappe = _frappe()
    permissions.assert_can(ctx, "manage_assistant")
    url = str(url or "").strip()
    if not url.lower().startswith("https://") or len(url) > MAX_URL:
        raise ValidationFailed("Use the full address of a public page, starting with https://.")
    allowed = str(frappe.db.get_value("Conv Assistant Settings", {"company": company}, "web_allowed_domains") or "")
    if url_host(url) not in {h.strip().lower() for h in allowed.replace(",", "\n").splitlines() if h.strip()}:
        raise ValidationFailed("Add this website to 'Websites the assistant may read' in the settings first.")
    try:
        limit = int(limit or 25)
    except (TypeError, ValueError):
        raise ValidationFailed("Please enter a number.") from None
    pages = (discover or knowledge.discover_pages)(url, limit)
    have = {str(r or "").rstrip("/") for r in frappe.get_all(
        "Conv Knowledge Source", filters={"company": company, "source_type": "Web page"}, pluck="source_url", limit=2000)}
    new = [p for p in pages if p.rstrip("/") not in have]
    for page in new:
        add_source(company, ctx, "Web page", {"url": page})
    return {"added": len(new), "skipped": len(pages) - len(new)}


def add_source(company: str, ctx, kind: str, data: dict, upload: tuple[str, str, bytes] | None = None,
               store=None) -> str:
    """Create a knowledge source and queue its indexing. ``upload`` is (file name, mime, bytes) read from the request."""
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant import knowledge

    frappe = _frappe()
    permissions.assert_can(ctx, "manage_assistant")
    if kind not in SOURCE_KINDS:
        raise ValidationFailed("Choose what kind of source to add.")
    title = " ".join(str(data.get("title") or "").split())[:140]
    language = data.get("language") if data.get("language") in ("en", "bn") else None
    values: dict = {"doctype": "Conv Knowledge Source", "company": company, "source_type": kind, "status": "Processing",
                    "language": language}
    if kind == "Uploaded document":
        if not upload:
            raise ValidationFailed("Choose a file to upload.")
        file_name, mime, content = upload
        knowledge.validate_document(file_name, len(content))
        from reckon_sales_agent.conversations.assistant.frappe_ports import DriveDocumentStore

        values.update(title=title or file_name[:140], file_name=file_name[:140],
                      drive_file_id=(store or DriveDocumentStore()).put(company, file_name, mime, content))
    elif kind == "Web page":
        url = str(data.get("url") or "").strip()
        if not url.lower().startswith("https://") or len(url) > MAX_URL:
            raise ValidationFailed("Use the full address of a public page, starting with https://.")
        values.update(title=title or url[:140], source_url=url)
    elif kind == "FAQ":
        question, answer = " ".join(str(data.get("question") or "").split())[:300], str(data.get("answer") or "").strip()
        if not question or not answer:
            raise ValidationFailed("Write both the question and the answer.")
        if len(answer) > 4000:
            raise ValidationFailed("Keep the answer under 4,000 characters.")
        values.update(title=question[:140], faq_answer=answer)
    elif kind == "Help articles":
        portal = str(data.get("portal") or "").strip()
        if not portal or frappe.db.get_value("Help Portal", portal, "company") != company:
            raise ValidationFailed("Choose one of your help centers.")
        existing = knowledge.help_source(company, portal)
        if existing:
            return existing
        values.update(title=title or "Help center articles", help_portal=portal, status="Active")
    else:   # Knowledge item
        existing = frappe.db.get_value("Conv Knowledge Source", {"company": company, "source_type": "Knowledge item"}, "name")
        if existing:
            return existing
        values.update(title="Approved knowledge items")
    doc = frappe.get_doc(values)
    doc.flags.ignore_permissions = True
    doc.insert()
    _queue_index(company, doc.name)
    return doc.name


def reindex(company: str, ctx, source: str) -> None:
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant import knowledge

    permissions.assert_can(ctx, "manage_assistant")
    knowledge._source_doc(company, source)
    _queue_index(company, source)


def set_paused(company: str, ctx, source: str, paused: bool) -> None:
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant import knowledge

    permissions.assert_can(ctx, "manage_assistant")
    doc = knowledge._source_doc(company, source)
    doc.db_set("status", "Paused" if paused else "Processing")
    if paused:
        knowledge.remove_chunks(company, source)
    else:
        _queue_index(company, source)


def delete_source(company: str, ctx, source: str) -> None:
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant import knowledge

    permissions.assert_can(ctx, "manage_assistant")
    knowledge.remove_source(company, source)


# --------------------------------------------------------------------------- test console


class PlaygroundPorts:
    """The real ports with the conversation facts replaced by a test question: no conversation, no sending, nothing
    stored. The assistant is treated as on and the mode as 'draft' so the person sees what customers would get."""

    def __init__(self, company: str, question: str, base):
        self.company, self.question, self.base = company, question, base
        self.recorded: dict = {}

    def load(self, message: str):
        from frappe.utils import get_url

        from reckon_sales_agent.conversations.assistant.frappe_ports import (
            allowed_hosts,
            settings_dict,
        )
        from reckon_sales_agent.conversations.assistant.graph import Context

        settings = settings_dict(self.company)
        settings["enabled"] = 1
        return Context(settings=settings, inbox_mode="Draft for approval", channel="Website", channel_allows_auto=False,
                       question=self.question, allowed_hosts=allowed_hosts(self.company, settings), base_url=get_url())

    def search(self, query: str, language: str, k: int):
        return self.base.search(query, language, k)

    def runner(self):
        return self.base.runner()

    def record(self, **fields) -> str:
        self.recorded = fields
        return ""


def playground(company: str, ctx, question: str, ports=None) -> dict:
    """Answer a test question exactly as the assistant would, and show which sources it used. Nothing is sent or saved."""
    from reckon_sales_agent.conversations import permissions
    from reckon_sales_agent.conversations.assistant import graph
    from reckon_sales_agent.conversations.assistant.frappe_ports import FrappePorts
    from reckon_sales_agent.conversations.assistant.policy import reason_text

    permissions.assert_can(ctx, "manage_assistant")
    text = " ".join(str(question or "").split())[:500]
    if len(text) < 3:
        raise ValidationFailed("Type a question a customer might ask.")
    base = FrappePorts(company, "")
    port = ports or PlaygroundPorts(company, text, base)
    result = graph.run_answer(company, "", "", "playground", port)
    shown = {"auto": "Would be sent", "draft": "Would wait for approval", "handoff": "Would go to a person",
             "block": "Would not answer"}[result.decision.outcome]
    return {"outcome": shown, "answer": result.text, "language": result.language,
            "why": [reason_text(r) for r in result.decision.reasons],
            "sources": [{"title": c.title, "score": round(c.score, 2)} for c in result.citations],
            "found": [{"title": p.title, "heading": p.heading, "score": round(p.score, 2)} for p in
                      getattr(base, "last_passages", [])][:6],
            "checks": str(port.recorded.get("verification_issues") or "") if hasattr(port, "recorded") else ""}


# --------------------------------------------------------------------------- review of assistant answers


def list_answers(company: str, decision: str | None = None, unreviewed: bool = False, limit: int = 30) -> list[dict]:
    frappe = _frappe()
    filters: dict = {"company": company}
    if decision in ("Sent", "Drafted", "Handed off", "Blocked"):
        filters["decision"] = decision
    if unreviewed:
        filters["agent_review"] = ["in", ["", "None"]]
    rows = frappe.get_all("Conv AI Answer", filters=filters,
                          fields=["name", "conversation", "mode", "question_text", "answer_text", "citations_json", "decision",
                                  "decision_reason", "agent_review", "review_note", "creation", "language"],
                          order_by="creation desc", limit=max(1, min(int(limit or 30), 100)))
    out = []
    for r in rows:
        try:
            cites = [{"title": c.get("title") or c.get("ref_name"), "ref": c.get("ref_name")}
                     for c in json.loads(r["citations_json"] or "[]")]
        except (ValueError, TypeError, AttributeError):
            cites = []
        out.append({"id": r["name"], "conversation": r["conversation"], "question": r["question_text"] or "",
                    "answer": r["answer_text"] or "", "decision": r["decision"], "reason": r["decision_reason"] or "",
                    "review": r["agent_review"] or "None", "note": r["review_note"] or "", "sources": cites,
                    "when": str(r["creation"]), "language": r["language"] or ""})
    return out


def review_answer(company: str, ctx, answer: str, rating: str, note: str = "") -> None:
    from reckon_sales_agent.conversations import permissions

    frappe = _frappe()
    permissions.assert_can(ctx, "reply")
    if rating not in REVIEW_RATINGS:
        raise ValidationFailed("Choose Good or Bad.")
    row = frappe.db.get_value("Conv AI Answer", answer, ["company", "conversation"], as_dict=True)
    if not row or row["company"] != company:
        raise PermissionDenied("You do not have access to that answer.")
    if row["conversation"]:
        permissions.assert_can(ctx, "view", row["conversation"])
    frappe.db.set_value("Conv AI Answer", answer, {"agent_review": rating, "review_note": " ".join(str(note or "").split())[:300]},
                        update_modified=False)
