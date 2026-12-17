"""Review queue v2 API (Lead Agent sprint LA6): filtered list with counts, bulk actions, score explanation,
duplicate side-by-side, "approved but not in the CRM" list and saved views.

The Company always comes from the logged-in user's tenant (``current_company``); no argument accepts one. Lists go
through ``frappe.get_list`` (permission hooks) plus an explicit Company filter; every record a bulk action touches is
loaded with ``get_tenant_doc`` (permission check) and its Company is compared again. Approving, rejecting, assigning
and adding to a campaign or list need an approver role (admin, manager); deferring, tagging and "research again"
need a Sales Agent role and write permission on the record. Responses hold names, scores and plain-language text:
no tokens, provider details or signed URLs.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.constants import APPROVER_ROLES
from reckon_sales_agent.leadqueue import explain
from reckon_sales_agent.leadqueue import filters as qf
from reckon_sales_agent.tenant import current_company, get_tenant_doc

VIEW_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})
# What each bulk action needs. True = approver role as well as write permission on every record.
ACTIONS = {"approve": True, "reject": True, "defer": False, "research": False, "tag": False, "assign": True,
           "campaign": True, "list": True, "sync": True}
MAX_ROWS = 200
MAX_VIEWS = 20
VIEWS_KEY = "rsa_review_views"
LIST_FIELDS = ["name", "business_name", "industry", "city", "website", "email", "phone", "fit_score", "ai_fit_score",
               "deal_probability", "buying_signal_score", "evidence_confidence", "qualification_status",
               "research_status", "possible_duplicate_of", "contactability", "latest_research", "latest_qualification",
               "source_type", "identity_confidence", "identity_notes", "sources_seen", "country", "review_status",
               "tags", "sales_owner", "crm_lead", "creation", "review_notes", "discovery_campaign"]


def _require_viewer() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & VIEW_ROLES):
        frappe.throw(_("You do not have access to the review queue."), frappe.PermissionError)


def _require_approver() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & APPROVER_ROLES):
        frappe.throw(_("Only Sales Agent admins and managers can do this."), frappe.PermissionError)


def _json(value, default):
    if isinstance(value, str):
        try:
            return json.loads(value) if value.strip() else default
        except ValueError:
            return default
    return value if value is not None else default


def _checks(row: dict) -> tuple[str, str]:
    from reckon_sales_agent.discovery.normalize import calling_code, email_status, phone_status

    return (email_status(row.get("email"), row.get("website")),
            phone_status(row.get("phone"), calling_code(row.get("country"))))


def _stamp_checks(rows: list[dict]) -> list[dict]:
    for row in rows:
        row["email_status"], row["phone_status"] = _checks(row)
    return rows


def _campaign_members(company: str, campaign: str) -> list[str]:
    return frappe.get_all("Sales Campaign Member", filters={"company": company, "campaign": campaign},
                          pluck="prospect", limit=20000)


def _count(flt: list) -> int:
    return int(frappe.db.count("Sales Prospect", flt))  # the Company is the first filter; the caller's role is checked


# ------------------------------------------------------------------------------------------------ list


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=600, seconds=3600)
def get_queue(filters=None, sort: str = "best", page: int = 1) -> dict:
    """One page (50) of prospects for the review queue, with the total and the count per review status."""
    _require_viewer()
    company = current_company()
    flt = qf.clean(_json(filters, {}))
    members = _campaign_members(company, flt["campaign"]) if flt.get("campaign") else None
    where = qf.frappe_filters(flt, company, members)
    order = qf.SORTS[qf.sort_key(sort)]
    page_no = qf.page_number(page)
    capped = False
    if qf.needs_wide(flt):
        rows = frappe.get_list("Sales Prospect", filters=where, fields=LIST_FIELDS, order_by=order,
                               page_length=qf.WIDE_CAP + 1)
        capped = len(rows) > qf.WIDE_CAP
        rows = qf.apply_checks(rows[: qf.WIDE_CAP], flt, lambda r: _checks(r)[0], lambda r: _checks(r)[1])
        total = len(rows)
        start, page_no = qf.window(total, page_no)
        rows = rows[start: start + qf.PAGE_SIZE]
    else:
        total = _count(where)
        start, page_no = qf.window(total, page_no)
        rows = _stamp_checks(frappe.get_list("Sales Prospect", filters=where, fields=LIST_FIELDS, order_by=order,
                                             start=start, page_length=qf.PAGE_SIZE))
    return {"rows": rows, "total": total, "page": page_no, "page_size": qf.PAGE_SIZE, "capped": capped,
            "counts": _status_counts(company, flt, members)}


def _status_counts(company: str, flt: dict, members) -> dict:
    """Per review status, with every filter except the status itself (so the tabs show what a click would give)."""
    without = {k: v for k, v in flt.items() if k != "review_status"}
    if qf.needs_wide(without):
        return {}  # computed filters are not counted per status; the tab numbers are left out
    return {status: _count(qf.frappe_filters({**without, "review_status": status}, company, members))
            for status in qf.REVIEW_STATUSES}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=300, seconds=3600)
def get_filter_options() -> dict:
    """Choices for the filter boxes, from this Company's own data only."""
    _require_viewer()
    company = current_company()

    def distinct(field: str) -> list[str]:
        rows = frappe.get_list("Sales Prospect", filters=[["company", "=", company], [field, "is", "set"]],
                               fields=[field], group_by=field, order_by=f"{field} asc", page_length=100)
        return [r[field] for r in rows if r.get(field)]

    campaigns = frappe.get_list("Sales Campaign", filters={"company": company},
                                fields=["name", "campaign_name", "status", "pilot_mode"], order_by="modified desc",
                                page_length=100)
    lists = frappe.get_list("Sales Audience", filters={"company": company, "audience_type": "Specific people"},
                            fields=["name", "audience_name"], order_by="modified desc", page_length=100)
    return {"source_types": distinct("source_type"), "cities": distinct("city"), "industries": distinct("industry"),
            "campaigns": campaigns, "lists": lists, "owners": _company_users(company),
            "email_statuses": list(qf.EMAIL_STATUSES), "phone_statuses": list(qf.PHONE_STATUSES),
            "sorts": list(qf.SORTS), "page_size": qf.PAGE_SIZE,
            "can_approve": frappe.session.user == "Administrator" or bool(set(frappe.get_roles()) & APPROVER_ROLES)}


