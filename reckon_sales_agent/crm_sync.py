"""Review decisions and safe sync of approved prospects into native Frappe CRM.

Creates or links a CRM Organization and a CRM Lead in the prospect's own
Company. Existing CRM records are only filled where empty; nothing a user
entered is overwritten. Fields a source only lets us keep temporarily
(``crm_sync`` false in the field policy) are not copied into the CRM.
"""

from __future__ import annotations

import json

import frappe
from frappe import _

from reckon_sales_agent.constants import LEAD_SOURCE
from reckon_sales_agent.crm_tenancy import find_organization
from reckon_sales_agent.usage import log_activity

REVIEW_ACTIONS = {"approve": "Approved", "reject": "Rejected", "defer": "Deferred"}


def review(prospect, action: str, notes: str | None = None, merge_into: str | None = None) -> None:
    if action == "merge":
        merge_prospects(prospect, merge_into, notes)
        return
    if action not in REVIEW_ACTIONS:
        frappe.throw(_("Unknown review action."))
    prospect.db_set({"review_status": REVIEW_ACTIONS[action], "review_notes": notes})
    log_activity(prospect.company, f"prospect_{REVIEW_ACTIONS[action].lower()}", prospect, notes or "")
    if action == "approve":
        sync_to_crm(prospect)


# --------------------------------------------------------------------------- merge and undo
#
# A merge folds one duplicate (the "loser") into the record a person keeps (the "survivor"). Both must belong to the
# same Company and the user must be allowed to write both. Nothing is deleted: the loser stays, marked Merged, and a
# merge log (a "RSA-MERGE-LOG" Comment on the survivor) records exactly what moved, so the last merge can be undone.
# Swap ``_write_log`` / ``_read_logs`` for a Sales Prospect Merge DocType when the lead adds one (see
# docs/lead-agent/entity-resolution.md).

LOG_MARKER = "RSA-MERGE-LOG:"
# (DocType, link field to the prospect). Rows pointing at the loser are re-pointed to the survivor.
MOVED_LINKS = (
    ("Sales Research Report", "prospect"), ("Sales Qualification", "prospect"), ("Sales Outreach Message", "prospect"),
    ("Sales Conversation", "prospect"), ("Sales Chat Message", "prospect"), ("Sales Meeting", "prospect"),
    ("Sales CRM Action", "prospect"), ("Sales Automation Run", "prospect"), ("Sales Tracked Link", "prospect"),
    ("Sales Campaign Member", "prospect"), ("Conv Contact Note", "prospect"), ("Conv Contact Profile", "prospect"),
    ("Conv CSAT", "prospect"),
)
MAX_MOVED = 5000


def _entity_row(prospect) -> dict:
    return {f: prospect.get(f) for f in (
        "name", "business_name", "city", "address", "website", "domain", "phone", "normalized_phone", "email", "industry",
        "country", "contact_name", "social_profiles", "rating", "review_count", "sources_seen", "tags", "provenance_json",
        "review_notes", "identity_notes", "crm_organization", "crm_lead", "latest_research", "latest_qualification",
        "sales_owner", "do_not_contact", "first_seen", "source_connector", "external_id")}


def _load_pair(prospect_name: str, merge_into: str, ptype: str = "write"):
    if not merge_into or merge_into == prospect_name:
        frappe.throw(_("Choose the prospect to merge into."))
    loser = frappe.get_doc("Sales Prospect", prospect_name)
    survivor = frappe.get_doc("Sales Prospect", merge_into)
    loser.check_permission(ptype)
    survivor.check_permission(ptype)
    if survivor.company != loser.company:
        frappe.throw(_("Prospects belong to different Companies."), frappe.PermissionError)
    if loser.review_status == "Merged" or survivor.review_status == "Merged":
        frappe.throw(_("A prospect that is already merged cannot be merged again."))
    return loser, survivor


def merge_preview(prospect_name: str, merge_into: str) -> dict:
    """What a merge would do, changing nothing: fields filled, rows moved, and why the pair looks alike."""
    from reckon_sales_agent.discovery.entity import plan_merge, score_pair

    loser, survivor = _load_pair(prospect_name, merge_into, "read")
    plan = plan_merge(_entity_row(survivor), _entity_row(loser))
    moves = {dt: len(_linked_rows(dt, field, loser.name)) for dt, field in MOVED_LINKS if frappe.db.table_exists(dt)}
    return {"survivor": survivor.name, "duplicate": loser.name, "match": score_pair(_entity_row(survivor), _entity_row(loser)).as_dict(),
            "fields_changed": sorted(plan["set"]), "records_moved": {k: v for k, v in moves.items() if v},
            "extra_crm_lead": loser.crm_lead if loser.crm_lead and survivor.crm_lead and loser.crm_lead != survivor.crm_lead else None}


