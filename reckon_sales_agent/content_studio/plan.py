"""Ideas, the weekly plan and the Content Hub summary. Pure: ports only.

SC3 (AI) produces typed ``Idea`` and ``PlannedItem`` objects; this module stores them. Everything saved here is a
**Draft**: nothing is scheduled or sent, and AI drafts carry ``ai_generated`` until a person edits or confirms them.
"""

from __future__ import annotations

from collections.abc import Sequence

from reckon_sales_agent.content_studio import calendar as cal
from reckon_sales_agent.content_studio import channel_rules as cr
from reckon_sales_agent.content_studio import workflow as wf
from reckon_sales_agent.content_studio.items import (
    ContentService,
    _clip,
    drafts_to_inputs,
    parse_json,
)
from reckon_sales_agent.content_studio.ports import Deps, Idea, PlannedItem
from reckon_sales_agent.content_studio.workflow import ContentError, not_found
from reckon_sales_agent.contracts.errors import ValidationFailed

MAX_PLAN_ITEMS = 30
MAX_IDEAS = 50
WEEK = 7 * 86400


def idea_view(row: dict) -> dict:
    return {"name": row["name"], "title": row["title"], "angle": row.get("angle") or "", "why_now": row.get("why_now") or "",
            "theme": row.get("theme") or "", "suggested_channels": list(row.get("suggested_channels") or []),
            "suggested_format": row.get("suggested_format") or "", "effort": row.get("effort") or "",
            "source": row.get("source") or "manual", "status": row.get("status") or "New", "campaign": row.get("campaign") or "",
            "planned_date": row.get("planned_date") or "", "item": row.get("item") or "",
            "created": cal.iso(row.get("creation"))}


def _idea_fields(idea: Idea, source: str) -> dict:
    channels = [c for c in dict.fromkeys(idea.suggested_channels) if c in cr.RULES]
    return {"title": _clip(idea.title, 140), "angle": _clip(idea.angle, 500), "why_now": _clip(idea.why_now, 500),
            "theme": _clip(idea.theme, 100), "suggested_channels": channels,
            "suggested_format": _clip(idea.suggested_format, 100), "effort": _clip(idea.effort, 40),
            "source": source if source in wf.IDEA_SOURCES else "manual", "planned_date": _clip(idea.planned_date, 10)}


def save_ideas(deps: Deps, company: str, user: str, ideas: Sequence[Idea], source: str = "ai") -> list[str]:
    """Store ideas as ``New``. An idea with the same title as one already on the board is skipped."""
    wf.guard(deps.checks, company, user, "create")
    existing, _ = deps.repo.find("idea", company, {}, "", 0, 500, "modified desc")
    seen = {r["title"].strip().casefold() for r in existing}
    names: list[str] = []
    for idea in list(ideas)[:MAX_IDEAS]:
        fields = _idea_fields(idea, source)
        if not fields["title"] or fields["title"].casefold() in seen:
            continue
        seen.add(fields["title"].casefold())
        names.append(deps.repo.create("idea", {"company": company, "status": "New", "campaign": "", "item": "", **fields}))
    if names:
        deps.audit.record(company, user, "ideas_saved", names[0], f"{len(names)} ideas")
        deps.repo.commit()
    return names


def create_idea(deps: Deps, company: str, user: str, title: str, angle: str = "", why_now: str = "", theme: str = "",
                suggested_channels=None, suggested_format: str = "", campaign: str = "", planned_date: str = "") -> dict:
    wf.guard(deps.checks, company, user, "create")
    channels = parse_json(suggested_channels, [])
    if not isinstance(channels, list):
        raise ContentError("Choose channels from the list.", "content_invalid_channel")
    for c in channels:
        cr.rule(str(c))
    idea = Idea(title=title, angle=angle, why_now=why_now, theme=theme, suggested_channels=tuple(map(str, channels)),
                suggested_format=suggested_format, source="manual", planned_date=planned_date)
    fields = _idea_fields(idea, "manual")
    if not fields["title"]:
        raise ContentError("Give the idea a short title.", "content_template_invalid", "title empty")
    name = deps.repo.create("idea", {"company": company, "status": "Saved", "campaign": _clip(campaign, 140), "item": "",
                                     **fields})
    deps.repo.commit()
    return idea_view(deps.repo.get("idea", name))


def list_ideas(deps: Deps, company: str, user: str, status: str = "", page: int = 1, page_size: int = 25) -> dict:
    wf.guard(deps.checks, company, user, "view")
    if status and status not in wf.IDEA_STATUSES:
        raise ContentError("Choose a status from the list.", "content_template_invalid", "status")
    page, size = max(1, int(page or 1)), max(1, min(int(page_size or 25), 100))
    rows, total = deps.repo.find("idea", company, {"status": status} if status else {}, "", (page - 1) * size, size,
                                 "creation desc")
    return {"items": [idea_view(r) for r in rows if r["company"] == company], "page": page, "page_size": size,
            "total": total, "has_more": page * size < total}