def _company_users(company: str) -> list[dict]:
    if not frappe.db.exists("DocType", "Tenant User Assignment"):
        return []
    users = [r.user for r in frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1},
                                            fields=["user"], limit=200)]
    if not users:
        return []
    names = frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, fields=["name", "full_name"])
    return [{"user": u.name, "name": u.full_name or u.name} for u in names]


# --------------------------------------------------------------------------------------- bulk actions


class RowFailure(Exception):
    """A row that cannot take the action; the message is plain language shown to the person."""


def _load(company: str, name: str, ptype: str):
    try:
        doc = get_tenant_doc("Sales Prospect", name, ptype)
    except frappe.PermissionError:
        raise RowFailure(_("You are not allowed to change this record.")) from None
    except (frappe.DoesNotExistError, KeyError):
        raise RowFailure(_("Not found.")) from None
    if doc.company != company:
        raise RowFailure(_("Not found."))  # another Company's record looks missing
    if doc.get("merged_into"):
        raise RowFailure(_("This record was merged into another lead."))
    return doc


def _quiet(fn, *args):
    """Run a service that may ``msgprint``; one row's popup must not pile up in a 200-row response."""
    log = getattr(frappe.local, "message_log", None)
    mark = len(log) if isinstance(log, list) else None
    try:
        return fn(*args)
    finally:
        if mark is not None and isinstance(getattr(frappe.local, "message_log", None), list):
            del frappe.local.message_log[mark:]


def _crm_state(name: str) -> str:
    if frappe.db.get_value("Sales Prospect", name, "crm_lead"):
        return _("Approved and added to the CRM.")
    return _("Approved. It is not in the CRM yet; see the tab \"Approved but not in the CRM\".")


def _review(action: str):
    def run(company, doc, opts):
        from reckon_sales_agent.crm_sync import review

        _quiet(review, doc, action, (opts.get("notes") or "")[:500] or None)
        return _crm_state(doc.name) if action == "approve" else {"reject": _("Rejected."), "defer": _("Put aside for later.")}[action]
    return run


def _sync(company, doc, opts):
    from reckon_sales_agent.crm_sync import sync_to_crm

    if doc.review_status != "Approved":
        raise RowFailure(_("Approve the prospect first."))
    _quiet(sync_to_crm, doc)
    return _crm_state(doc.name)


