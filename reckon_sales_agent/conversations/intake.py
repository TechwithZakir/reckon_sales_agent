"""The only way a customer message enters a conversation (dedupe, contact, conversation, store). Owner: CA1.

Steps (design 5.1): 1 dedupe on (Company, channel, external id); 2 find or create the contact from verified identity
only; 3 find, reopen or create the conversation (under the Company lock); 4 store the message. Steps 1 to 4 decide the
result; once the message is stored, steps 5 to 7 (rules, assignment, SLA, notifications, realtime, assistant) each run in
their own savepoint and a failure there is logged (ids only) and never loses the message.
"""

from __future__ import annotations

import hashlib

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations.types import InboundMessage, ReceiveResult

MAX_TEXT = 10000
MAX_ID = 140
KEEP_RAW_KINDS = ("Comment",)  # a Meta comment id is also the address of the one private reply, so it stays readable


def idem_key(company: str, channel: str, external_id: str) -> str:
    """The value stored in ``Sales Chat Message.external_id`` (a site-wide unique column): the Company is part of it,
    so two Companies can never collide and one can never see the other's ids."""
    digest = hashlib.sha256(f"{company}\x1f{channel}\x1f{external_id}".encode()).hexdigest()[:40]
    return f"c1:{digest}"


def _safe(step: str, conversation: str, fn) -> None:
    """Run one later step in a savepoint; log ids only on failure; never raise."""
    import frappe

    point = f"conv_{step}"
    try:
        frappe.db.savepoint(point)
        fn()
    except Exception:
        try:
            frappe.db.rollback(save_point=point)
        except Exception:
            pass
        frappe.log_error(title=f"Conversation step failed: {step}", message=f"conversation {conversation}")


def _contact(company: str, inbound: InboundMessage, message_channel: str) -> str:
    """The Sales Prospect for this sender. Only a verified identity may match an existing lead by email or phone."""
    from reckon_sales_agent.agents.chat import _prospect_for

    trusted = inbound.verified_identity and message_channel != "Web Chat"
    prospect = _prospect_for(company, message_channel, inbound.sender_ref[:MAX_ID],
                             (inbound.sender_name or "")[:80] or None, inbound.sender_email if trusted else None,
                             inbound.sender_phone if trusted else None)
    return prospect.name


