"""Frappe-facing data-protection services. Every function takes the Company explicitly; the API resolves it from the
logged-in user, and the retention sweep loops over Companies itself."""

from __future__ import annotations

import json
from datetime import date

import frappe
from frappe.utils import add_days, today

from reckon_sales_agent.dataprotection import classify as classify_mod
from reckon_sales_agent.dataprotection import erasure, gate, person
from reckon_sales_agent.dataprotection.policy import Policy, policy_from_dict

ERASURE_SOURCE = "erasure"
MAX_LOG = 100


def load_policy(company: str) -> Policy:
    raw = frappe.db.get_value("Sales Agent Settings", company, "data_protection_json") \
        if frappe.db.exists("Sales Agent Settings", company) else None
    try:
        return policy_from_dict(json.loads(raw) if raw else {})
    except ValueError:
        return policy_from_dict({})


def save_policy(company: str, data: dict) -> Policy:
    """Validates through policy_from_dict (unknown values fall back to defaults) and stores the result."""
    from reckon_sales_agent.usage import get_settings

    policy = policy_from_dict(data)
    get_settings(company)
    frappe.db.set_value("Sales Agent Settings", company, "data_protection_json",
                        json.dumps(policy.to_dict(), ensure_ascii=False, sort_keys=True))
    return policy


def _prospect(company: str, name: str):
    doc = frappe.get_doc("Sales Prospect", name)
    if doc.company != company:
        frappe.throw("Prospect not found.", frappe.DoesNotExistError)
    return doc


def classify_prospect(company: str, name: str) -> dict:
    doc = _prospect(company, name)
    return classify_mod.classify(doc.as_dict(), load_policy(company)).to_dict()


def check_outreach(company: str, name: str, *, notice_ready: bool = False) -> dict:
    """The call other modules make before approving a first contact. Returns {action, reasons, classification}."""
    from reckon_sales_agent.campaigns.suppression import is_suppressed

    doc = _prospect(company, name)
    policy = load_policy(company)
    c = classify_mod.classify(doc.as_dict(), policy)
    suppressed = is_suppressed(company, email=doc.email, phone=doc.phone, website=doc.website)
    decision = gate.decide(policy, c, do_not_contact=bool(doc.do_not_contact), suppressed=suppressed,
                           notice_ready=notice_ready)
    return {**decision.to_dict(), "classification": c.to_dict()}


def _keep_hash_only(company: str, entry_type: str, value: str, reason: str) -> None:
    """Adds a do-not-contact entry, then blanks the stored value so only the hash and a masked display remain."""
    from reckon_sales_agent.campaigns.suppression import suppress
    from reckon_sales_agent.discovery.normalize import value_hash

    suppress(company, entry_type, value, "Manual", f"{ERASURE_SOURCE}:{reason}"[:140])
    digest = value_hash(entry_type, value)
    name = frappe.db.get_value("Sales Suppression Entry", {"company": company, "value_hash": digest})
    if name and entry_type != "Domain":
        frappe.db.set_value("Sales Suppression Entry", name, "value", "", update_modified=False)


def erase_prospect(company: str, name: str, *, reason: str = "Requested by the person", full: bool = False,
                   requested_by: str | None = None) -> dict:
    """Removes personal fields, keeps only hashes of the contact values on the do-not-contact list, and records it."""
    doc = _prospect(company, name)
    updates, suppress_values = erasure.plan_erasure(doc.as_dict(), full=full)
    for entry_type, value in suppress_values:
        _keep_hash_only(company, entry_type, value, reason)
    frappe.db.set_value("Sales Prospect", name, updates, update_modified=True)
    doc.add_comment("Info", f"Personal data erased ({'full' if full else 'contact details'}). "
                    f"By: {requested_by or frappe.session.user}.")
    return {"prospect": name, "erased": sorted(k for k in updates if updates[k] in ("", None, 0, "{}")),
            "kept_hashes": [t for t, _ in suppress_values], "full": bool(full)}


