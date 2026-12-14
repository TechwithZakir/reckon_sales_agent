"""Frappe implementations of the execution service's ports. Imports Frappe: not loaded by unit tests of the core.

Checkpoints live in a dedicated table ``__sales_agent_checkpoint`` (Frappe's ``__`` prefix marks internal tables such
as ``__Auth``), not in a DocType, so they never appear in desk lists, reports, permissions or tenant list queries.
The lead's migrate hook (or the first write) creates it with ``ensure_checkpoint_table``.
"""

from __future__ import annotations

import json
from datetime import datetime

import frappe

from reckon_sales_agent.constants import (
    ADMIN_ROLE,
    APPROVER_ROLES,
    MANAGER_ROLE,
    USAGE_AI,
    USER_ROLE,
)
from reckon_sales_agent.runtime import state as st
from reckon_sales_agent.runtime.checkpointer import CheckpointAccessDenied, ThreadStore
from reckon_sales_agent.runtime.execution import CHECKPOINT_RETENTION_DAYS, ExecutionService

DOCTYPE = "Agent Execution"
TABLE = "__sales_agent_checkpoint"
LABELS = {st.QUEUED: "Queued", st.RUNNING: "Running", st.WAITING_APPROVAL: "Waiting for approval",
          st.COMPLETED: "Completed", st.FAILED: "Failed", st.CANCELLED: "Cancelled", st.TIMED_OUT: "Timed out"}
STATUS_OF = {label: status for status, label in LABELS.items()}
_FIELD = {"user": "requested_by", "status": "status", "heartbeat": "heartbeat", "started_epoch": "started_on",
          "finished_epoch": "finished_on", "approval_expires": "approval_expires"}
_EPOCH = ("heartbeat", "started_epoch", "finished_epoch", "approval_expires")


def _to_dt(epoch: float | None):
    return datetime.fromtimestamp(epoch) if epoch else None  # same conversion both ways: stable comparisons


def _to_epoch(value) -> float | None:
    return frappe.utils.get_datetime(value).timestamp() if value else None


class FrappeThreadStore(ThreadStore):
    """One row per graph thread, owned by one Company."""

    def __init__(self) -> None:
        ensure_checkpoint_table()

    def load(self, tenant_id: str, thread_id: str) -> str | None:
        row = frappe.db.sql(f"select company, payload from `{TABLE}` where thread_id = %s", (thread_id,))  # noqa: S608
        if not row:
            return None
        if row[0][0] != tenant_id:
            raise CheckpointAccessDenied("This checkpoint belongs to another Company.")
        return row[0][1]

    def save(self, tenant_id: str, thread_id: str, payload: str) -> None:
        row = frappe.db.sql(f"select company from `{TABLE}` where thread_id = %s", (thread_id,))  # noqa: S608
        if row and row[0][0] != tenant_id:
            raise CheckpointAccessDenied("This checkpoint belongs to another Company.")
        if row:
            frappe.db.sql(f"update `{TABLE}` set payload = %s, modified = now() where thread_id = %s",  # noqa: S608
                          (payload, thread_id))
        else:
            frappe.db.sql(f"insert into `{TABLE}` (thread_id, company, payload, modified) values (%s, %s, %s, now())",  # noqa: S608
                          (thread_id, tenant_id, payload))

    def delete(self, tenant_id: str, thread_id: str) -> None:
        row = frappe.db.sql(f"select company from `{TABLE}` where thread_id = %s", (thread_id,))  # noqa: S608
        if row and row[0][0] != tenant_id:
            raise CheckpointAccessDenied("This checkpoint belongs to another Company.")
        frappe.db.sql(f"delete from `{TABLE}` where thread_id = %s", (thread_id,))  # noqa: S608


def ensure_checkpoint_table() -> None:
    """Idempotent. Call from after_migrate. DDL commits implicitly in MariaDB, so never call it mid-transaction."""
    if frappe.db.sql("show tables like %s", (TABLE,)):
        return
    frappe.db.sql_ddl(f"""create table `{TABLE}` (
        thread_id varchar(140) not null primary key,
        company varchar(140) not null,
        payload longtext not null,
        modified datetime(6) not null,
        index company_idx (company), index modified_idx (modified)
    ) engine=InnoDB row_format=dynamic character set=utf8mb4 collate=utf8mb4_unicode_ci""")


def purge_old_checkpoints() -> int:
    """Daily retention: checkpoints of runs that never finished are dropped after CHECKPOINT_RETENTION_DAYS."""
    ensure_checkpoint_table()
    frappe.db.sql(f"delete from `{TABLE}` where modified < date_sub(now(), interval %s day)",  # noqa: S608
                  (CHECKPOINT_RETENTION_DAYS,))
    return 0


