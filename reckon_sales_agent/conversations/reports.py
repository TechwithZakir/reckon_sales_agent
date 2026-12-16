"""Reports: Company-scoped aggregators and CSV rows with formula-injection escaping. Owner: CA1.

The aggregators are pure functions over rows already fetched with the Company, the person's visibility and the date
bounds applied. Our own definitions (design 12); upstream report code was not used. Ranges are at most 366 days; results
are cached for 5 minutes per person.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Literal

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations.types import UserCtx

MAX_RANGE = timedelta(days=366)
MAX_ROWS = 20000
CACHE_SECONDS = 300
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


# --------------------------------------------------------------------------- pure


def percentile(values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile (pct 0-100); None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, -(-int(pct * len(ordered)) // 100)) if pct > 0 else 1
    return round(ordered[min(rank, len(ordered)) - 1], 1)


def median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return round(ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2, 1)


def _minutes(a: datetime | None, b: datetime | None) -> float | None:
    return round((b - a).total_seconds() / 60, 1) if a and b and b >= a else None


def summarise(rows: list[dict]) -> dict:
    """Totals, response and resolution times, SLA hit rate for rows {created, first_reply_at, resolved_on, status, sla_state}."""
    first = [m for m in (_minutes(r.get("created"), r.get("first_reply_at")) for r in rows) if m is not None]
    solved = [m for m in (_minutes(r.get("created"), r.get("resolved_on")) for r in rows) if m is not None]
    by_status: dict[str, int] = {}
    for r in rows:
        by_status[r.get("status") or "Open"] = by_status.get(r.get("status") or "Open", 0) + 1
    judged = [r for r in rows if r.get("sla_state") in ("Ok", "At risk", "Breached")]
    met = sum(1 for r in judged if r["sla_state"] != "Breached")
    return {"total": len(rows), "by_status": by_status, "resolved": by_status.get("Resolved", 0),
            "first_response_minutes": {"median": median(first), "p90": percentile(first, 90), "count": len(first)},
            "resolution_minutes": {"median": median(solved), "p90": percentile(solved, 90), "count": len(solved)},
            "sla": {"judged": len(judged), "met": met, "hit_rate": round(met / len(judged) * 100, 1) if judged else None}}


def volume_by_day(rows: list[dict]) -> list[dict]:
    days: dict[str, int] = {}
    for r in rows:
        if r.get("created"):
            key = r["created"].date().isoformat()
            days[key] = days.get(key, 0) + 1
    return [{"day": d, "count": n} for d, n in sorted(days.items())]


def csat_summary(ratings: list[int]) -> dict:
    good = [r for r in ratings if 1 <= r <= 5]
    return {"count": len(good), "average": round(sum(good) / len(good), 2) if good else None,
            "distribution": {str(n): good.count(n) for n in range(1, 6)}}


def busiest_hours(rows: list[dict], to_local=None) -> list[dict]:
    """How many conversations started in each hour of the day (24 lines, 0-23), in the site's local time.
    ``to_local`` turns a stored time into local time; without it the time is used as it is."""
    counts = [0] * 24
    for r in rows:
        created = r.get("created")
        if not created:
            continue
        local = to_local(created) if to_local else created
        if local:
            counts[local.hour] += 1
    return [{"hour": h, "count": n} for h, n in enumerate(counts)]


def csat_trend(rated: list[tuple[datetime, int]], to_local=None) -> list[dict]:
    """Average customer rating per day from (when, rating 1-5) pairs; days without a rating are left out."""
    days: dict[str, list[int]] = {}
    for when, rating in rated:
        if not when or not 1 <= int(rating or 0) <= 5:
            continue
        local = to_local(when) if to_local else when
        if local:
            days.setdefault(local.date().isoformat(), []).append(int(rating))
    return [{"day": d, "average": round(sum(v) / len(v), 2), "count": len(v)} for d, v in sorted(days.items())]


def group_rows(rows: list[dict], dimension: str) -> list[dict]:
    """One line per agent, team, label, channel or inbox (a conversation with two labels counts under both)."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if dimension == "label":
            keys = [x.strip() for x in (r.get("labels_text") or "").split(",") if x.strip()] or ["(no label)"]
        else:
            keys = [r.get({"agent": "assigned_to", "team": "team", "channel": "channel", "inbox": "inbox"}[dimension])
                    or "(none)"]
        for key in keys:
            groups.setdefault(key, []).append(r)
    out = []
    for key, items in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        s = summarise(items)
        out.append({"key": key, "total": s["total"], "resolved": s["resolved"],
                    "median_first_response_minutes": s["first_response_minutes"]["median"],
                    "median_resolution_minutes": s["resolution_minutes"]["median"],
                    "sla_hit_rate": s["sla"]["hit_rate"]})
    return out


def csv_rows(rows: list[dict]) -> list[list[str]]:
    """Header plus rows as text. A text cell that starts with = + - @ (or a tab or return) gets a leading quote so a
    spreadsheet never runs it as a formula. Real numbers are kept as numbers."""
    if not rows:
        return []
    columns: list[str] = []
    for row in rows:
        columns += [c for c in row if c not in columns]

    def cell(value) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return "yes" if value else "no"
        if isinstance(value, (int, float)):
            return str(value)
        text = str(value).replace("\r\n", "\n")
        return "'" + text if text.startswith(_FORMULA) or text.lstrip().startswith(_FORMULA) else text

    return [[cell(c) for c in columns]] + [[cell(row.get(c)) for c in columns] for row in rows]