def _linked_rows(doctype: str, field: str, prospect: str) -> list[str]:
    return frappe.get_all(doctype, filters={field: prospect}, pluck="name", limit=MAX_MOVED)


def merge_prospects(prospect, merge_into: str | None, notes: str | None = None) -> dict:
    """Merge ``prospect`` (the duplicate) into ``merge_into``. Returns the merge log."""
    from reckon_sales_agent.discovery.entity import plan_merge, score_pair

    loser, survivor = _load_pair(prospect.name, merge_into)
    plan = plan_merge(_entity_row(survivor), _entity_row(loser))
    match = score_pair(_entity_row(survivor), _entity_row(loser)).as_dict()
    loser_before = {"review_status": loser.review_status, "review_notes": loser.review_notes,
                    "possible_duplicate_of": loser.possible_duplicate_of}
    moved: dict[str, list[str]] = {}
    for doctype, field in MOVED_LINKS:
        if not frappe.db.table_exists(doctype):
            continue
        names = _linked_rows(doctype, field, loser.name)
        if doctype == "Sales Campaign Member" and names:   # never enrol the survivor twice in one campaign
            have = set(frappe.get_all(doctype, filters={field: survivor.name}, pluck="campaign", limit=MAX_MOVED))
            names = [n for n in names if frappe.db.get_value(doctype, n, "campaign") not in have]
        if names:
            moved[doctype] = names
    for doctype, names in moved.items():
        for name in names:
            frappe.db.set_value(doctype, name, MOVED_FIELD[doctype], survivor.name, update_modified=False)
    if plan["set"]:
        survivor.db_set(plan["set"], update_modified=True)
    new_lead = plan["set"].get("crm_lead")
    if new_lead and frappe.db.has_column("CRM Lead", "rsa_prospect"):
        frappe.db.set_value("CRM Lead", new_lead, "rsa_prospect", survivor.name, update_modified=False)
    loser.db_set({"review_status": "Merged", "merged_into": survivor.name, "review_notes": notes or loser.review_notes,
                  "possible_duplicate_of": None})
    log = {"survivor": survivor.name, "duplicate": loser.name, "company": loser.company, "by": frappe.session.user,
           "at": str(frappe.utils.now_datetime()), "match": match, "set": sorted(plan["set"]), "before": _jsonable(plan["before"]),
           "after": _jsonable(plan["set"]), "moved": moved, "loser_before": loser_before, "undone": False}
    _write_log(survivor, log)
    log_activity(loser.company, "prospect_merged", loser, f"into {survivor.name} ({match['confidence']:.0%})")
    return log


MOVED_FIELD = dict(MOVED_LINKS)


def _jsonable(values: dict) -> dict:
    return {k: (None if v is None else v if isinstance(v, (int, float, str)) else str(v)) for k, v in values.items()}


def _write_log(survivor, log: dict) -> None:
    frappe.get_doc({"doctype": "Comment", "comment_type": "Info", "reference_doctype": "Sales Prospect",
                    "reference_name": survivor.name, "content": LOG_MARKER + json.dumps(log, sort_keys=True)}
                   ).insert(ignore_permissions=True)


def _read_logs(survivor_name: str) -> list[tuple[str, dict]]:
    rows = frappe.get_all("Comment", filters={"reference_doctype": "Sales Prospect", "reference_name": survivor_name,
                                              "comment_type": "Info", "content": ["like", LOG_MARKER + "%"]},
                          fields=["name", "content"], order_by="creation desc, name desc", limit=50)
    out = []
    for row in rows:
        try:
            out.append((row["name"], json.loads(row["content"][len(LOG_MARKER):])))
        except ValueError:
            continue
    return out


def last_merge(survivor_name: str) -> dict | None:
    """The latest merge into this prospect that has not been undone, or None."""
    for _name, log in _read_logs(survivor_name):
        if not log.get("undone"):
            return log
    return None


