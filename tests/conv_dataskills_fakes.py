"""Fakes for the data skill tests: an in-memory record store that obeys the query's filters, and a backend over it. No Frappe."""
from __future__ import annotations

from conv_assistant_fakes import FakePorts

from reckon_sales_agent.conversations.assistant.data_guard import (
    DEFAULT_DAILY_CAP,
    Identity,
    Query,
    SkillConfig,
)

NOW = "2026-12-14 12:00:00"

ROWS = {
    "Sales Meeting": [
        {"company": "Acme", "prospect": "P-ann", "title": "Product demo", "status": "Booked", "starts_on": "2026-12-20 10:00:00",
         "ends_on": "2026-12-20 10:30:00", "mode": "Video call", "location": "", "outcome_notes": "INTERNAL: price floor 400",
         "assigned_to": "sales@acme.com"},
        {"company": "Acme", "prospect": "P-ann", "title": "Kick-off", "status": "Held", "starts_on": "2026-11-01 09:00:00",
         "ends_on": "2026-11-01 09:30:00", "mode": "Phone", "location": "", "outcome_notes": "x", "assigned_to": "a"},
        {"company": "Acme", "prospect": "P-bob", "title": "Bob private meeting", "status": "Booked",
         "starts_on": "2026-12-22 11:00:00", "ends_on": "2026-12-22 11:30:00", "mode": "Phone", "location": "", "outcome_notes": "",
         "assigned_to": "a"},
        {"company": "Rival", "prospect": "P-ann", "title": "Rival meeting for same id", "status": "Booked",
         "starts_on": "2026-12-21 10:00:00", "ends_on": "2026-12-21 10:30:00", "mode": "Phone", "location": "", "outcome_notes": "",
         "assigned_to": "a"},
    ],
    "Sales Conversation": [
        {"company": "Acme", "prospect": "P-ann", "display_id": "C-7", "title": "Late parcel", "status": "Open",
         "last_activity_at": "2026-12-13 10:00:00", "resolved_on": None, "deleted_on": None, "labels_text": "vip, angry"},
        {"company": "Acme", "prospect": "P-ann", "display_id": "C-3", "title": "Old question", "status": "Resolved",
         "last_activity_at": "2026-10-01 10:00:00", "resolved_on": "2026-10-02 10:00:00", "deleted_on": None, "labels_text": ""},
    ],
    "Sales Order": [
        {"company": "Acme", "customer": "CUST-ann", "name": "SO-1", "transaction_date": "2026-12-05", "status": "To Deliver",
         "delivery_status": "Partly Delivered", "per_delivered": 40, "currency": "BDT", "grand_total": 2500, "docstatus": 1,
         "shipping_address_name": "Ann home, 12 Road 5", "total_cost": 900},
        {"company": "Acme", "customer": "CUST-ann", "name": "SO-0", "transaction_date": "2026-10-05", "status": "Completed",
         "delivery_status": "Fully Delivered", "per_delivered": 100, "currency": "BDT", "grand_total": 800, "docstatus": 1},
        {"company": "Acme", "customer": "CUST-bob", "name": "SO-9", "transaction_date": "2026-12-06", "status": "To Deliver",
         "delivery_status": "Not Delivered", "per_delivered": 0, "currency": "BDT", "grand_total": 8888, "docstatus": 1},
        {"company": "Rival", "customer": "CUST-ann", "name": "SO-R", "transaction_date": "2026-12-06", "status": "To Deliver",
         "delivery_status": "Not Delivered", "per_delivered": 0, "currency": "BDT", "grand_total": 6666, "docstatus": 1},
        {"company": "Acme", "customer": "CUST-ann", "name": "SO-D", "transaction_date": "2026-12-07", "status": "Draft",
         "delivery_status": "", "per_delivered": 0, "currency": "BDT", "grand_total": 1, "docstatus": 0},
    ],
    "Sales Invoice": [
        {"company": "Acme", "customer": "CUST-ann", "name": "INV-1", "posting_date": "2026-12-01", "due_date": "2026-12-31",
         "status": "Unpaid", "currency": "BDT", "grand_total": 1500, "outstanding_amount": 1500, "docstatus": 1,
         "cost_center": "Main", "margin": 33},
        {"company": "Acme", "customer": "CUST-ann", "name": "INV-0", "posting_date": "2026-11-01", "due_date": "2026-11-30",
         "status": "Paid", "currency": "BDT", "grand_total": 500, "outstanding_amount": 0, "docstatus": 1},
        {"company": "Acme", "customer": "CUST-bob", "name": "INV-9", "posting_date": "2026-12-02", "due_date": "2026-12-31",
         "status": "Unpaid", "currency": "BDT", "grand_total": 9999, "outstanding_amount": 9999, "docstatus": 1},
        {"company": "Rival", "customer": "CUST-ann", "name": "INV-R", "posting_date": "2026-12-02", "due_date": "2026-12-31",
         "status": "Unpaid", "currency": "BDT", "grand_total": 7777, "outstanding_amount": 7777, "docstatus": 1},
    ],
}


