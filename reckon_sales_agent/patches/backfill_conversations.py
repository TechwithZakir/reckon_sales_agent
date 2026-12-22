"""Backfill for Conversations (design 19, owner decision D13: one conversation per lead).

For every Company that has chat history:

1. a default inbox per channel in use (Website from the old ``webchat_*`` settings, Messenger and Instagram from the
   connected Page and account, WhatsApp, Email, and a plain one for anything else); the old widget key is kept in the
   Website inbox's ``external_ref`` so the widget sprint can link it, and the old endpoints keep working untouched;
2. each existing Sales Conversation gets its ``display_id`` (per Company, in creation order), its inbox, thread key,
   last activity time and preview, and the waiting time when the lead wrote last;
3. each Sales Chat Message gets its conversation, type, sender and delivery state.

A lead with chat messages but no conversation gets one (step 0). Idempotent: every step only fills what is still empty, so a second run changes nothing. Safe to rehearse on a copy of
production data. Nothing is deleted. Messages without a lead cannot be placed in a conversation and are only counted.
"""

from __future__ import annotations

CHANNEL_INBOX = {"Web Chat": "Website", "Messenger": "Messenger", "Instagram": "Instagram", "WhatsApp": "WhatsApp",
                 "Email": "Email", "SMS": "API", "Voice": "API"}
INBOX_TITLE = {"Website": "Website chat", "Messenger": "Facebook Messenger", "Instagram": "Instagram",
               "WhatsApp": "WhatsApp", "Email": "Email", "API": "Other messages"}
BATCH = 500


def inbox_type_for(message_channel: str | None) -> str:
    """Pure: the inbox channel for an old message channel name."""
    return CHANNEL_INBOX.get(message_channel or "", "Website")


def missing_prospects(with_messages, with_conversation) -> list[str]:
    """Pure: the leads that have chat messages but no conversation yet, in a stable order."""
    return sorted(set(with_messages) - set(with_conversation))


def message_fields(direction: str | None) -> dict:
    """Pure: the new fields an old message gets from its direction."""
    if direction == "Out":
        return {"message_type": "Outgoing", "sender_type": "Agent", "delivery_status": "Sent"}
    return {"message_type": "Incoming", "sender_type": "Contact"}


def execute() -> dict:
    import frappe

    if not frappe.db.exists("DocType", "Conv Inbox"):
        return {}
    summary = {"companies": 0, "inboxes": 0, "created": 0, "conversations": 0, "messages": 0, "orphan_messages": 0, "labels": 0}
    companies = set(frappe.get_all("Sales Conversation", pluck="company", distinct=True, limit=100000))
    companies |= set(frappe.get_all("Sales Chat Message", pluck="company", distinct=True, limit=100000))
    for company in sorted(c for c in companies if c):
        summary["companies"] += 1
        inboxes = _inboxes(company, summary)
        _create_missing_conversations(company, summary)
        _conversations(company, inboxes, summary)
        _tags_to_labels(company, summary)
        _messages(company, summary)
        frappe.db.commit()
    return summary


def _inboxes(company: str, summary: dict) -> dict[str, str]:
    """{channel type: inbox name}: reuse an existing default or create it."""
    import frappe

    found = {r.channel_type: r.name for r in frappe.get_all(
        "Conv Inbox", filters={"company": company}, fields=["name", "channel_type"], order_by="creation asc", limit=500)[::-1]}
    used = {inbox_type_for(c) for c in frappe.get_all("Sales Chat Message", filters={"company": company}, pluck="channel",
                                                      distinct=True, limit=50)}
    used |= {inbox_type_for(c) for c in frappe.get_all("Sales Conversation", filters={"company": company},
                                                       pluck="last_channel", distinct=True, limit=50)}
    settings = frappe.db.get_value("Sales Agent Settings", company, ["webchat_enabled", "webchat_key", "webchat_title"],
                                   as_dict=True)
    if settings and settings.webchat_enabled:
        used.add("Website")
    if not used and not found and frappe.db.exists("Sales Conversation", {"company": company, "inbox": ["is", "not set"]}):
        used.add("Email")  # old conversations need somewhere to go even when nothing says which channel they came by
    for channel_type in sorted(used):
        if channel_type in found:
            continue
        from reckon_sales_agent.conversations.intake import ensure_agent_status, legacy_assignment

        strategy, agents = legacy_assignment(company)
        ensure_agent_status(company, agents)
        doc = {"doctype": "Conv Inbox", "company": company, "title": INBOX_TITLE[channel_type],
               "channel_type": channel_type, "enabled": 1, "auto_assignment": strategy, "visibility_mode": "All members",
               "reopen_window_hours": 72, "assistant_mode": "Off"}
        if channel_type == "Website" and settings:
            doc["external_ref"] = settings.webchat_key or None
            doc["title"] = (settings.webchat_title or INBOX_TITLE["Website"])[:140]
        members = frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1}, pluck="user",
                                 limit=500) if frappe.db.exists("DocType", "Tenant User Assignment") else []
        doc["members"] = [{"user": u} for u in sorted(set(members))]
        found[channel_type] = frappe.get_doc(doc).insert(ignore_permissions=True).name
        summary["inboxes"] += 1
    return found


