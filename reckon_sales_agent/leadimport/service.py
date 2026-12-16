"""Lead import v2 on the Frappe side: preview, the background job, its status and the error file.

Rules (pure parts live in ``mapper``, ``clean``, ``classify``, ``errors``):

* Nothing is saved by the preview. The import creates Sales Prospect records with review status Pending and source type
  ``import``; people review them before anything is sent. Rows that match an existing prospect, a CRM lead or the
  do-not-contact list are left out and listed in the error file; an existing record is never changed.
* The person who imports states how these people were gathered (they agreed, they are the company's customers, or the list
  is public business information). That statement is stored on every record (consent source and date, and provenance).
* The job runs in small batches. After each batch the position and the counts are committed together, so a stopped job
  (worker restart, budget used up) is resumed from where it stopped. The worker re-checks the Company's subscription, the
  starter's permission and the monthly budget at the start and before every batch.
"""

from __future__ import annotations

import json
from collections.abc import Iterable

import frappe
from frappe import _
from frappe.utils import now_datetime, nowdate

from reckon_sales_agent.campaigns import tags as tag_rules
from reckon_sales_agent.constants import APPROVER_ROLES, USAGE_DISCOVERY
from reckon_sales_agent.discovery.normalize import (
    fit_length,
    normalize_domain,
    normalize_email,
    normalize_name,
    normalize_phone,
    value_hash,
)
from reckon_sales_agent.leadimport import classify as rules
from reckon_sales_agent.leadimport import clean, errors, mapper, sheets
from reckon_sales_agent.usage import QuotaExceeded, assert_entitled, remaining, reserve

SOURCE_TYPE = "import"
BATCH = 200
CHUNK = 400  # values per "in" query
MAX_STORED_PROBLEMS = 20000
EXAMPLE_ROWS = 5
VERSION = 2

BASES = {
    "consent": "These people agreed to hear from us",
    "customers": "They are our own customers or contacts",
    "public": "Public business information (directory, website, trade list)",
    "other": "Another source",
}
MODES = ("leads", "people")


# Reading the source ----------------------------------------------------------


def read_source(csv_text: str = "", sheet_url: str = "") -> str:
    """CSV text from an uploaded file or a shared Google Sheet link."""
    try:
        text = sheets.fetch_csv(sheet_url) if (sheet_url or "").strip() else csv_text
        mapper.parse_table(text)  # fail early, in plain words
    except ValueError as exc:
        frappe.throw(_(str(exc)))
    return text


def _options(raw: dict | None) -> dict:
    raw = raw or {}
    basis = raw.get("basis") if raw.get("basis") in BASES else "other"
    statement = " ".join(str(raw.get("statement") or "").split())[:500]
    mode = raw.get("mode") if raw.get("mode") in MODES else "leads"
    return {"basis": basis, "statement": statement, "mode": mode, "tags": tag_rules.to_text(raw.get("tags")) or "",
            "country": str(raw.get("country") or "").strip()[:60] or clean.DEFAULT_COUNTRY,
            "label": " ".join(str(raw.get("label") or "").split())[:140], "file_name": str(raw.get("file_name") or "")[:140]}


def _leads(rows: list[list[str]], mapping: list[str], country: str) -> list[clean.Lead]:
    return [clean.clean_row(row, mapping, number, country) for number, row in enumerate(rows, start=2)]


# What already exists ---------------------------------------------------------


def _chunks(values: Iterable[str], size: int = CHUNK) -> Iterable[list[str]]:
    items = sorted(set(v for v in values if v))
    for start in range(0, len(items), size):
        yield items[start:start + size]