def set_idea_status(deps: Deps, company: str, user: str, idea: str, status: str) -> dict:
    wf.guard(deps.checks, company, user, "create")
    if status not in ("New", "Saved", "Dismissed"):
        raise ContentError("Choose Save or Dismiss.", "content_template_invalid", "status")
    row = deps.repo.get("idea", idea)
    if not row or row["company"] != company:
        raise not_found("That idea cannot be found.", f"idea {idea} not in {company}")
    if row.get("status") == "Used":
        raise ContentError("This idea is already used in a post.", "content_not_editable")
    deps.repo.update("idea", idea, status=status)
    deps.repo.commit()
    return idea_view(deps.repo.get("idea", idea))


def save_weekly_plan(service: ContentService, company: str, user: str, start: str, items: Sequence[PlannedItem]) -> list[str]:
    """Create one **Draft** Content Item per planned post. Returns the item names. A post that cannot be saved (for
    example an unknown channel) is skipped; if none can be saved the first problem is raised."""
    wf.guard(service.d.checks, company, user, "create")
    cal.parse_time(start, service.tz(company))
    names: list[str] = []
    first_error: ValidationFailed | None = None
    for planned in list(items)[:MAX_PLAN_ITEMS]:
        try:
            view = service.create_item(company, user, planned.title or "Post", planned.language or "English",
                                       campaign=planned.campaign, idea=planned.idea, planned_at=planned.planned_at,
                                       variants=drafts_to_inputs(planned.variants), ai_generated=planned.ai_generated)
            names.append(view["name"])
        except ValidationFailed as exc:
            first_error = first_error or exc
    if not names and first_error:
        raise first_error
    return names


def hub_summary(service: ContentService, company: str, user: str) -> dict:
    wf.guard(service.d.checks, company, user, "view")
    repo, now = service.repo, service.clock()
    week = now + WEEK

    def count(**filters):
        return repo.find("item", company, filters, "", 0, 1, "modified desc")[1]

    def top(status: str, n: int = 5) -> list[dict]:
        rows, _ = repo.find("item", company, {"status": status}, "", 0, n, "modified desc")
        return [service.summary(r, service._variants(company, r)) for r in rows]

    upcoming = [e for e in service.calendar(company, user, cal.iso(now), cal.iso(now + 14 * 86400))["entries"]
                if not e["legacy"] and e["when_kind"] == "scheduled"][:10]
    scheduled_week = len([e for e in upcoming if e["when"] and e["when"] <= cal.iso(week)])
    accounts = service.d.accounts.accounts(company)
    channels = []
    for ch in cr.CHANNELS:
        r = cr.RULES[ch]
        mine = [{"account": a["account"], "label": a["label"]} for a in accounts if r.account_platform and a["platform"] == r.account_platform]
        if r.publish_mode == "manual":
            state = "by_hand"
        elif not mine:
            state = "not_connected"
        elif all(a.get("needs_reconnect") for a in accounts if r.account_platform and a["platform"] == r.account_platform):
            state = "needs_reconnect"  # every account for this channel has a dead token: do not show "Connected"
        else:
            state = "connected"
        channels.append({"channel": ch, "label": r.label, "publish_mode": r.publish_mode, "state": state, "accounts": mine})
    published = repo.find("item", company, {"status": "Published", "modified": (">=", now - WEEK)}, "", 0, 1, "modified desc")[1]
    best = None
    try:
        from reckon_sales_agent.content_studio.ports import get_port

        best = _best_last_week(service, company, get_port("metrics_reader"), now)
    except Exception:  # noqa: BLE001 - no metrics yet is a normal state
        best = None
    return {"timezone": service.tz(company), "can_write": True, "can_approve": service._is_manager(company, user),
            "counts": {"drafts": count(status="Draft"), "pending_approval": count(status="Pending Approval"),
                       "scheduled_next_7_days": scheduled_week, "failed": count(status="Failed"),
                       "published_last_7_days": published,
                       "ideas_new": repo.find("idea", company, {"status": "New"}, "", 0, 1, "modified desc")[1]},
            "pending": top("Pending Approval"), "upcoming": upcoming, "failed": top("Failed"), "best_last_week": best,
            "channels": channels}


def _best_last_week(service: ContentService, company: str, reader, now: float) -> dict | None:
    rows = reader.read(company, now - 7 * 86400, now)
    if not rows:
        return None
    score: dict[str, int] = {}
    for m in rows:
        score[m.variant] = score.get(m.variant, 0) + m.likes + m.comments * 2 + m.shares * 3 + m.clicks + m.saves
    variant_name = max(score, key=lambda k: score[k])
    variant = service.repo.get("variant", variant_name)
    if not variant or variant["company"] != company:
        return None
    item = service.repo.get("item", variant["item"])
    return service.summary(item, service._variants(company, item)) if item and item["company"] == company else None