def _create_missing_conversations(company: str, summary: dict) -> None:
    """The old desk made a conversation only when a person or a rule touched a lead, so leads that wrote in before that
    have chat messages and no conversation. Home counted them (it reads the messages); the Inbox lists conversations, so
    it showed none. One conversation is made per such lead of this Company; the steps after this fill its inbox, number,
    activity time, preview and waiting time, and ``_messages`` links its messages. Leads of another Company are skipped."""
    import frappe

    wanted = frappe.get_all("Sales Chat Message", filters={"company": company, "prospect": ["is", "set"]},
                            pluck="prospect", distinct=True, limit=1000000)
    have = frappe.get_all("Sales Conversation", filters={"company": company, "prospect": ["is", "set"]},
                          pluck="prospect", limit=1000000)
    for prospect in missing_prospects(wanted, have):
        title = frappe.db.get_value("Sales Prospect", {"name": prospect, "company": company}, "business_name")
        if title is None:
            continue
        frappe.get_doc({"doctype": "Sales Conversation", "company": company, "prospect": prospect,
                        "title": (title or prospect)[:140], "status": "Open"}).insert(ignore_permissions=True)
        summary["created"] += 1


def _conversations(company: str, inboxes: dict[str, str], summary: dict) -> None:
    import frappe

    top = frappe.get_all("Sales Conversation", filters={"company": company, "display_id": [">", 0]}, fields=["display_id"],
                         order_by="display_id desc", limit=1)
    next_id = int(top[0].display_id) + 1 if top else 1
    rows = frappe.get_all("Sales Conversation", filters={"company": company}, fields=[
        "name", "prospect", "display_id", "inbox", "last_channel", "last_inbound_at", "last_activity_at", "source_channel_ref",
        "waiting_since", "last_message_preview", "status", "creation"], order_by="creation asc, name asc", limit=1000000)
    for index, row in enumerate(rows, 1):
        updates = {}
        if not row.display_id:
            updates["display_id"] = next_id
            next_id += 1
        last = frappe.get_all("Sales Chat Message", filters={"company": company, "prospect": row.prospect},
                              fields=["direction", "sent_at", "text", "body_text", "contact_id", "channel"],
                              order_by="sent_at desc", limit=1) if row.prospect else []
        latest = last[0] if last else None
        if not row.inbox:
            channel = (latest.channel if latest else None) or row.last_channel
            updates["inbox"] = inboxes.get(inbox_type_for(channel)) or next(iter(inboxes.values()), None)
        if not row.source_channel_ref and latest and latest.contact_id:
            updates["source_channel_ref"] = latest.contact_id[:140]
        if not row.last_activity_at:
            updates["last_activity_at"] = (latest.sent_at if latest else None) or row.last_inbound_at or row.creation
        if not row.last_message_preview and latest:
            from reckon_sales_agent.conversations.messages import preview_text

            updates["last_message_preview"] = preview_text(latest.body_text or latest.text or "")
        if latest and latest.direction == "In" and not row.waiting_since and row.status in ("Open", "Pending"):
            updates["waiting_since"] = latest.sent_at
        if updates:
            frappe.db.set_value("Sales Conversation", row.name, updates, update_modified=False)
            summary["conversations"] += 1
        if index % BATCH == 0:
            frappe.db.commit()


def _tags_to_labels(company: str, summary: dict) -> None:
    """The old desk kept Frappe tags (``_user_tags``) on a conversation; each tag becomes a label of the Company and is put
    on the same conversation. Safe to run again: a label and a link are only made when missing. The tags stay as they were."""
    import frappe

    if not frappe.db.exists("DocType", "Conv Label") or not frappe.db.has_column("Sales Conversation", "_user_tags"):
        return
    known = {(row.title or "").strip().lower(): row.name for row in frappe.get_all(
        "Conv Label", filters={"company": company}, fields=["name", "title"], limit=100000)}
    for row in frappe.get_all("Sales Conversation", filters={"company": company, "_user_tags": ["is", "set"]},
                              fields=["name", "_user_tags"], limit=1000000):
        for tag in [t.strip() for t in str(row._user_tags or "").split(",") if t.strip()][:20]:
            key = tag[:40].lower()
            if key not in known:
                known[key] = frappe.get_doc({"doctype": "Conv Label", "company": company, "title": tag[:40], "colour": "blue",
                                             "show_on_sidebar": 1}).insert(ignore_permissions=True).name
                summary["labels"] += 1
            if not frappe.db.exists("Conv Conversation Label", {"company": company, "conversation": row.name, "label": known[key]}):
                frappe.get_doc({"doctype": "Conv Conversation Label", "company": company, "conversation": row.name,
                                "label": known[key]}).insert(ignore_permissions=True)
                titles = [t for t in (frappe.db.get_value("Conv Label", x, "title") for x in frappe.get_all(
                    "Conv Conversation Label", filters={"company": company, "conversation": row.name}, pluck="label", limit=50)) if t]
                frappe.db.set_value("Sales Conversation", row.name, "labels_text", ", ".join(titles)[:1000], update_modified=False)


def _messages(company: str, summary: dict) -> None:
    import frappe

    by_prospect = {r.prospect: r.name for r in frappe.get_all(
        "Sales Conversation", filters={"company": company, "prospect": ["is", "set"]}, fields=["name", "prospect"],
        order_by="creation asc", limit=1000000)[::-1]}
    pending = frappe.get_all("Sales Chat Message", filters={"company": company, "conversation": ["is", "not set"]},
                             fields=["name", "prospect", "direction", "text"], limit=1000000)
    for index, row in enumerate(pending, 1):
        conversation = by_prospect.get(row.prospect)
        if not conversation:
            summary["orphan_messages"] += 1
            continue
        frappe.db.set_value("Sales Chat Message", row.name, {
            "conversation": conversation, "body_text": row.text, **message_fields(row.direction), "private": 0},
            update_modified=False)
        summary["messages"] += 1
        if index % BATCH == 0:
            frappe.db.commit()