def load_known(company: str, leads: list[clean.Lead], crm: set | None = None) -> rules.Known:
    """What exists for ``company`` that these leads could clash with (prospects, CRM leads, do-not-contact list)."""
    known = rules.Known()
    base = {"company": company, "review_status": ["!=", "Merged"]}
    emails = {lead.email for lead in leads if lead.email}
    phones = {lead.phone for lead in leads if lead.phone}
    domains = {lead.domain for lead in leads if lead.domain}
    names = {lead.name_key for lead in leads if lead.name_key and lead.city}
    for column, key, values in (("email", "e", emails), ("domain", "d", domains)):
        for part in _chunks(values):
            for value in frappe.get_all("Sales Prospect", filters={**base, column: ["in", part]}, pluck=column):
                known.prospect_keys.add((key, str(value).lower() if key == "e" else value))
    for part in _chunks(phones):
        for row in frappe.get_all("Sales Prospect", filters={**base, "normalized_phone": ["in", part]},
                                  fields=["normalized_phone", "business_name"]):
            known.prospect_phone_names.setdefault(row.normalized_phone, set()).add(row.business_name or "")
    for part in _chunks(names):
        for row in frappe.get_all("Sales Prospect", filters={**base, "normalized_name": ["in", part]},
                                  fields=["normalized_name", "city"]):
            if row.city:
                known.prospect_name_city.add((row.normalized_name, row.city.lower()))
    known.crm_keys = crm if crm is not None else crm_keys(company)
    known.suppressed_keys = _suppressed(company, leads)
    return known


def crm_keys(company: str) -> set[tuple[str, str]]:
    """Email, phone and website domain of this Company's CRM leads. Empty when CRM is not set up for tenants."""
    if not frappe.db.exists("DocType", "CRM Lead") or not frappe.db.has_column("CRM Lead", "rsa_company"):
        return set()
    keys: set[tuple[str, str]] = set()
    for row in frappe.get_all("CRM Lead", filters={"rsa_company": company}, fields=["email", "mobile_no", "phone", "website"],
                              limit=100000):
        email = normalize_email(row.email)
        if email:
            keys.add(("e", email))
        for number in (row.mobile_no, row.phone):
            phone = normalize_phone(number)
            if phone:
                keys.add(("p", phone))
        domain = normalize_domain(row.website)
        if domain:
            keys.add(("d", domain))
    return keys


def _suppressed(company: str, leads: list[clean.Lead]) -> set[tuple[str, str]]:
    """The (kind, value) pairs of these leads that are on the Company's active do-not-contact list."""
    by_hash: dict[str, tuple[str, str]] = {}
    for lead in leads:
        for kind, value in rules.suppression_keys(lead):
            entry = {"e": "Email", "p": "Phone", "d": "Domain"}[kind]
            digest = value_hash(entry, value)
            if digest:
                by_hash[digest] = (kind, value)
    hit: set[tuple[str, str]] = set()
    for part in _chunks(by_hash):
        for digest in frappe.get_all("Sales Suppression Entry", pluck="value_hash",
                                     filters={"company": company, "active": 1, "value_hash": ["in", part],
                                              "channel": ["in", ["All", "Email"]]}):
            hit.add(by_hash[digest])
    return hit


# Preview ---------------------------------------------------------------------


def preview(company: str, text: str, mapping=None, options: dict | None = None) -> dict:
    """Nothing is saved. Without a mapping, the guessed one is used."""
    opts = _options(options)
    try:
        headers, rows = mapper.parse_table(text)
    except ValueError as exc:
        frappe.throw(_(str(exc)))
    guess = mapper.suggest_mapping(headers)
    chosen = mapper.clean_mapping(mapping, len(headers)) if mapping else guess
    out = {"headers": headers, "mapping": chosen, "suggested": guess, "total": len(rows), "sample": rows[:5],
           "fields": list(mapper.FIELDS), "bases": BASES, "summary": None, "problem": mapper.validate_mapping(chosen)}
    if out["problem"]:
        return out
    leads = _leads(rows, chosen, opts["country"])
    known = load_known(company, leads)
    seen: set = set()
    summary = rules.Summary()
    for lead in leads:
        summary.add(lead, rules.classify(lead, known, seen), EXAMPLE_ROWS)
    out["summary"] = summary.as_dict()
    return out


# Starting and the worker -----------------------------------------------------