def _find_person(company: str, ids: dict) -> dict:
    """Names of everything in this Company that belongs to the person. Only this Company's rows are searched."""
    prospects: set[str] = set()
    if ids["prospect"]:
        if frappe.db.get_value("Sales Prospect", ids["prospect"], "company") == company:
            prospects.add(ids["prospect"])
    if ids["email"]:
        prospects.update(frappe.get_all("Sales Prospect", filters={"company": company, "email": ids["email"]}, pluck="name"))
    if ids["phone"]:
        prospects.update(frappe.get_all("Sales Prospect", filters={"company": company, "normalized_phone": ids["phone"]},
                                        pluck="name"))
    members: set[str] = set()
    base = {"company": company}
    if prospects:
        members.update(frappe.get_all("Sales Campaign Member", filters={**base, "prospect": ["in", sorted(prospects)]},
                                      pluck="name"))
    if ids["email"]:
        members.update(frappe.get_all("Sales Campaign Member", filters={**base, "email": ids["email"]}, pluck="name"))
    if ids["phone"]:
        members.update(frappe.get_all("Sales Campaign Member", filters={**base, "phone": ids["phone"]}, pluck="name"))
    reports = (set(frappe.get_all("Sales Research Report", filters={**base, "prospect": ["in", sorted(prospects)]},
                                  pluck="name")) if prospects else set())
    crm = (set(frappe.get_all("Sales Prospect", filters={"company": company, "name": ["in", sorted(prospects)],
                                                         "crm_lead": ["is", "set"]}, pluck="name")) if prospects else set())
    return {"prospects": prospects, "members": members, "reports": reports, "crm": crm}


def preview_person_erasure(company: str, *, prospect=None, email=None, phone=None) -> dict:
    """Counts only. Shows nothing personal, so it can be read before the confirm step."""
    found = _find_person(company, person.identifiers(prospect, email, phone))
    return person.summarise(found["prospects"], found["members"], found["reports"], found["crm"])


def erase_person(company: str, *, prospect=None, email=None, phone=None, reason: str = "requested", full: bool = False,
                 requested_by: str | None = None) -> dict:
    """Erases one person's data in this Company. Safe to run again: erased rows have nothing left to remove and the
    do-not-contact entries are added only once. Returns counts."""
    ids = person.identifiers(prospect, email, phone)
    code = person.clean_reason(reason)
    label = person.REASONS[code]
    found = _find_person(company, ids)
    typed = [("Email", ids["email"])] if ids["email"] else []
    typed += [("Phone", ids["phone"])] if ids["phone"] else []
    for name in sorted(found["prospects"]):
        erase_prospect(company, name, reason=label, full=full, requested_by=requested_by)
    for entry_type, value in typed:  # also keep the hash of what was typed when no prospect holds it any more
        _keep_hash_only(company, entry_type, value, label)
    for name in sorted(found["members"]):
        frappe.db.set_value("Sales Campaign Member", name, person.MEMBER_UPDATES, update_modified=True)
    for name in sorted(found["reports"]):
        report = frappe.get_doc("Sales Research Report", name)
        for field in person.REPORT_TEXT_FIELDS:
            report.set(field, "")
        report.set("facts", [])
        report.save(ignore_permissions=True)
    counts = person.summarise(found["prospects"], found["members"], found["reports"], found["crm"])
    frappe.logger("data_protection").info("person erased: company=%s prospects=%s members=%s notes=%s by=%s", company,
                                          counts["prospects"], counts["campaign_members"], counts["research_notes"],
                                          requested_by or frappe.session.user)
    return counts


def erasure_log(company: str) -> list[dict]:
    rows = frappe.get_all("Sales Suppression Entry",
                          filters={"company": company, "source": ["like", f"{ERASURE_SOURCE}:%"]},
                          fields=["entry_type", "display_value", "source", "creation"], order_by="creation desc",
                          limit=MAX_LOG)
    return [{"type": r.entry_type, "shown": r.display_value, "reason": str(r.source).split(":", 1)[-1],
             "when": str(r.creation)} for r in rows]


def retention_sweep(company: str, on: date | None = None) -> int:
    """Erases the contact details of prospects kept longer than the policy allows. Prospects already in the CRM are
    left to the CRM's own rules. Returns how many were erased."""
    on = on or date.fromisoformat(today())
    policy = load_policy(company)
    rows = frappe.get_all("Sales Prospect", filters={"company": company, "crm_lead": ["is", "not set"],
                                                     "modified": ["<", add_days(on, -min(policy.retention_days.values()))]},
                          fields=["name", "business_name", "review_status", "modified"], limit=500)
    count = 0
    for name in erasure.due_for_retention(rows, policy, on):
        erase_prospect(company, name, reason="Kept longer than the retention period", requested_by="retention sweep")
        count += 1
    return count


def daily_retention_sweep() -> None:
    for company in frappe.get_all("Sales Agent Settings", pluck="name"):
        try:
            retention_sweep(company)
        except Exception:
            frappe.log_error(title="Data protection retention sweep failed")