def _tag(company, doc, opts):
    from reckon_sales_agent.campaigns.tag_service import add_tags

    added = add_tags(company, doc.name, opts["tags"], "review queue")
    return _("Tag added.") if added else _("Already had the tag.")


def _assign(company, doc, opts):
    from reckon_sales_agent.agents.ownership import reassign

    moved = reassign(company, doc.name, opts["user"])
    return _("Owner set; {0} open task(s) moved.").format(moved) if moved else _("Owner set.")


def _campaign(company, doc, opts):
    from reckon_sales_agent.campaigns.engine import eligibility

    campaign = opts["campaign_doc"]
    key = f"{campaign.name}:{doc.name}"
    existing = frappe.db.get_value("Sales Campaign Member", {"idempotency_key": key}, ["name", "status"], as_dict=True)
    if existing:
        if existing.status != "Ineligible":
            return _("Already in this campaign.")
        ok, reason = eligibility(doc, campaign)
        if not ok:
            return _("Already in this campaign, but it cannot be contacted: {0}").format(reason)
        frappe.db.set_value("Sales Campaign Member", existing.name, {
            "status": "Active", "email": doc.email, "phone": doc.phone, "crm_lead": doc.crm_lead, "eligibility_reason": reason})
        return _("Was not eligible before; now active in the campaign.")
    ok, reason = eligibility(doc, campaign)
    from frappe.utils import nowdate

    frappe.get_doc({
        "doctype": "Sales Campaign Member", "company": company, "campaign": campaign.name, "prospect": doc.name,
        "crm_lead": doc.crm_lead, "audience": campaign.get("audience") or None,
        "email": doc.email if ok else None, "phone": doc.phone if ok else None,
        "status": "Active" if ok else "Ineligible", "eligibility_reason": reason,
        "next_action_on": campaign.get("start_date") or nowdate(), "idempotency_key": key,
        "unsubscribe_token": frappe.generate_hash(length=32),
    }).insert(ignore_permissions=True)  # permission was checked on the prospect and the campaign above
    return _("Added to the campaign.") if ok else _("Added, but it cannot be contacted: {0}").format(reason)


def _list(company, doc, opts):
    audience = opts["list_doc"]
    if any(r.get("reference_name") == doc.name for r in audience.members or []):
        return _("Already on the list.")
    audience.append("members", {"reference_doctype": "Sales Prospect", "reference_name": doc.name,
                                "person_name": doc.business_name, "email": doc.email, "phone": doc.phone})
    return _("Added to the list.")


def check_tag_text(raw, max_length: int = 40) -> None:
    """Refuse tag text that would be silently changed: angle brackets, or a tag longer than the limit."""
    text = str(raw or "")
    if "<" in text or ">" in text:
        frappe.throw(_("Tags cannot contain the signs < or >."))
    for part in text.replace("\n", ",").split(","):
        if len(part.strip()) > max_length:
            frappe.throw(_("A tag can be up to {0} characters long.").format(max_length))


def _options(action: str, company: str, options: dict) -> dict:
    """Checks that apply to the whole action (the person, the campaign, the list); raises with a plain message."""
    opts = dict(notes=options.get("notes"))
    if action == "tag":
        from reckon_sales_agent.campaigns import tags as tag_rules

        check_tag_text(options.get("tags"), tag_rules.MAX_LENGTH)
        opts["tags"] = tag_rules.normalize(options.get("tags"))
        if not opts["tags"]:
            frappe.throw(_("Enter at least one tag."))
    elif action == "assign":
        user = str(options.get("user") or "").strip()
        if not user or user not in {u["user"] for u in _company_users(company)}:
            frappe.throw(_("Choose a person from your own team."))
        opts["user"] = user
    elif action == "campaign":
        campaign = get_tenant_doc("Sales Campaign", str(options.get("campaign") or ""), "write")
        if campaign.company != company:
            frappe.throw(_("Campaign not found."), frappe.DoesNotExistError)
        if campaign.status not in ("Draft", "Pending Approval"):
            frappe.throw(_("Only a campaign that is not approved yet can take people from here."))
        if campaign.get("pilot_mode"):
            frappe.throw(_("This campaign runs as a pilot. Add people through its audience instead."))
        opts["campaign_doc"] = campaign
    elif action == "list":
        audience = get_tenant_doc("Sales Audience", str(options.get("list") or ""), "write")
        if audience.company != company:
            frappe.throw(_("List not found."), frappe.DoesNotExistError)
        if audience.audience_type != "Specific people":
            frappe.throw(_("Choose a list of specific people."))
        opts["list_doc"] = audience
    return opts