def can_import(user: str) -> bool:
    return user == "Administrator" or bool(set(frappe.get_roles(user)) & APPROVER_ROLES)


def start(company: str, user: str, text: str, mapping, options: dict | None) -> str:
    """Queue a lead import. Returns the Sales Import Job name."""
    opts = _options(options)
    if len(opts["statement"]) < 10:
        frappe.throw(_("Say how these people were gathered or how they agreed (for example: customers who asked for our "
                       "newsletter, or a public trade directory)."))
    try:
        headers, rows = mapper.parse_table(text)
    except ValueError as exc:
        frappe.throw(_(str(exc)))
    chosen = mapper.clean_mapping(mapping, len(headers))
    problem = mapper.validate_mapping(chosen)
    if problem:
        frappe.throw(_(problem))
    job = frappe.get_doc({
        "doctype": "Sales Import Job", "company": company, "label": opts["label"] or opts["file_name"] or _("Lead import"),
        "status": "Queued", "file_name": opts["file_name"], "tags": opts["tags"] or None,
        "source_label": SOURCE_TYPE, "consent_statement": f"{BASES[opts['basis']]}: {opts['statement']}"[:500],
        "total": len(rows), "started_by": user, "started_on": now_datetime(), "payload": text,
        "mapping": json.dumps({"v": VERSION, "columns": chosen, "options": opts, "prepared": False, "cursor": 0}),
    }).insert(ignore_permissions=True)
    frappe.db.commit()
    _enqueue(job.name)
    return job.name


def start_people(company: str, user: str, text: str, mapping, options: dict | None) -> str:
    """The same file and column choices, imported as the People import does: people who already agreed, approved at once."""
    from reckon_sales_agent.campaigns import import_service, importer

    opts = _options(options)
    columns = [m if m in importer.IMPORT_FIELDS else "" for m in (mapping or [])]
    return import_service.start(company, user, text, columns, opts["label"], opts["tags"], opts["label"] or "csv",
                                opts["statement"], opts["file_name"])


def _enqueue(job: str) -> None:
    frappe.enqueue("reckon_sales_agent.leadimport.service.run_job", queue="long", timeout=3600, import_job=job)


def is_lead_job(job) -> bool:
    try:
        return json.loads(job.mapping or "{}").get("v") == VERSION
    except (ValueError, AttributeError):
        return False


def resume(company: str, user: str, name: str) -> str:
    job = frappe.get_doc("Sales Import Job", name)
    if job.company != company or not is_lead_job(job):
        frappe.throw(_("That import is not available."), frappe.PermissionError)
    if job.status != "Failed" or not job.payload:
        frappe.throw(_("Only an import that stopped can be continued."))
    job.db_set({"status": "Queued", "started_by": user})
    frappe.db.commit()
    _enqueue(name)
    return name


def discard(company: str, name: str) -> None:
    """Drop a stopped import's saved file (its rows already imported stay)."""
    job = frappe.get_doc("Sales Import Job", name)
    if job.company != company or not is_lead_job(job):
        frappe.throw(_("That import is not available."), frappe.PermissionError)
    if job.status in ("Queued", "Running"):
        frappe.throw(_("Wait for this import to stop first."))
    job.db_set({"payload": None})


STALE_PAYLOAD_DAYS = 7


def stale_cutoff(now, days: int = STALE_PAYLOAD_DAYS):
    """The moment before which a stopped import's saved file is dropped (pure)."""
    from frappe.utils import add_days

    return add_days(now, -days)


def purge_stale_payloads() -> int:
    """Daily: drop the saved file of imports that stopped (Failed) more than a week ago. Imported rows stay.

    A Done job already cleared its file; a Queued or Running job is never touched.
    """
    cutoff = stale_cutoff(now_datetime())
    names = frappe.get_all("Sales Import Job", filters={"status": "Failed", "modified": ["<", cutoff], "payload": ["is", "set"]},
                           pluck="name", limit=500)
    for name in names:
        frappe.db.set_value("Sales Import Job", name, "payload", None, update_modified=False)
    return len(names)