# --------------------------------------------------------------------------- Frappe side


def _bounds(start: datetime, end: datetime) -> tuple[datetime, datetime]:
    from reckon_sales_agent.conversations import service

    start, end = service.as_utc(start), service.as_utc(end)
    if end < start or end - start > MAX_RANGE:
        raise ValidationFailed("Choose a date range of up to one year.")
    return start, end


def fetch(company: str, ctx: UserCtx, start: datetime, end: datetime) -> list[dict]:
    """Conversations created in the range that ``ctx`` may see, as plain rows (no message text)."""
    import frappe

    from reckon_sales_agent.conversations import permissions, service

    if ctx.company != company:
        raise service.PermissionDenied(permissions.DENIED)
    permissions.assert_can(ctx, "view_reports")
    start, end = _bounds(start, end)
    inboxes = {r.name: r.channel_type for r in frappe.get_all("Conv Inbox", filters={"company": company},
                                                              fields=["name", "channel_type"], limit=500)}
    rows = []
    for group in permissions.groups_for(ctx):
        extra = [["creation", "between", [service.to_site(start), service.to_site(end)]]]
        if service._supports_soft_delete():
            extra.append(["deleted_on", "is", "not set"])
        for r in frappe.get_all("Sales Conversation", filters=group + extra, limit=MAX_ROWS,
                                fields=["name", "creation", "first_reply_at", "resolved_on", "status", "sla_state",
                                        "assigned_to", "team", "inbox", "labels_text"]):
            rows.append({"name": r.name, "created": service.as_utc(r.creation), "first_reply_at": service.as_utc(r.first_reply_at),
                         "resolved_on": service.as_utc(r.resolved_on), "status": r.status, "sla_state": r.sla_state,
                         "assigned_to": r.assigned_to, "team": r.team, "inbox": r.inbox,
                         "channel": inboxes.get(r.inbox), "labels_text": r.labels_text})
    return rows


def _cached(key: str, build):
    import frappe

    try:
        hit = frappe.cache.get_value(key)
        if hit:
            return json.loads(hit) if isinstance(hit, str) else hit
    except Exception:
        pass
    value = build()
    try:
        frappe.cache.set_value(key, json.dumps(value, default=str), expires_in_sec=CACHE_SECONDS)
    except Exception:
        pass
    return value


def overview(company: str, ctx: UserCtx, start: datetime, end: datetime) -> dict:
    import frappe

    from reckon_sales_agent.conversations import service

    def build():
        rows = fetch(company, ctx, start, end)
        names = [r["name"] for r in rows]
        rated = frappe.get_all(
            "Conv CSAT", filters={"company": company, "conversation": ["in", names or [""]], "rating": [">", 0]},
            fields=["rating", "creation"], limit=MAX_ROWS)
        ratings = [int(r.rating or 0) for r in rated]
        pairs = [(service.as_utc(r.creation), int(r.rating or 0)) for r in rated]
        return {**summarise(rows), "volume": volume_by_day(rows), "csat": csat_summary(ratings),
                "csat_trend": csat_trend(pairs, service.to_site), "busiest_hours": busiest_hours(rows, service.to_site)}

    key = f"rsa_conv_report:{company}:{ctx.user}:ov:{service.iso(start)}:{service.iso(end)}"
    return _cached(key, build)


def by_dimension(company: str, ctx: UserCtx, dimension: Literal['agent', 'team', 'label', 'channel', 'inbox'],
                 start: datetime, end: datetime) -> list[dict]:
    if dimension not in ("agent", "team", "label", "channel", "inbox"):
        raise ValidationFailed("Choose agent, team, label, channel or inbox.")
    from reckon_sales_agent.conversations import service

    key = f"rsa_conv_report:{company}:{ctx.user}:{dimension}:{service.iso(start)}:{service.iso(end)}"
    return _cached(key, lambda: group_rows(fetch(company, ctx, start, end), dimension))


def assistant_stats(company: str, ctx: UserCtx, start: datetime, end: datetime) -> dict:
    """Counts of the assistant's answers by decision (rows are written by the assistant sprint; zero until then)."""
    import frappe

    from reckon_sales_agent.conversations import permissions, service

    permissions.assert_can(ctx, "view_reports")
    start, end = _bounds(start, end)
    counts: dict[str, int] = {}
    cost = 0.0
    if frappe.db.exists("DocType", "Conv AI Answer"):
        for r in frappe.get_all("Conv AI Answer", filters={"company": company, "creation": ["between", [
                service.to_site(start), service.to_site(end)]]}, fields=["decision", "cost_estimate"], limit=MAX_ROWS):
            counts[r.decision or "Unknown"] = counts.get(r.decision or "Unknown", 0) + 1
            cost += float(r.cost_estimate or 0)
    return {"by_decision": counts, "total": sum(counts.values()), "cost_estimate": round(cost, 4)}
