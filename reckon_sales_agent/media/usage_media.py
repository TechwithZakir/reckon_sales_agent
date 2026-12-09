"""Media usage overview (RSA-511): plain totals per Company and month, estimate versus actual. Pure over a BudgetStore."""

from __future__ import annotations

from reckon_sales_agent.media import budget as bud


def overview(store: bud.BudgetStore, company: str, period: str, monthly_limit: float) -> dict:
    """What the usage page shows. ``total_counted`` always equals the sum of the jobs' counted costs."""
    rows = store.rows(company, period)
    summary = bud.monthly_summary(rows)
    summary.update({"period": period, "monthly_limit": monthly_limit,
                    "remaining": max(round(monthly_limit - summary["total_counted"], 6), 0.0),
                    "difference_vs_estimate": round(summary["actual"] - summary["estimate_of_finished"], 6)})
    return summary