def receive_message(company: str, inbound: InboundMessage) -> ReceiveResult:
    import frappe

    from reckon_sales_agent.conversations import messages, service

    if inbound.channel not in service.CHANNELS:
        raise ValidationFailed("This channel is not supported.")
    external = str(inbound.external_id or "").strip()
    thread = str(inbound.thread_ref or "").strip()
    sender = str(inbound.sender_ref or "").strip()
    if not external or len(external) > MAX_ID or not thread or not sender:
        raise ValidationFailed("The message is missing its identifiers.")
    text = messages.clean_text(inbound.text, MAX_TEXT)
    if not text and not inbound.attachments:
        raise ValidationFailed("The message is empty.")
    inbox = service.own(company, "Conv Inbox", inbound.inbox, ["name", "channel_type", "enabled", "assistant_mode",
                                                               "external_ref", "csat_enabled"])
    if inbox.channel_type != inbound.channel:
        raise ValidationFailed("This message does not belong to this inbox.")
    if not inbox.enabled:
        raise ValidationFailed("This inbox is turned off.")
    message_channel = service.MESSAGE_CHANNEL[inbound.channel]
    kind = "Comment" if inbound.meta.get("kind") == "Comment" else "Message"
    stored_id = external[:MAX_ID] if kind in KEEP_RAW_KINDS else idem_key(company, inbound.channel, external)

    # 1. dedupe (the legacy raw id is also looked up inside this Company and channel, for rows from before this build)
    found = frappe.db.get_value("Sales Chat Message", {"company": company, "external_id": ["in", [stored_id, external]],
                                                       "channel": message_channel}, ["name", "conversation"], as_dict=True)
    if found:
        return ReceiveResult(conversation=found.conversation or "", message=None, created_conversation=False, duplicate=True)

    # 2 and 3
    prospect = _contact(company, inbound, message_channel)
    conversation, created, reopened = service.find_or_open(company, inbound.inbox, prospect, thread, inbound.channel,
                                                           inbound.at)
    first = created or not frappe.db.exists("Sales Chat Message", {"company": company, "conversation": conversation,
                                                                    "message_type": "Incoming"})

    # 4. store. A concurrent duplicate hits the unique key and is answered as a duplicate.
    html = messages.sanitise_html(inbound.html) if inbound.html else None
    try:
        doc = frappe.get_doc({
            "doctype": "Sales Chat Message", "company": company, "conversation": conversation, "prospect": prospect,
            "channel": message_channel, "direction": "In", "kind": kind, "sent_at": service.to_site(inbound.at),
            "contact_id": sender[:MAX_ID], "account_id": (inbound.meta.get("account_id") or inbox.external_ref or None),
            "external_id": stored_id, "post_id": inbound.meta.get("post_id"),
            "contact_name": (inbound.sender_name or "")[:140] or None, "text": text, "body_text": text, "body_html": html,
            "content_language": (inbound.language or None), "message_type": "Incoming", "sender_type": "Contact",
            "private": 0, "attachments_json": messages.attachments_json(inbound.attachments)}).insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        again = frappe.db.get_value("Sales Chat Message", {"company": company, "external_id": stored_id},
                                    ["conversation"], as_dict=True)
        return ReceiveResult(conversation=again.conversation if again else conversation, message=None,
                             created_conversation=False, duplicate=True)

    status = frappe.db.get_value("Sales Conversation", conversation, "status")
    updates = {"last_inbound_at": service.to_site(inbound.at), "last_activity_at": service.to_site(inbound.at),
               "last_message_preview": messages.preview_text(text) or "[attachment]",
               "unread_for_agent": int(frappe.db.get_value("Sales Conversation", conversation, "unread_for_agent") or 0) + 1,
               "last_channel": message_channel, "snoozed_until": None}
    if not frappe.db.get_value("Sales Conversation", conversation, "waiting_since"):
        updates["waiting_since"] = service.to_site(inbound.at)
    if status in ("Pending", "Snoozed"):
        updates["status"] = "Open"
    frappe.db.set_value("Sales Conversation", conversation, updates)
    message = doc.name
    result = ReceiveResult(conversation=conversation, message=message, created_conversation=created, duplicate=False)

    # 5 to 7: each step on its own; the stored message stays whatever happens here.
    _safe("audit", conversation, lambda: service.audit(
        company, conversation, "conversation_created" if created else ("conversation_reopened" if reopened
                                                                         else "message_received"),
        None, "System", {"channel": inbound.channel, "inbox": inbound.inbox}) if (created or reopened) else None)
    _safe("consent", conversation, lambda: _consent(company, prospect, inbound, text))
    _safe("sla", conversation, lambda: _start_sla(company, conversation, created, first, inbound))
    _safe("legacy", conversation, lambda: _legacy_side_effects(company, prospect, message_channel, external, text, doc,
                                                                inbound))
    _safe("rules", conversation, lambda: _run_rules(company, conversation, message, created, reopened))
    _safe("assign", conversation, lambda: _assign(company, conversation))
    _safe("notify", conversation, lambda: _notify_owner(company, conversation, created))
    _safe("realtime", conversation, lambda: service._publish(
        company, conversation, inbound.inbox, "conversation_created" if created else "message_created"))
    _safe("assistant", conversation, lambda: _assistant(company, conversation, message, inbox.assistant_mode,
                                                       inbound.meta.get("audio")))
    return result


def _consent(company: str, prospect: str, inbound: InboundMessage, text: str) -> None:
    """A tick in the website chat is consent (with the wording version); a plain STOP or UNSUBSCRIBE withdraws it."""
    from reckon_sales_agent.conversations import attributes

    if attributes.is_stop_keyword(text):
        attributes.record_consent(company, prospect, "Withdrawn", None, "system")
    elif inbound.meta.get("consent_given"):
        attributes.record_consent(company, prospect, "Given", inbound.meta.get("consent_text_version"), "system")


def _start_sla(company: str, conversation: str, created: bool, first: bool, inbound: InboundMessage) -> None:
    from reckon_sales_agent.conversations import sla

    if created or first:
        sla.start_clocks(company, conversation, inbound.at)


