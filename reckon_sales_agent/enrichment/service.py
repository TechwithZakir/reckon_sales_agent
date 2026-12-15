"""Apply a merge result to a Sales Prospect through Frappe (the only module here that imports frappe).

Rules: the Company comes from the caller's server-side context and must own the prospect; nothing is fetched here;
a field a person already set is only replaced by a clearly better value; provenance is recorded per field.
"""

from __future__ import annotations

import json
from datetime import datetime

from reckon_sales_agent.enrichment.contract import FieldValue
from reckon_sales_agent.enrichment.merge import MergeResult

# Fields stored on the prospect itself; the rest live in provenance only.
PROSPECT_COLUMNS = {"website": "website", "phone": "phone", "email": "email", "address": "address",
                    "decision_maker_name": "contact_name"}
MIN_CONFIDENCE_TO_WRITE = 0.5
UNKNOWN_ORIGIN_CONFIDENCE = 0.6
OVERWRITE_MARGIN = 0.2  # an existing value is replaced only if the new confidence beats the old by this much


class TenantMismatch(PermissionError):
    pass


def plan_updates(current: dict, provenance: dict, results: dict[str, MergeResult],
                 min_confidence: float = MIN_CONFIDENCE_TO_WRITE) -> tuple[dict, dict]:
    """Pure: (column updates, new provenance). ``current`` holds the prospect's column values."""
    updates: dict = {}
    prov = {k: v for k, v in provenance.items()}
    for name, result in results.items():
        best = result.final_value()
        if best is None:
            continue
        entry = {"value": best.value, "source": best.source_type, "source_url": best.source_url,
                 "observed_at": best.observed_at.isoformat() if best.observed_at else "", "method": best.method,
                 "confidence": best.confidence, "verified": best.verified,
                 "conflict": result.conflict,
                 "runner_up": result.runner_up.value if result.runner_up else ""}
        old_entry = prov.get(name) if isinstance(prov.get(name), dict) else {}
        if not best.source_type.startswith("onsite_"):
            # data kept under a source licence (retention limit, attribution) stays restricted unless the business
            # confirmed it on its own site
            entry.update({k: old_entry[k] for k in ("retention_days", "attribution") if old_entry.get(k)})
        column = PROSPECT_COLUMNS.get(name)
        old = prov.get(name) if isinstance(prov.get(name), dict) else {}
        if best.confidence < min_confidence:
            continue
        if column:
            existing = (current.get(column) or "").strip()
            if existing and existing != best.value:
                # a value with no recorded confidence was typed or imported: treat it as fairly trusted
                old_conf = float(old.get("confidence") or UNKNOWN_ORIGIN_CONFIDENCE) if old.get("value") == existing \
                    else UNKNOWN_ORIGIN_CONFIDENCE
                if best.confidence < old_conf + OVERWRITE_MARGIN:
                    # keep the existing value, remember the rival so a reviewer can see it
                    prov[name] = {**old, "rival": entry}
                    continue
            if best.value != existing:
                updates[column] = best.value
        prov[name] = entry
    return updates, prov


def apply_merge(company: str, prospect_name: str, results: dict[str, MergeResult], *, actor: str = "Research",
                now: datetime | None = None) -> dict:
    """Write the merged values. Returns the column updates that were applied."""
    import frappe

    from reckon_sales_agent.usage import log_activity

    prospect = frappe.get_doc("Sales Prospect", prospect_name)
    if not company or prospect.company != company:
        raise TenantMismatch("Prospect does not belong to this company.")
    current = {c: prospect.get(c) for c in PROSPECT_COLUMNS.values()}
    provenance = json.loads(prospect.provenance_json or "{}")
    updates, new_prov = plan_updates(current, provenance, results)
    new_prov_json = json.dumps(new_prov, sort_keys=True, default=str)
    if updates or new_prov_json != (prospect.provenance_json or ""):
        prospect.db_set({**updates, "provenance_json": new_prov_json})
        log_activity(company, "enrichment_applied", prospect,
                     f"Enrichment updated: {', '.join(sorted(updates)) or 'provenance only'}",
                     actor_type="agent", agent=actor, policy_outcome="automatic (enrichment)")
    return updates


def observations_from_provenance(provenance: dict) -> list[FieldValue]:
    """Re-read stored per-field entries as observations so a later merge can compare against them."""
    out = []
    for name, entry in provenance.items():
        if not isinstance(entry, dict) or "source" not in entry or "value" not in entry:
            continue
        try:
            when = datetime.fromisoformat(entry["observed_at"]) if entry.get("observed_at") else None
            out.append(FieldValue(name, str(entry["value"]), entry["source"], entry.get("source_url", ""), when,
                                  entry.get("method", ""), float(entry.get("confidence") or 0),
                                  entry.get("verified", "unverified")))
        except (ValueError, TypeError):
            continue
    return out