class FrappeRepo:
    def create(self, fields: dict) -> str:
        values = {_FIELD.get(k, k): v for k, v in fields.items()}
        values["plan"] = json.dumps(values["plan"])
        values["status"] = LABELS[values["status"]]
        doc = frappe.get_doc({"doctype": DOCTYPE, **values})
        doc.insert(ignore_permissions=True)  # the API has already resolved the Company and checked the user
        return doc.name

    def get(self, execution_id: str) -> dict | None:
        row = frappe.db.get_value(DOCTYPE, execution_id, "*", as_dict=True)
        return self._rec(row) if row else None

    @staticmethod
    def _rec(row) -> dict:
        rec = dict(row)
        rec["user"] = rec.pop("requested_by", None)
        rec["status"] = STATUS_OF.get(rec["status"], rec["status"])
        rec["plan"] = json.loads(rec.get("plan") or "[]")
        for key in _EPOCH:
            rec[key] = _to_epoch(rec.pop(_FIELD[key], None))
        rec["pending_decision"] = json.loads(rec["pending_decision"]) if rec.get("pending_decision") else None
        return rec

    def update(self, execution_id: str, **fields) -> None:
        values = {}
        for key, value in fields.items():
            column = _FIELD.get(key, key)
            if key in _EPOCH:
                value = _to_dt(value)
            if key == "status":
                value = LABELS[value]
            values[column] = value
        frappe.db.set_value(DOCTYPE, execution_id, values, update_modified=False)

    def find_by_key(self, company: str, key: str) -> str | None:
        return frappe.db.get_value(DOCTYPE, {"company": company, "idempotency_key": key}, "name")

    def _list(self, filters: dict) -> list[dict]:
        return [self._rec(r) for r in frappe.get_all(DOCTYPE, filters=filters, fields=["*"], limit=200)]

    def list_running_stale(self, heartbeat_before: float) -> list[dict]:
        return self._list({"status": LABELS[st.RUNNING], "heartbeat": ["<", _to_dt(heartbeat_before)]})

    def list_queued_stale(self, created_before: float) -> list[dict]:
        return self._list({"status": LABELS[st.QUEUED], "modified": ["<", _to_dt(created_before)]})

    def list_waiting_expired(self, now: float) -> list[dict]:
        return self._list({"status": LABELS[st.WAITING_APPROVAL], "approval_expires": ["<", _to_dt(now)]})

    def list_runs(self, company: str | None, status: str | None = None, since: float | None = None, limit: int = 50,
                  start: int = 0) -> list[dict]:
        filters: dict = {}
        if company:
            filters["company"] = company
        if status:
            filters["status"] = LABELS[status]
        if since:
            filters["creation"] = [">=", _to_dt(since)]
        rows = frappe.get_all(DOCTYPE, filters=filters, fields=["*"], order_by="creation desc", limit_start=start,
                              limit_page_length=limit)
        return [self._rec(r) for r in rows]

    def commit(self) -> None:
        frappe.db.commit()  # only the execution service reaches this: nodes never commit

    def rollback(self) -> None:
        frappe.db.rollback()

    def reconnect(self) -> None:
        """A broken connection cannot even roll back: drop it and open a new one (Frappe's own recovery pattern)."""
        try:
            frappe.db.close()
        except Exception:
            pass
        frappe.db.connect()

    def log_error(self, title: str, execution_id: str) -> None:
        frappe.log_error(title=title, reference_doctype=DOCTYPE, reference_name=execution_id)


class FrappeChecks:
    def company_active(self, company: str) -> bool:
        return bool(frappe.db.exists("Company", company))

    def entitled(self, company: str) -> bool:
        from reckon_sales_agent.usage import NotEntitled, assert_entitled

        try:
            assert_entitled(company)
        except NotEntitled:
            return False
        return True

    def user_can(self, company: str, user: str, action: str) -> bool:
        from reckon_sales_agent.crm_tenancy import get_tenant_company

        if not frappe.db.get_value("User", user, "enabled"):
            return False
        roles = set(frappe.get_roles(user))
        wanted = {ADMIN_ROLE, MANAGER_ROLE, USER_ROLE, *APPROVER_ROLES} if action == "view" else set(APPROVER_ROLES)
        if user == "Administrator":
            return True
        if not roles & wanted:
            return False
        if roles & {"System Manager", "Reckon Vendor Superuser"}:  # platform staff act across Companies
            return True
        return get_tenant_company(user) == company

    def budget_available(self, company: str) -> bool:
        from reckon_sales_agent.usage import remaining

        return remaining(company, USAGE_AI) > 0

    def kill_switch(self, company: str) -> bool:
        from reckon_sales_agent.usage import get_settings

        return bool(get_settings(company).kill_switch)

    def media_budget_available(self, company: str, amount: float) -> bool:
        """Room left in this month's media budget (the same ledger and limit Media Studio reserves against)."""
        import time

        from reckon_sales_agent.media import budget as bud
        from reckon_sales_agent.media.frappe_ports import FrappeBudgetStore

        brand = frappe.db.get_value("Brand Profile", company, "monthly_media_budget") if frappe.db.exists(
            "Brand Profile", company) else None
        monthly = float(brand or 0) or float(frappe.conf.get("rsa_media_monthly_budget") or bud.DEFAULT_MONTHLY_BUDGET)
        left = bud.remaining(FrappeBudgetStore(), company, time.strftime("%Y-%m", time.gmtime()), monthly)
        return left + 1e-9 >= float(amount or 0)


def enqueue(execution_id: str, kind: str) -> None:
    run_count = frappe.db.get_value(DOCTYPE, execution_id, "run_count") or 0
    frappe.enqueue("reckon_sales_agent.runtime.execution.run_execution", queue="long", timeout=st.DEFAULT_TIMEOUT_SECONDS + 300,
                   enqueue_after_commit=True, job_id=f"sales-agent-exec-{execution_id}-{kind}-{run_count}",
                   deduplicate=True, execution_id=execution_id)


def default_service() -> ExecutionService:
    from reckon_sales_agent.runtime.bindings import frappe_binding
    from reckon_sales_agent.runtime.guard import FrappeClaimStore

    return ExecutionService(FrappeRepo(), FrappeChecks(), enqueue, FrappeThreadStore(), bind=frappe_binding,
                            claims=FrappeClaimStore())