def _run_rules(company: str, conversation: str, message: str, created: bool, reopened: bool) -> None:
    from reckon_sales_agent.conversations import rules

    if created:
        rules.run(company, "Conversation created", conversation, message)
    elif reopened:
        rules.run(company, "Conversation reopened", conversation, message)
    rules.run(company, "Message created", conversation, message)


def _assign(company: str, conversation: str) -> None:
    from reckon_sales_agent.conversations import assignment

    assignment.auto_assign(company, conversation)


def _notify_owner(company: str, conversation: str, created: bool) -> None:
    """Every new customer message reaches the people who look after the chat: the bell, and through it their phones (the
    Aura app pushes each notification to installed PWAs). Its owner; with none, the inbox's people; with none, the managers."""
    import frappe

    from reckon_sales_agent.agents.digest import managers
    from reckon_sales_agent.conversations import assignment, notify
    from reckon_sales_agent.usage import get_settings

    row = frappe.db.get_value("Sales Conversation", conversation, ["assigned_to", "inbox"], as_dict=True) or {}
    owner = row.get("assigned_to")
    if owner:
        users = [owner]
    else:
        team = frappe.db.get_value("Conv Inbox", row.get("inbox"), "default_team")
        users = assignment._members(company, row.get("inbox"), team) or managers(company, get_settings(company))
    for user in users[:50]:
        if created:
            notify.notify(company, user, "new_message", conversation, "A new customer started a chat", email="new_chat")
        else:
            notify.notify(company, user, "new_message", conversation, "New message in a customer chat")


def _assistant(company: str, conversation: str, message: str, inbox_mode: str | None, audio: dict | None = None) -> None:
    import frappe

    from reckon_sales_agent.conversations import service

    if inbox_mode in (None, "", "Off") or frappe.db.get_value("Sales Conversation", conversation, "ai_mode") == "Human only":
        return
    if audio:  # put the voice note into words first; the job then asks the assistant
        from reckon_sales_agent import job_guard

        job_guard.enqueue_for_company("reckon_sales_agent.conversations.assistant.hear.hear", company, frappe=frappe,
                                      queue="default", job_id=f"hear:{message}", deduplicate=True, enqueue_after_commit=True,
                                      conversation=conversation, message=message, audio=audio)
        return
    service.request_assistant(company, conversation, message)


def _legacy_side_effects(company: str, prospect: str, channel: str, external: str, text: str, doc, inbound) -> None:
    """What ``agents.chat.receive_chat`` always did that other parts of the app still read: the received event used by
    campaign reply statistics, the audit line, and the old live-inbox event (kept until the new desk ships)."""
    import frappe

    from reckon_sales_agent.agents.inbox_events import notify_inbox
    from reckon_sales_agent.agents.omni import conversations_campaign, member_for
    from reckon_sales_agent.usage import log_activity

    campaign = conversations_campaign(company)
    frappe.get_doc({
        "doctype": "Sales Communication Event", "company": company, "event_type": "received", "campaign": campaign,
        "member": member_for(company, campaign, frappe.get_doc("Sales Prospect", prospect)), "channel": channel,
        "event_time": doc.sent_at, "provider_message_id": external[:140],
        "idempotency_key": f"received:chat:{company}:{external}"[:140], "detail": text[:500]}).insert(
        ignore_permissions=True)
    log_activity(company, "chat_received", frappe.get_doc("Sales Prospect", prospect), f"{channel} message received",
                 actor_type="system", agent="Conversations")
    notify_inbox(company, prospect)


INBOX_TITLES = {"Website": "Website chat", "Messenger": "Facebook Messenger", "Instagram": "Instagram",
                "WhatsApp": "WhatsApp", "Email": "Email", "Telegram": "Telegram", "API": "API"}


PAGE_PLATFORMS = {"Messenger": "Facebook Page", "Instagram": "Instagram"}


