"""Background job behind ``journey.after_reply``: move the sale on from the customer's own message.

It uses the existing services and their rules: ``crm_sync`` for the lead, ``agents.meetings`` for demo times and booking,
``agents.crm_actions`` for stage changes (which wait for a person's approval). Nothing is sent, no price or discount is
set, and no deal is ever marked Won or Lost. Every step runs in its own savepoint and is safe to run twice.
"""

from __future__ import annotations

from reckon_sales_agent.conversations.assistant import journey_records as records
from reckon_sales_agent.conversations.assistant import journey_rules as rules
from reckon_sales_agent.conversations.assistant.policy import classify_intents

FOLLOW_UP = "Follow up:"
CONFIRM = "Confirm the order:"
DISCOUNT = "Discount asked:"
OPEN_TASK_STATUSES = ["Backlog", "Todo", "In Progress"]
NOT_A_SALE = {"complaint", "refund", "legal", "angry"}     # without buying evidence these open no sales lead


def move(company: str, conversation: str, incoming: str) -> None:
    """Worker entry. ``incoming`` is the customer's Sales Chat Message; ownership and entitlement are checked again here."""
    import frappe

    from reckon_sales_agent import job_guard, usage

    try:
        job_guard.require_company_context(company, getattr(frappe.session, "user", None))
    except job_guard.JobRefused as exc:
        frappe.logger("rsa_jobs").info("journey job refused: %s", exc)
        return
    usage.assert_entitled(company)
    row = frappe.db.get_value("Sales Chat Message", {"name": incoming, "company": company, "conversation": conversation},
                              ["message_type", "body_text", "text"], as_dict=True)
    if not row or row.get("message_type") != "Incoming":
        return
    found_person = records.person(company, conversation)
    if not found_person:
        return
    name = found_person[0]["name"]
    # One job at a time per person, so two quick messages never open two leads or two deals.
    frappe.db.commit()
    frappe.db.get_value("Sales Prospect", name, "name", for_update=True)
    prospect, conv = records.person(company, conversation)
    if conv.get("ai_mode") == "Human only" or records.stopped(company, prospect):
        frappe.db.commit()
        return
    text = row.get("body_text") or row.get("text") or ""
    _move(company, prospect, text)
    frappe.db.commit()


def _step(step: str, row: str, fn):
    """One change in its own savepoint; a failure is logged (ids only) and the others still run."""
    import frappe

    point = f"journey_{step}"
    try:
        frappe.db.savepoint(point)
        return fn()
    except Exception:
        try:
            frappe.db.rollback(save_point=point)
        except Exception:
            pass
        frappe.log_error(title=f"Sales journey step failed: {step}", message=f"prospect {row}")
        return None


def _move(company: str, prospect, text: str) -> None:
    from reckon_sales_agent.usage import get_settings

    found = rules.evidence(text)
    reachable = bool(prospect.get("email") or prospect.get("phone"))
    meetings = records.meetings_of(company, prospect["name"])
    offered = next((m for m in reversed(meetings) if m["status"] == "Proposed" and m["slots"]), None)
    slot = rules.pick_slot(text, offered["slots"]) if offered else None
    if not found and not slot and (not reachable or classify_intents(text) & NOT_A_SALE):
        return
    lead = _step("lead", prospect["name"], lambda: _ensure_lead(company, prospect))
    if not lead:
        return
    settings = get_settings(company)
    if slot:
        _step("book", prospect["name"], lambda: _book(offered["name"], slot))
    elif "meeting" in found:
        _step("meeting", prospect["name"], lambda: _offer_times(prospect["name"]))
    if slot:
        found = found | {"meeting"}
    deal = None
    if found & set(rules.DEAL_EVIDENCE):
        deal = _step("deal", prospect["name"], lambda: _ensure_deal(company, prospect, lead, found))
    if found and settings.get("create_crm_tasks"):
        _step("follow_up", prospect["name"], lambda: _follow_ups(company, prospect, lead, deal, found, settings))


def _ensure_lead(company: str, prospect) -> str | None:
    """The person's CRM lead, created when missing. A match we cannot prove is theirs is left for a person to link."""
    import frappe

    from reckon_sales_agent import crm_sync

    if not records.has_crm("CRM Lead"):
        return None
    linked = prospect.get("crm_lead")
    known = records.lead_of(company, prospect)
    if known:
        if not linked:      # an older customer, found by the number or email the channel proved
            frappe.db.set_value("Sales Prospect", prospect["name"], "crm_lead", known)
            prospect["crm_lead"] = known
        return known
    if linked:
        _ask_a_person(company, prospect, linked)
        return None
    if prospect.get("review_status") != "Approved":
        return None     # a person has not accepted this contact (or rejected it); that decision stands
    doc = frappe.get_doc("Sales Prospect", prospect["name"])
    match = crm_sync.find_existing_lead(crm_sync._syncable(doc), company)
    if match and not records.trusted_lead(company, prospect, match):
        _ask_a_person(company, prospect, match)
        return None
    lead = crm_sync.sync_to_crm(doc)
    if lead:
        prospect["crm_lead"] = lead
    return lead