def undo_last_merge(survivor_name: str) -> dict:
    """Reverse the latest merge into ``survivor_name``: the duplicate is back in the review queue with its records."""
    from reckon_sales_agent.discovery.entity import plan_undo

    survivor = frappe.get_doc("Sales Prospect", survivor_name)
    survivor.check_permission("write")
    entry = next(((n, lg) for n, lg in _read_logs(survivor.name) if not lg.get("undone")), None)
    if not entry:
        frappe.throw(_("There is no merge to undo for this prospect."))
    comment, log = entry
    if log.get("company") != survivor.company:
        frappe.throw(_("Prospects belong to different Companies."), frappe.PermissionError)
    if survivor.review_status == "Merged":
        frappe.throw(_("This prospect was itself merged into another one; undo that merge first."))
    loser = frappe.get_doc("Sales Prospect", log["duplicate"])
    loser.check_permission("write")
    if loser.company != survivor.company or loser.review_status != "Merged" or loser.merged_into != survivor.name:
        frappe.throw(_("The duplicate has changed since the merge, so it cannot be undone safely."))
    undo = plan_undo(log, _entity_row(survivor))
    for doctype, names in (log.get("moved") or {}).items():
        field = MOVED_FIELD.get(doctype)
        if not field:
            continue
        for name in names:   # only rows still on the survivor go back
            if frappe.db.get_value(doctype, name, field) == survivor.name:
                frappe.db.set_value(doctype, name, field, loser.name, update_modified=False)
    if undo["restore"]:
        survivor.db_set(undo["restore"], update_modified=True)
    lead = (log.get("after") or {}).get("crm_lead")
    if lead and "crm_lead" in undo["restore"] and frappe.db.has_column("CRM Lead", "rsa_prospect"):
        frappe.db.set_value("CRM Lead", lead, "rsa_prospect", loser.name, update_modified=False)
    back = log.get("loser_before") or {}
    loser.db_set({"review_status": back.get("review_status") or "Pending", "merged_into": None,
                  "review_notes": back.get("review_notes"), "possible_duplicate_of": survivor.name})
    log["undone"] = True
    log["undone_by"], log["undone_at"] = frappe.session.user, str(frappe.utils.now_datetime())
    frappe.db.set_value("Comment", comment, "content", LOG_MARKER + json.dumps(log, sort_keys=True), update_modified=False)
    log_activity(survivor.company, "prospect_merge_undone", loser, f"from {survivor.name}")
    return {"survivor": survivor.name, "duplicate": loser.name, "kept_edits": undo["kept"]}


def _syncable(prospect) -> dict:
    """Prospect fields the source policy allows into the CRM."""
    provenance = json.loads(prospect.provenance_json or "{}")
    allowed = {}
    for field in ("business_name", "website", "email", "phone", "industry", "city", "address"):
        info = provenance.get(field) or {}
        restricted = info.get("retention_days") and info.get("source") != "company_website"
        if prospect.get(field) and not restricted:
            allowed[field] = prospect.get(field)
    return allowed


def sync_to_crm(prospect) -> str | None:
    if prospect.review_status != "Approved":
        frappe.throw(_("Approve the prospect before syncing it to the CRM."))
    data = _syncable(prospect)
    if not data.get("business_name"):
        frappe.msgprint(_("The business name is only held temporarily under the source's terms; "
                          "research the website first to confirm it before creating a CRM lead."))
        return None

    organization = prospect.crm_organization or find_organization(data["business_name"], prospect.company)
    if not organization:
        org = frappe.get_doc({"doctype": "CRM Organization", "organization_name": data["business_name"],
                              "website": data.get("website"), "rsa_company": prospect.company})
        org.insert()
        organization = org.name
    else:
        org = frappe.get_doc("CRM Organization", organization)
        if not org.website and data.get("website"):
            org.website = data["website"]
            org.save()

    lead_name = prospect.crm_lead or find_existing_lead(data, prospect.company)
    if lead_name and not prospect.crm_lead:
        fill_empty_lead_fields(lead_name, data)  # same business already in the CRM: link, never duplicate
    if not lead_name:
        from reckon_sales_agent.agents.ownership import owner_for

        lead = frappe.get_doc({
            "doctype": "CRM Lead",
            "first_name": data["business_name"][:140],
            "organization": data["business_name"],
            "website": data.get("website"),
            "email": data.get("email"),
            "mobile_no": data.get("phone"),
            "status": _default_lead_status(),
            "source": LEAD_SOURCE if frappe.db.exists("CRM Lead Source", LEAD_SOURCE) else None,
            "rsa_company": prospect.company,
            "lead_owner": owner_for(prospect.name, fallback=False),
        })
        lead.insert()
        lead_name = lead.name
        from reckon_sales_agent.agents.crm_copilot import add_summary_note

        add_summary_note(lead_name, prospect.company)
        frappe.get_doc({
            "doctype": "FCRM Note",
            "title": _("Sales Agent research"),
            "content": _note(prospect),
            "reference_doctype": "CRM Lead",
            "reference_docname": lead_name,
        }).insert()
    prospect.db_set({"crm_organization": organization, "crm_lead": lead_name})
    update_crm_scores(prospect)
    log_activity(prospect.company, "crm_synced", prospect, f"lead {lead_name}")
    return lead_name