def _state(job) -> dict:
    return json.loads(job.mapping)


def _save_state(job, state: dict, **fields) -> None:
    job.db_set({"mapping": json.dumps(state), **fields})
    frappe.db.commit()


def _stop(job, state: dict, note: str, counts: dict, problems: list[dict]) -> None:
    state["note"] = note
    _save_state(job, state, status="Failed", finished_on=now_datetime(), problems=json.dumps(problems), **counts)


LIMIT_NOTE = "The monthly limit for new prospects is used up. Continue after it renews or the plan is raised."


def run_job(import_job: str) -> None:
    job = frappe.get_doc("Sales Import Job", import_job)
    if job.status not in ("Queued", "Running") or not is_lead_job(job):
        return
    state = _state(job)
    problems: list[dict] = json.loads(job.problems or "[]")
    counts = {"created": job.created or 0, "updated": job.updated or 0, "skipped": job.skipped or 0,
              "repeats": job.repeats or 0, "suppressed": job.suppressed or 0, "processed": job.processed or 0}
    state.pop("note", None)
    try:
        # The worker trusts nothing from when the job was queued: Company, subscription and the starter's permission.
        if not frappe.db.exists("Company", job.company):
            return _stop(job, state, "The Company no longer exists.", counts, problems)
        assert_entitled(job.company)
        if not can_import(job.started_by):
            return _stop(job, state, "The person who started this import can no longer import people.", counts, problems)
        job.db_set("status", "Running")
        rows = mapper.parse_table(job.payload)[1]
        leads = _leads(rows, state["columns"], state["options"]["country"])
        # Rows that can never import (unusable, repeated in the file) are decided once, from the whole file.
        seen: set = set()
        outcomes = [rules.classify(lead, rules.Known(), seen) for lead in leads]
        if not state.get("prepared"):
            for lead, outcome in zip(leads, outcomes, strict=True):
                if outcome in (rules.REJECTED, rules.REPEAT):
                    counts["skipped" if outcome == rules.REJECTED else "repeats"] += 1
                    _add_problem(problems, lead, outcome, rows)
            state["prepared"] = True
            _save_state(job, state, problems=json.dumps(problems), **counts)
        crm = crm_keys(job.company)
        position = int(state.get("cursor", 0))
        while position < len(leads):
            room = remaining(job.company, USAGE_DISCOVERY)
            if room < 1 and any(o == rules.IMPORT for o in outcomes[position:]):
                return _stop(job, state, LIMIT_NOTE, counts, problems)
            end = min(position + BATCH, len(leads))
            size = end - position
            batch_counts, batch_problems = dict(counts), []
            used, reached = _run_batch(job, state, leads[position:end], outcomes[position:end], crm, rows, batch_problems,
                                       batch_counts, room)
            if used:
                reserve(job.company, USAGE_DISCOVERY, used, job)
            counts.update(batch_counts)
            problems.extend(batch_problems)
            position += reached
            state["cursor"] = position
            counts["processed"] = position
            _save_state(job, state, problems=json.dumps(problems), **counts)
            if reached < size:  # the budget ran out inside this batch
                return _stop(job, state, LIMIT_NOTE, counts, problems)
        _save_state(job, state, status="Done", finished_on=now_datetime(), payload=None, problems=json.dumps(problems),
                    **counts)
    except QuotaExceeded:
        frappe.db.rollback()
        _stop(job, state, LIMIT_NOTE, counts, problems)
    except Exception:
        frappe.db.rollback()
        frappe.log_error(title="Sales Agent lead import failed", reference_doctype="Sales Import Job", reference_name=import_job)
        _stop(job, state, "The import stopped because of a problem. It can be continued.", counts, problems)


def _add_problem(problems: list[dict], lead: clean.Lead, outcome: str, rows: list[list[str]]) -> None:
    if len(problems) < MAX_STORED_PROBLEMS:
        problems.append(errors.problem(lead.row, rules.reason(lead, outcome), rows[lead.row - 2]))