def default_inbox(company: str, channel_type: str, external_ref: str | None = None) -> str:
    """The Company's inbox for a channel (matching ``external_ref`` when it has one), created on first use so a message
    from an already-connected channel is never dropped. Created under the Company lock: two messages make one inbox."""
    import frappe


    rows = frappe.get_all("Conv Inbox", filters={"company": company, "channel_type": channel_type, "enabled": 1},
                          fields=["name", "external_ref", "whatsapp_account"], order_by="creation asc", limit=50)
    for row in rows:
        if external_ref and external_ref in (row.external_ref, row.get("whatsapp_account")):
            return row.name
    if external_ref and channel_type in PAGE_PLATFORMS:
        # A reply leaves with the inbox's Page, and Meta only accepts it from the Page that was written to.
        account = frappe.db.get_value("Sales Social Account", {"company": company, "account_id": external_ref,
                                                               "platform": PAGE_PLATFORMS[channel_type]}, "name")
        if account:
            own = frappe.get_all("Conv Inbox", pluck="name", order_by="creation asc", limit=1, filters={
                "company": company, "channel_type": channel_type, "enabled": 1, "social_account": account})
            return own[0] if own else _new_inbox(company, channel_type, external_ref, social=account)
    if channel_type == "WhatsApp":
        from reckon_sales_agent.conversations.wa_numbers import extra_account

        if extra_account(company, external_ref):
            return _new_inbox(company, channel_type, external_ref, number=True)
        # the main number never lands in another number's inbox
        rows = [r for r in rows if not extra_account(company, r.get("whatsapp_account") or r.external_ref)]
    if rows:
        return rows[0].name
    return _new_inbox(company, channel_type, external_ref)


def _new_inbox(company: str, channel_type: str, external_ref: str | None, number: bool = False,
               social: str | None = None) -> str:
    """Make the inbox under the Company lock. ``number``: one for an extra WhatsApp number, named after it.
    ``social``: one for a Page or Instagram account, bound to it and named after it."""
    import frappe

    from reckon_sales_agent.conversations import service

    service._company_lock(company)
    filters = {"company": company, "channel_type": channel_type, "enabled": 1}
    if number:
        filters["external_ref"] = external_ref
    if social:
        filters["social_account"] = social
    again = frappe.get_all("Conv Inbox", filters=filters, pluck="name", order_by="creation asc", limit=1)
    if again:
        return again[0]
    title = INBOX_TITLES.get(channel_type, channel_type)
    if number:
        phone = frappe.db.get_value("Sales WhatsApp Connection", {"company": company, "whatsapp_account": external_ref},
                                    "display_phone")
        title = f"{title} {phone or external_ref}"[:140]
    if social:
        name = frappe.db.get_value("Sales Social Account", social, "account_name")
        title = f"{title} {name or external_ref}"[:140]
    members = frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1}, pluck="user", limit=500)
    strategy, agents = legacy_assignment(company)
    ensure_agent_status(company, agents)
    return frappe.get_doc({"doctype": "Conv Inbox", "company": company, "title": title,
                           "channel_type": channel_type, "enabled": 1, "auto_assignment": strategy,
                           "visibility_mode": "All members", "reopen_window_hours": 72, "assistant_mode": "Off",
                           "social_account": social, "external_ref": external_ref, "whatsapp_account": external_ref if number else None,
                           "members": [{"user": u} for u in sorted(set(members))]}).insert(
        ignore_permissions=True).name


def legacy_assignment(company: str) -> tuple[str, list[str]]:
    """What the old settings did: with ``auto_assign`` on and a list of chat agents, new conversations went to the one
    with the fewest open ones ("Least busy"). A new default inbox keeps that behaviour."""
    import frappe

    from reckon_sales_agent.agents.conversations import parse_agents

    row = frappe.db.get_value("Sales Agent Settings", company, ["auto_assign", "chat_agents"], as_dict=True)
    if not row or not row.auto_assign:
        return "Off", []
    users = [u for u in parse_agents(row.chat_agents) if frappe.db.exists("User", u)]
    return ("Least busy" if users else "Off"), users


def ensure_agent_status(company: str, users: list[str]) -> None:
    """The old settings had no presence, so the listed chat agents start Online (and stay so until they change it)."""
    import frappe

    from reckon_sales_agent.conversations import service

    for user in users:
        if not frappe.db.exists("Conv Agent Status", {"company": company, "user": user}):
            frappe.get_doc({"doctype": "Conv Agent Status", "company": company, "user": user, "status": "Online",
                            "auto_offline": 0, "last_seen": service.to_site(service.utcnow())}).insert(ignore_permissions=True)