def find_existing_lead(data: dict, company: str) -> str | None:
    """A CRM Lead of this Company for the same business: same email, phone, website or organisation."""
    from reckon_sales_agent.discovery.normalize import normalize_domain, normalize_phone

    base = {"rsa_company": company}
    for field, value in (("email", data.get("email")), ("organization", data.get("business_name"))):
        if value:
            name = frappe.db.get_value("CRM Lead", {**base, field: value}, "name")
            if name:
                return name
    phone, domain = normalize_phone(data.get("phone")), normalize_domain(data.get("website"))
    if phone or domain:
        for row in frappe.get_all("CRM Lead", filters=base, fields=["name", "mobile_no", "phone", "website"],
                                  order_by="modified desc", limit=2000):
            if phone and phone in {normalize_phone(row.mobile_no), normalize_phone(row.phone)}:
                return row.name
            if domain and normalize_domain(row.website) == domain:
                return row.name
    return None


def fill_empty_lead_fields(lead_name: str, data: dict) -> None:
    """Add what the CRM Lead lacks; a value a person entered is never replaced."""
    current = frappe.db.get_value("CRM Lead", lead_name, ["website", "email", "mobile_no"], as_dict=True) or {}
    updates = {field: data[key] for field, key in (("website", "website"), ("email", "email"), ("mobile_no", "phone"))
               if data.get(key) and not current.get(field)}
    if updates:
        frappe.db.set_value("CRM Lead", lead_name, updates)


def update_crm_scores(prospect) -> None:
    """Refresh the agent-owned fields on the prospect's CRM Lead (scores, identity, research summary)."""
    if not prospect.crm_lead or not frappe.db.has_column("CRM Lead", "rsa_fit_score"):
        return
    summary = ""
    if prospect.latest_research:
        summary = frappe.db.get_value("Sales Research Report", prospect.latest_research, "summary") or ""
    frappe.db.set_value("CRM Lead", prospect.crm_lead, {
        "rsa_fit_score": prospect.fit_score or 0,
        "rsa_deal_probability": prospect.deal_probability or 0,
        "rsa_identity_confidence": prospect.get("identity_confidence") or 0,
        "rsa_prospect": prospect.name,
        "rsa_research_summary": summary[:1000],
    }, update_modified=False)


def _default_lead_status() -> str:
    order = "position asc" if frappe.db.has_column("CRM Lead Status", "position") else "creation asc"
    statuses = frappe.get_all("CRM Lead Status", pluck="name", order_by=order, limit=1)
    return statuses[0] if statuses else "New"


def _note(prospect) -> str:
    lines = [f"<p><b>Fit score:</b> {prospect.fit_score or 0} · <b>Buying signal:</b> "
             f"{prospect.buying_signal_score or 0} · <b>Evidence:</b> {prospect.evidence_confidence or 0}</p>"]
    if prospect.latest_research:
        report = frappe.get_doc("Sales Research Report", prospect.latest_research)
        if report.summary:
            lines.append(f"<p>{frappe.utils.escape_html(report.summary)}</p>")
        facts = [row for row in report.facts if not row.is_inference][:10]
        if facts:
            lines.append("<ul>" + "".join(
                f"<li>{frappe.utils.escape_html(row.statement)} "
                f"<small>({frappe.utils.escape_html(row.evidence_url or '')})</small></li>" for row in facts) + "</ul>")
    return "".join(lines)