def _test(row: dict, field: str, op: str, value) -> bool:
    have = row.get(field)
    if op == "=":
        return have == value
    if op == "is":
        return have in (None, "") if value == "not set" else have not in (None, "")
    if op == "like":
        return have is not None and str(value).strip("%").lower() in str(have).lower()
    if op == "in":
        return have in value
    if op == "not in":
        return have not in value
    if op == ">=":
        return have is not None and str(have) >= str(value)
    if op == "<":
        return have is not None and str(have) < str(value)
    if op == ">":
        return have is not None and have > value
    raise AssertionError(f"operator not supported by the fake: {op}")


class FakeData:
    """Implements data_skills.DataBackend over ROWS. ``queries`` records every query so tests can assert on them."""

    def __init__(self, company="Acme", conversation="C1", prospect="P-ann", verified=True, crm_lead="LEAD-ann",
                 customer="CUST-ann", blocked="", enable=("my_meetings", "my_conversations", "my_orders", "my_invoices", "my_lead_status"),
                 configs=None, today=0, in_conversation=0, fail=False):
        self.company, self.conversation = company, conversation
        self._identity = Identity(company, conversation, prospect, crm_lead, customer, verified, blocked=blocked)
        self._configs = configs if configs is not None else {n: SkillConfig(n, True) for n in enable}
        self.today, self.in_conversation, self.fail = today, in_conversation, fail
        self.queries: list[Query] = []
        self.audits: list[tuple] = []

    def identity(self):
        return self._identity

    def configs(self):
        return self._configs

    def now_iso(self):
        return NOW

    def fetch(self, query: Query):
        self.queries.append(query)
        if self.fail:
            raise RuntimeError("database says no, token=SECRET")
        rows = [r for r in ROWS.get(query.doctype, []) if all(_test(r, f, op, v) for f, op, v in query.filters)]
        return [{k: r.get(k) for k in query.fields} for r in rows[: query.limit]]

    def calls_today(self, skill):
        return self.today

    def calls_in_conversation(self):
        return self.in_conversation

    def audit(self, skill, outcome, reason, rows, arg_names):
        self.audits.append((skill, outcome, reason, rows, tuple(arg_names)))


class DataPorts(FakePorts):
    def __init__(self, data: FakeData | None, **kw):
        super().__init__(**kw)
        self._data = data

    def data(self):
        return self._data


def pick(skill, **args):
    return {"skill": skill, "args": args}


def answer(text, ids=("P1",), check="Supported"):
    return {"answer": text, "used_passage_ids": list(ids), "self_check": check, "needs_human": False, "language": "en"}


__all__ = ["DEFAULT_DAILY_CAP", "DataPorts", "FakeData", "answer", "pick"]