def _ask_a_person(company: str, prospect, lead: str) -> None:
    import frappe

    from reckon_sales_agent.usage import get_settings

    if frappe.db.exists("ToDo", {"reference_type": "Sales Prospect", "reference_name": prospect["name"], "status": "Open"}):
        return
    frappe.get_doc({"doctype": "ToDo", "reference_type": "Sales Prospect", "reference_name": prospect["name"],
                    "status": "Open", "allocated_to": get_settings(company).get("task_assignee"), "rsa_company": company,
                    "description": f"A chat contact gave details that match CRM lead {lead}. Check that it is the same "
                                   "person, then link them."}).insert(ignore_permissions=True)


def _offer_times(prospect: str) -> None:
    from reckon_sales_agent.agents.meetings import start_meeting

    start_meeting(prospect, "asked for a demo in a conversation")   # does nothing when one is already open


def _book(meeting: str, slot) -> None:
    from reckon_sales_agent.agents.meetings import book

    book(meeting, str(slot))


def _ensure_deal(company: str, prospect, lead: str, found: set[str]) -> str | None:
    """The open deal for the lead, created at the first stage when there is none. Later stages are only proposed."""
    import frappe

    if not records.has_crm("CRM Deal"):
        return None
    kinds = records.statuses()
    open_deals = [d for d in records.deals_of(company, lead) if d["type"] not in rules.CLOSED_TYPES]
    if open_deals:
        name, current = open_deals[-1]["name"], open_deals[-1]["status"]
    else:
        first = sorted((n for n, s in kinds.items() if (s.get("type") or "Open") not in rules.CLOSED_TYPES
                        and n not in rules.CLOSED_TYPES), key=lambda n: int(kinds[n].get("position") or 0))
        if not first:
            return None
        current = "Qualification" if "Qualification" in first else first[0]
        deal = frappe.get_doc({"doctype": "CRM Deal", "lead": lead, "status": current, "rsa_company": company,
                               "organization": prospect.get("crm_organization"),
                               "deal_owner": frappe.db.get_value("CRM Lead", lead, "lead_owner")}
                              ).insert(ignore_permissions=True)
        name = deal.name
        _log(company, "journey_deal_opened", prospect["name"], f"deal {name} opened at {current}",
             "automatic (first stage only)")
    target = rules.next_stage(found, current, kinds)
    if target and not frappe.db.exists("Sales CRM Action", {"company": company, "ref_doctype": "CRM Deal",
                                                            "ref_name": name, "action": "set_stage",
                                                            "status": "Pending"}):
        from reckon_sales_agent.agents.crm_actions import propose

        propose(company, "CRM Deal", name, "set_stage", {"stage": target}, frappe.session.user)
    return name


def _follow_ups(company: str, prospect, lead: str, deal: str | None, found: set[str], settings) -> None:
    title = prospect.get("business_name") or lead
    if "buy" in found:
        _task(company, CONFIRM, title, "They say they want to go ahead. Check the terms and confirm the order yourself.",
              lead, deal, settings, "High", 0)
    if "discount" in found:
        _task(company, DISCOUNT, title, "They asked about a discount. Only you can decide; none has been offered.",
              lead, deal, settings, "High", 0)
    _task(company, FOLLOW_UP, title, "They showed interest in a conversation. Reply or call to agree the next step.",
          lead, deal, settings, "Medium", int(settings.get("task_due_days") or 1))


def _task(company, prefix, title, description, lead, deal, settings, priority, days) -> None:
    """One open task of each kind per record."""
    import frappe
    from frappe.utils import add_days, nowdate

    doctype, name = ("CRM Deal", deal) if deal else ("CRM Lead", lead)
    if frappe.db.exists("CRM Task", {"reference_docname": ["in", [n for n in (lead, deal) if n]],
                                     "title": ["like", f"{prefix}%"], "status": ["in", OPEN_TASK_STATUSES]}):
        return
    owner = frappe.db.get_value("CRM Lead", lead, "lead_owner") or settings.get("task_assignee")
    frappe.get_doc({"doctype": "CRM Task", "title": f"{prefix} {title}"[:140], "description": description,
                    "status": "Todo", "priority": priority, "due_date": add_days(nowdate(), days), "assigned_to": owner,
                    "reference_doctype": doctype, "reference_docname": name, "rsa_company": company}
                   ).insert(ignore_permissions=True)


def _log(company: str, action: str, prospect: str, summary: str, outcome: str) -> None:
    import frappe

    from reckon_sales_agent.usage import log_activity

    log_activity(company, action, frappe.get_doc("Sales Prospect", prospect), summary, actor_type="agent", agent="Deals",
                 policy_outcome=outcome)