HANDLERS = {"approve": _review("approve"), "reject": _review("reject"), "defer": _review("defer"), "sync": _sync,
            "tag": _tag, "assign": _assign, "campaign": _campaign, "list": _list}


def _failure_text(exc: Exception) -> str:
    if isinstance(exc, RowFailure):
        return str(exc)
    if isinstance(exc, frappe.PermissionError):
        return _("You are not allowed to change this record.")
    if isinstance(exc, frappe.ValidationError):
        return str(exc)[:300] or _("This record could not be changed.")
    frappe.log_error(title="Review queue bulk action failed")
    return _("Something went wrong with this record. Nothing was changed for it.")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def bulk_action(action: str, prospects, options=None) -> dict:
    """Run one action on up to 200 selected prospects; every row gets its own result and a failure stops nothing else."""
    _require_viewer()
    if action not in ACTIONS:
        frappe.throw(_("Unknown action."))
    if ACTIONS[action]:
        _require_approver()
    company = current_company()
    names = _json(prospects, [])
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, list) or not names or len(names) > MAX_ROWS:
        frappe.throw(_("Select between 1 and {0} prospects.").format(MAX_ROWS))
    names = list(dict.fromkeys(str(n)[:140] for n in names))
    opts = _options(action, company, _json(options, {}) or {})
    results: list[dict] = []
    ready: list[str] = []
    if action == "research":
        from reckon_sales_agent.usage import assert_entitled

        assert_entitled(company)
    for name in names:
        frappe.db.savepoint("rsa_queue_row")
        try:
            doc = _load(company, name, "write")
            if action == "research":
                ready.append(doc.name)
                message = _("Research queued.")
            else:
                message = HANDLERS[action](company, doc, opts)
            results.append({"name": name, "ok": True, "message": message})
        except Exception as exc:
            frappe.db.rollback(save_point="rsa_queue_row")
            results.append({"name": name, "ok": False, "message": _failure_text(exc)})
    if action == "list" and any(r["ok"] for r in results):
        try:
            opts["list_doc"].save()
        except Exception as exc:
            for r in results:
                if r["ok"] and r["message"] == _("Added to the list."):
                    r.update(ok=False, message=_failure_text(exc))
    if ready:
        from reckon_sales_agent.jobs import enqueue_research

        enqueue_research(company, ready)
    from reckon_sales_agent.usage import log_activity

    done = sum(1 for r in results if r["ok"])
    log_activity(company, f"queue_bulk_{action}", None, f"{done} of {len(results)} done")
    return {"action": action, "results": results, "done": done, "failed": len(results) - done}


# --------------------------------------------------------------------------------------- explain, dupes


def _row(company: str, name: str, ptype: str = "read"):
    doc = get_tenant_doc("Sales Prospect", str(name or "").strip()[:140], ptype)
    if doc.company != company:
        frappe.throw(_("Prospect not found."), frappe.DoesNotExistError)
    return doc


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=600, seconds=3600)
def get_score_explanation(prospect: str) -> dict:
    """The score drawer: fit, buying signal, evidence, contactability, the stored explanation and what is unknown."""
    _require_viewer()
    company = current_company()
    doc = _row(company, prospect)
    qualification = None
    if doc.get("latest_qualification"):
        row = frappe.db.get_value("Sales Qualification", {"name": doc.latest_qualification, "company": company}, [
            "result", "industry_fit", "operational_complexity", "need_signal", "scale", "evidence_quality", "fit_score",
            "buying_signal_score", "evidence_confidence", "contactability", "ai_fit_score", "deal_probability",
            "ai_rationale", "ai_risks", "explanation", "unknowns", "override_result", "override_reason"], as_dict=True)
        qualification = dict(row) if row else None
    data = explain.drawer({k: doc.get(k) for k in ("qualification_status", "fit_score", "ai_fit_score",
                                                  "buying_signal_score", "evidence_confidence", "deal_probability",
                                                  "contactability")}, qualification)
    data.update({"prospect": doc.name, "business_name": doc.business_name,
                 "evidence_report": doc.get("latest_research") or None,
                 "identity_confidence": doc.get("identity_confidence"), "identity_notes": doc.get("identity_notes") or ""})
    return data