def _run_batch(job, state, batch, outcomes, crm, rows, problems, counts, room: int) -> tuple[int, int]:
    """Store one batch. Returns (new prospects created, rows of the batch used). Fewer rows than the batch means the
    monthly budget ran out before the next new prospect."""
    known = load_known(job.company, [lead for lead, o in zip(batch, outcomes, strict=True) if o == rules.IMPORT], crm)
    tags = tag_rules.normalize(state["options"].get("tags"))
    statement = job.consent_statement or ""
    created = 0
    for index, (lead, outcome) in enumerate(zip(batch, outcomes, strict=True)):
        if outcome != rules.IMPORT:
            continue
        outcome = rules.classify(lead, known)  # database facts only; repeats were decided for the whole file
        if outcome == rules.IMPORT:
            if created >= room:
                return created, index
            create_prospect(job, lead, tags, statement)
            counts["created"] += 1
            created += 1
        else:
            counts["suppressed" if outcome == rules.SUPPRESSED else "updated"] += 1
            _add_problem(problems, lead, outcome, rows)
    return created, len(batch)


def create_prospect(job, lead: clean.Lead, tags: list[str], statement: str) -> str:
    now = now_datetime()
    values = lead.as_values()
    provenance = {name: {"source": SOURCE_TYPE, "import": job.name, "statement": statement[:300], "by": job.started_by,
                         "on": nowdate()} for name, value in values.items() if value}
    doc = frappe.get_doc({
        "doctype": "Sales Prospect", "company": job.company, **{k: (v or None) for k, v in values.items()},
        "source_type": SOURCE_TYPE, "external_id": f"{job.name}:row-{lead.row}"[:140], "first_seen": now, "last_seen": now,
        "review_status": "Pending",
        "tags": tag_rules.to_text(tag_rules.add(lead.tags, tags)) or None, "sources_seen": SOURCE_TYPE,
        "consent_source": statement[:140], "consent_date": nowdate(), "provenance_json": json.dumps(provenance, sort_keys=True),
        "review_notes": f"Imported by {job.started_by} ({job.name}, row {lead.row}).",
        "domain": lead.domain or None, "normalized_name": normalize_name(lead.business_name),
        "normalized_phone": lead.phone or None,
    })
    for field in doc.meta.get("fields", {"fieldtype": "Data"}):
        value = doc.get(field.fieldname)
        if isinstance(value, str):
            doc.set(field.fieldname, fit_length(value, field.length or 140, url=field.options == "URL"))
    doc.insert(ignore_permissions=True)
    return doc.name


# Status and the error file ---------------------------------------------------


def status(job_name: str) -> dict:
    job = frappe.get_doc("Sales Import Job", job_name)
    state = json.loads(job.mapping or "{}") if is_lead_job(job) else {}
    problems = json.loads(job.problems or "[]")
    return {"name": job.name, "label": job.label, "status": job.status, "total": job.total, "processed": job.processed,
            "created": job.created, "already_known": job.updated, "skipped": job.skipped, "repeats": job.repeats,
            "suppressed": job.suppressed, "note": state.get("note", ""), "can_resume": bool(job.status == "Failed" and job.payload),
            "problem_count": len(problems), "problems": [{"row": p["row"], "reason": p["reason"]} for p in problems[:12]]}


def error_file(job_name: str) -> dict:
    """The rows that were left out, as CSV text with the original cells and the reason."""
    job = frappe.get_doc("Sales Import Job", job_name)
    problems = json.loads(job.problems or "[]")
    headers = []
    if job.payload:
        headers = mapper.parse_table(job.payload)[0]
    else:
        width = max((len(p.get("cells", [])) for p in problems), default=0)
        headers = [f"Column {i + 1}" for i in range(width)]
    return {"file_name": f"{(job.label or 'import')[:60]} - left out.csv", "csv": errors.error_csv(headers, problems)}
