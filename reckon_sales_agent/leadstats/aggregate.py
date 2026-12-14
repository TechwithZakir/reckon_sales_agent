"""Group prospects and discovery jobs into yield rows per source and per campaign (pure: plain dicts in, dicts out).

A *source* is the connector type of the campaign's Source Connector (Smart Sources counts as one source, because one
search fans out to several providers). Cost is an estimate: provider requests (one per finished search, plus retries)
times the unit cost the platform vendor put in site config ``rsa_provider_unit_costs``. Without a unit cost the cost
is ``None`` and the screen says so; it is never shown as zero.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from reckon_sales_agent.leadstats.metrics import (
    estimated_cost,
    estimated_requests,
    rate,
    unit_cost,
)
from reckon_sales_agent.providers.routing import family_of

UNKNOWN = "(unknown)"
NO_CAMPAIGN = "(no campaign)"


def per_request_cost(connector_type: str, unit_costs: Mapping[str, float]) -> float | None:
    if connector_type in unit_costs:
        return unit_costs[connector_type]
    family = family_of(connector_type)
    return unit_costs.get(family) if family else None


def _blank(key: str, label: str = "") -> dict:
    return {"key": key, "label": label or key, "queries": 0, "requests": 0, "results": 0, "created": 0, "duplicates": 0,
            "leads": 0, "contactable": 0, "qualified": 0, "approved": 0, "won": 0, "_cost_known": True, "_cost": 0.0}


def _finish(row: dict) -> dict:
    cost = round(row.pop("_cost"), 4) if row.pop("_cost_known") and row["requests"] else None
    row["cost"] = cost
    row["duplicate_rate"] = rate(row["duplicates"], row["results"])
    row["contact_rate"] = rate(row["contactable"], row["leads"])
    row["qualified_rate"] = rate(row["qualified"], row["leads"])
    row["approved_rate"] = rate(row["approved"], row["leads"])
    row["won_rate"] = rate(row["won"], row["leads"])
    row["cost_per_lead"] = unit_cost(cost, row["created"])
    row["cost_per_qualified"] = unit_cost(cost, row["qualified"])
    return row


def source_type_of(prospect: Mapping, connector_types: Mapping[str, str]) -> str:
    return connector_types.get(prospect.get("source_connector") or "") or prospect.get("source_type") or UNKNOWN


def build_rows(
    prospects: Iterable[Mapping],
    jobs: Iterable[Mapping],
    campaigns: Mapping[str, Mapping],
    connector_types: Mapping[str, str],
    won_leads: set[str],
    unit_costs: Mapping[str, float],
    by: str = "source",
) -> list[dict]:
    """``by`` is "source" or "campaign". Rows are sorted by leads found, most first."""
    rows: dict[str, dict] = {}

    def campaign_source(campaign: str | None) -> str:
        return connector_types.get((campaigns.get(campaign or "") or {}).get("source_connector") or "") or UNKNOWN

    def key_of_campaign(campaign: str | None) -> str:
        return campaign or NO_CAMPAIGN

    def row_for(key: str) -> dict:
        if key not in rows:
            label = key if by == "source" else ((campaigns.get(key) or {}).get("campaign_name") or key)
            rows[key] = _blank(key, label)
        return rows[key]

    for job in jobs:
        campaign = job.get("discovery_campaign")
        source = campaign_source(campaign)
        row = row_for(source if by == "source" else key_of_campaign(campaign))
        requests = estimated_requests(job.get("progress_done"), job.get("retry_count"))
        row["queries"] += int(job.get("progress_done") or 0)
        row["requests"] += requests
        row["created"] += int(job.get("created_count") or 0)
        row["duplicates"] += int(job.get("duplicate_count") or 0)
        row["results"] += int(job.get("created_count") or 0) + int(job.get("duplicate_count") or 0)
        cost = estimated_cost(requests, per_request_cost(source, unit_costs))
        if cost is None:
            row["_cost_known"] = False
        else:
            row["_cost"] += cost

    for p in prospects:
        source = source_type_of(p, connector_types)
        row = row_for(source if by == "source" else key_of_campaign(p.get("discovery_campaign")))
        row["leads"] += 1
        row["contactable"] += p.get("contactability") == "Contactable"
        row["qualified"] += p.get("qualification_status") == "Qualified"
        row["approved"] += p.get("review_status") == "Approved"
        row["won"] += bool(p.get("crm_lead")) and p.get("crm_lead") in won_leads
    return sorted((_finish(r) for r in rows.values()), key=lambda r: (-r["leads"], r["label"]))


def totals(rows: Iterable[Mapping]) -> dict:
    rows = list(rows)
    total = _blank("total", "Total")
    for row in rows:
        for field in ("queries", "requests", "results", "created", "duplicates", "leads", "contactable", "qualified",
                      "approved", "won"):
            total[field] += row[field]
        if row["cost"] is None and row["requests"]:
            total["_cost_known"] = False
        total["_cost"] += row["cost"] or 0.0
    return _finish(total)
