"""Media spend: estimate, reserve (atomic), reconcile, release (pure logic over a store port; RSA-506, RSA-511).

The ledger is the Media Generation Usage rows. A row counts at its estimate while ``reserved`` and at its actual cost
once ``reconciled``; ``released`` rows count nothing. ``reserve`` runs under a per-Company lock so two jobs cannot
both pass the same remaining budget.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from reckon_sales_agent.contracts.errors import BudgetExceeded, ValidationFailed

RESERVED, RECONCILED, RELEASED = "Reserved", "Reconciled", "Released"
DEFAULT_MONTHLY_BUDGET = 5.0         # USD; site config ``rsa_media_monthly_budget`` or the Brand Profile overrides
EPSILON = 1e-9


@dataclass
class UsageRow:
    name: str
    company: str
    job: str
    period: str
    provider: str
    model: str
    estimated_cost: float
    actual_cost: float = 0.0
    status: str = RESERVED
    quantity: float = 1.0
    unit: str = "image"
    currency: str = "USD"

    @property
    def counted(self) -> float:
        return self.actual_cost if self.status == RECONCILED else self.estimated_cost if self.status == RESERVED else 0.0


class BudgetStore(Protocol):
    def lock(self, company: str) -> AbstractContextManager: ...
    def rows(self, company: str, period: str) -> list[UsageRow]: ...
    def add(self, row: UsageRow) -> str: ...
    def get(self, name: str) -> UsageRow | None: ...
    def update(self, name: str, **fields) -> None: ...


def spent(store: BudgetStore, company: str, period: str) -> float:
    return round(sum(r.counted for r in store.rows(company, period)), 6)


def remaining(store: BudgetStore, company: str, period: str, monthly_limit: float) -> float:
    return max(round(monthly_limit - spent(store, company, period), 6), 0.0)


def reserve(store: BudgetStore, company: str, job: str, period: str, provider: str, model: str, amount: float,
            monthly_limit: float, job_limit: float | None = None) -> str:
    """Reserve ``amount`` for one job. Raises BudgetExceeded; otherwise returns the usage row name. One row per job."""
    if amount < 0:
        raise ValidationFailed("The cost could not be worked out.", "negative estimate")
    if job_limit is not None and amount > job_limit + EPSILON:
        raise BudgetExceeded("The estimated cost is above the spending limit you set.", "job limit")
    with store.lock(company):
        for row in store.rows(company, period):
            if row.job == job and row.status != RELEASED:
                return row.name                 # idempotent: a retried job keeps its one reservation
        if spent(store, company, period) + amount > monthly_limit + EPSILON:
            raise BudgetExceeded("This month's picture budget is used up.", "monthly budget")
        return store.add(UsageRow("", company, job, period, provider, model, round(amount, 6)))


def reconcile(store: BudgetStore, usage: str, actual: float, provider: str | None = None,
              model: str | None = None) -> UsageRow:
    row = store.get(usage)
    if row is None:
        raise ValidationFailed("That cost record cannot be found.", "usage missing")
    if row.status == RECONCILED:
        return row
    fields = {"status": RECONCILED, "actual_cost": round(actual, 6)}
    if provider:
        fields.update(provider=provider, model=model or row.model)
    store.update(usage, **fields)
    return store.get(usage)


def release(store: BudgetStore, usage: str) -> None:
    """The provider call never produced a billable picture: free the reservation."""
    row = store.get(usage)
    if row is not None and row.status == RESERVED:
        store.update(usage, status=RELEASED, actual_cost=0.0)


def monthly_summary(rows: list[UsageRow]) -> dict:
    """Plain totals for the usage page: estimate versus actual, and counts."""
    reconciled = [r for r in rows if r.status == RECONCILED]
    return {
        "reserved_estimate": round(sum(r.estimated_cost for r in rows if r.status == RESERVED), 6),
        "actual": round(sum(r.actual_cost for r in reconciled), 6),
        "estimate_of_finished": round(sum(r.estimated_cost for r in reconciled), 6),
        "images": len(reconciled),
        "released": sum(1 for r in rows if r.status == RELEASED),
        "total_counted": round(sum(r.counted for r in rows), 6),
    }
