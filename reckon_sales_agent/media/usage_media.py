"""Media usage overview (RSA-511): plain totals per Company and month, estimate versus actual. Pure over a BudgetStore."""

from __future__ import annotations

from reckon_sales_agent.media import budget as bud


def overview(store: bud.BudgetStore, company: str, period: str, monthly_limit: float) -> dict:
    """What the usage page shows. ``total_counted`` always equals the sum of the jobs' counted costs."""
    rows = store.rows(company, period)
    summary = bud.monthly_summary(rows)
    summary.update(bud.breakdown(rows))
    metrics = getattr(store, "metric_rows", None)
    summary.update(metric_totals(metrics(company, period) if metrics else []))
    summary.update({"period": period, "monthly_limit": monthly_limit,
                    "remaining": max(round(monthly_limit - summary["total_counted"], 6), 0.0),
                    "difference_vs_estimate": round(summary["actual"] - summary["estimate_of_finished"], 6)})
    return summary


def metric_totals(rows: list[bud.UsageRow]) -> dict:
    """Fallback rate and provider latency for the month, from the metric rows (blueprint 6.4, observability)."""
    metrics = [r for r in rows if r.row_type == "Metric"]
    fallbacks = sum(r.quantity for r in metrics if r.category == "fallback")
    calls = sum(r.quantity for r in metrics if r.category == "provider_call")
    latencies = [r.latency_ms for r in metrics if r.category == "latency" and r.latency_ms]
    return {"fallbacks": int(fallbacks), "provider_calls": int(calls),
            "fallback_rate": round(fallbacks / calls, 4) if calls else 0.0,
            "provider_errors": int(sum(r.quantity for r in metrics if r.category == "provider_error")),
            "avg_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
            "max_latency_ms": max(latencies, default=0)}