PAIR_FIELDS = ("name", "business_name", "city", "address", "website", "phone", "email", "industry", "source_type",
               "review_status", "fit_score", "identity_confidence", "sources_seen", "tags", "crm_lead", "creation")


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=600, seconds=3600)
def get_duplicate_pair(prospect: str, other: str | None = None) -> dict:
    """The prospect next to the one it may duplicate (``possible_duplicate_of`` unless ``other`` is given).

    The merge preview, merge and undo are the calls in ``api_v1_leadmerge``; this only fills the side-by-side panel.
    """
    _require_viewer()
    company = current_company()
    doc = _row(company, prospect)
    other_name = (other or doc.get("possible_duplicate_of") or "").strip()
    if not other_name:
        frappe.throw(_("This prospect has no possible duplicate."))
    twin = _row(company, other_name)
    return {"a": {f: doc.get(f) for f in PAIR_FIELDS}, "b": {f: twin.get(f) for f in PAIR_FIELDS},
            "same": [f for f in ("city", "website", "phone", "email") if doc.get(f) and doc.get(f) == twin.get(f)],
            "twin_merged": bool(twin.get("merged_into")), "can_merge": not twin.get("merged_into") and not doc.get("merged_into")}


# ------------------------------------------------------------------- approved but not in the CRM, skipped


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=300, seconds=3600)
def get_not_in_crm(page: int = 1) -> dict:
    """Approved prospects that have no CRM lead, each with the reason and the next step."""
    _require_viewer()
    company = current_company()
    from reckon_sales_agent.crm_sync import _syncable

    where = [["company", "=", company], ["review_status", "=", "Approved"], ["crm_lead", "is", "not set"],
             ["merged_into", "is", "not set"]]
    total = _count(where)
    start, page_no = qf.window(total, qf.page_number(page))
    rows = frappe.get_list("Sales Prospect", filters=where, order_by="modified desc", start=start,
                           page_length=qf.PAGE_SIZE,
                           fields=["name", "business_name", "city", "source_type", "website", "email", "phone",
                                   "merged_into", "provenance_json", "modified"])
    for row in rows:
        row["reason"] = explain.not_in_crm_reason(row, _syncable(frappe._dict(row)))
        row["reason"]["text"] = _(row["reason"]["text"])
        row.pop("provenance_json", None)
    return {"rows": rows, "total": total, "page": page_no, "page_size": qf.PAGE_SIZE}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=3600)
def get_skipped_log() -> dict:
    """Records the discovery runner skipped (outside the market, or matching an exclude word).

    The runner drops them before anything is stored and no DocType keeps them, so there is nothing to list yet.
    """
    _require_viewer()
    current_company()
    return {"available": False, "rows": [],
            "message": _("Records that a search skipped because they were outside your market or matched a word you "
                         "excluded are not kept yet, so they cannot be listed. Turning on the skipped-records log in the "
                         "settings will keep them from now on.")}


# ------------------------------------------------------------------------------------------- saved views


def _views() -> dict:
    data = _json(frappe.defaults.get_user_default(VIEWS_KEY), {})
    return data if isinstance(data, dict) else {}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=300, seconds=3600)
def list_views() -> list[dict]:
    _require_viewer()
    current_company()
    return [{"name": name, "filters": qf.clean(v.get("filters")), "sort": qf.sort_key(v.get("sort"))}
            for name, v in sorted(_views().items()) if isinstance(v, dict)]


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def save_view(name: str, filters=None, sort: str = "best") -> list[dict]:
    """Keep the current filters and sort under a name, for this user only."""
    _require_viewer()
    current_company()
    title = " ".join(str(name or "").split())[:40]
    if not title:
        frappe.throw(_("Give the view a name."))
    views = _views()
    if title not in views and len(views) >= MAX_VIEWS:
        frappe.throw(_("You can keep {0} views. Delete one first.").format(MAX_VIEWS))
    views[title] = {"filters": qf.clean(_json(filters, {})), "sort": qf.sort_key(sort)}
    frappe.defaults.set_user_default(VIEWS_KEY, json.dumps(views, sort_keys=True, ensure_ascii=False))
    return list_views()


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=3600)
def delete_view(name: str) -> list[dict]:
    _require_viewer()
    current_company()
    views = _views()
    views.pop(" ".join(str(name or "").split())[:40], None)
    frappe.defaults.set_user_default(VIEWS_KEY, json.dumps(views, sort_keys=True, ensure_ascii=False))
    return list_views()
