"""Data-source quality and cost in ledger units (LA-ANA). Pure: plain dicts in, dicts out. Counts only, no lead details.

Cost is the Company's own usage-ledger units (``Discovery Result`` rows), never a currency price. A source with no
ledger rows has ``units`` of ``None`` (shown as a dash), never zero.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from reckon_sales_agent.leadstats.aggregate import UNKNOWN, source_type_of
from reckon_sales_agent.leadstats.metrics import rate, unit_cost

MIN_SAMPLE = 20  # fewer leads than this: too few to judge
KEEP_RATE = 50.0
WEAK_RATE = 20.0
COUNT_FIELDS = ("found", "approved", "rejected", "duplicates", "valid_email", "has_phone")


def _blank(source: str) -> dict:
    row = {"source": source, "units": None}
    row.update({f: 0 for f in COUNT_FIELDS})
    return row


def verdict(found: int, approved: int, rejected: int, min_sample: int = MIN_SAMPLE) -> dict:
    """A code and the plain-language key for one source. The sample guard comes first."""
    if found < min_sample:
        return {"code": "too_few", "text": "Too few leads to judge yet ({0} so far, at least {1} needed)."}
    decided = approved + rejected
    if not decided:
        return {"code": "unreviewed", "text": "No leads reviewed yet. Review some to see if this source is worth keeping."}
    pct = rate(approved, decided) or 0.0
    if pct >= KEEP_RATE:
        return {"code": "keep", "text": "Worth keeping: {0}% of reviewed leads were approved ({1} of {2})."}
    if pct >= WEAK_RATE:
        return {"code": "mixed", "text": "Mixed results: {0}% of reviewed leads were approved ({1} of {2}). Keep it, but watch it."}
    return {"code": "drop", "text": "Not worth keeping at the moment: only {0}% of reviewed leads were approved ({1} of {2})."}


def finish(row: dict, min_sample: int = MIN_SAMPLE) -> dict:
    decided = row["approved"] + row["rejected"]
    row["approval_rate"] = rate(row["approved"], decided)
    row["units_per_approved"] = unit_cost(row["units"], row["approved"])
    v = verdict(row["found"], row["approved"], row["rejected"], min_sample)
    row["verdict"] = v["code"]
    row["verdict_text"] = v["text"]
    row["verdict_args"] = ([row["found"], min_sample] if v["code"] == "too_few"
                           else [row["approval_rate"], row["approved"], decided] if v["code"] in ("keep", "mixed", "drop") else [])
    return row


def build_quality(
    prospects: Iterable[Mapping],
    connector_types: Mapping[str, str],
    units_by_source: Mapping[str, int | float],
    duplicates_by_source: Mapping[str, int] | None = None,
    min_sample: int = MIN_SAMPLE,
) -> list[dict]:
    """One row per source, most leads first. Prospects merged into another count as duplicates, not as found leads."""
    rows: dict[str, dict] = {}

    def row_for(source: str) -> dict:
        return rows.setdefault(source, _blank(source))

    for p in prospects:
        row = row_for(source_type_of(p, connector_types))
        if p.get("review_status") == "Merged":
            row["duplicates"] += 1
            continue
        row["found"] += 1
        row["approved"] += p.get("review_status") == "Approved"
        row["rejected"] += p.get("review_status") == "Rejected"
        row["valid_email"] += bool(p.get("email")) and p.get("email_status") == "Valid"
        row["has_phone"] += bool(p.get("phone"))
    for source, count in (duplicates_by_source or {}).items():
        row_for(source)["duplicates"] += int(count or 0)
    for source, units in units_by_source.items():
        row_for(source)["units"] = units
    return sorted((finish(r, min_sample) for r in rows.values()), key=lambda r: (-r["found"], r["source"]))


def units_by_source(
    ledger: Iterable[Mapping], job_campaign: Mapping[str, str], campaign_source: Mapping[str, str],
) -> dict[str, int]:
    """Sum ledger quantity per source through job -> campaign -> connector type. Rows that cannot be traced are skipped."""
    out: dict[str, int] = {}
    for row in ledger:
        campaign = job_campaign.get(row.get("reference_name") or "")
        source = campaign_source.get(campaign or "") if campaign else None
        qty = int(row.get("quantity") or 0)
        if source and qty > 0:
            out[source] = out.get(source, 0) + qty
    return out


def totals(rows: Iterable[Mapping]) -> dict:
    rows = list(rows)
    total = _blank("total")
    for row in rows:
        for f in COUNT_FIELDS:
            total[f] += row[f]
    known = [r["units"] for r in rows if r["units"] is not None]
    total["units"] = sum(known) if known else None
    return finish(total)


__all__ = ["MIN_SAMPLE", "UNKNOWN", "build_quality", "finish", "totals", "units_by_source", "verdict"]
