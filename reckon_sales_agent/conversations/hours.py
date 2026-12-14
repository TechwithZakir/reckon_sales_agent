"""Business hours: pure open/closed, minutes-between and add-minutes. Owner: CA1.

Written from our own design (5.5), no upstream code. A datetime without a time zone is read as UTC. A weekday may have
several intervals (a lunch break is two rows). A weekday with no row, a row marked closed, and a holiday are closed.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from reckon_sales_agent.conversations.types import HoursDay, HoursSpec

UTC = timezone.utc
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MAX_SCAN_DAYS = 400  # a schedule that is never open stops the loop here


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def zone_of(hours: HoursSpec) -> ZoneInfo | timezone:
    try:
        return ZoneInfo(hours.time_zone)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return UTC


def _intervals(hours: HoursSpec, day: date) -> list[tuple[int, int]]:
    if day.isoformat() in hours.holidays:
        return []
    out = []
    for entry in hours.days:
        if entry.weekday == day.weekday() and not entry.closed and 0 <= entry.open_minute < entry.close_minute <= 1440:
            out.append((entry.open_minute, entry.close_minute))
    return sorted(out)


def _local_point(hours: HoursSpec, day: date, minute: int) -> datetime:
    """The UTC instant of ``minute`` after local midnight on ``day`` (1440 is the next midnight)."""
    zone = zone_of(hours)
    base = datetime.combine(day, time(0, 0), tzinfo=zone)
    if minute >= 1440:
        base = datetime.combine(day + timedelta(days=1), time(0, 0), tzinfo=zone)
        minute -= 1440
    return (base + timedelta(minutes=minute)).astimezone(UTC)


def is_open(hours: HoursSpec, at: datetime) -> bool:
    local = _aware(at).astimezone(zone_of(hours))
    minute = local.hour * 60 + local.minute
    return any(start <= minute < end for start, end in _intervals(hours, local.date()))


def _open_spans(hours: HoursSpec, a: datetime, b: datetime):
    """Open spans (UTC start, end) that overlap [a, b], in time order."""
    a, b = _aware(a), _aware(b)
    zone = zone_of(hours)
    day = a.astimezone(zone).date() - timedelta(days=1)
    last = b.astimezone(zone).date() + timedelta(days=1)
    while day <= last:
        for start_minute, end_minute in _intervals(hours, day):
            start, end = _local_point(hours, day, start_minute), _local_point(hours, day, end_minute)
            if end > a and start < b:
                yield max(start, a), min(end, b)
        day += timedelta(days=1)


def minutes_between(hours: HoursSpec | None, a: datetime, b: datetime) -> int:
    """Whole minutes from ``a`` to ``b`` that fall inside business hours (every minute when ``hours`` is None)."""
    a, b = _aware(a), _aware(b)
    if b <= a:
        return 0
    if hours is None:
        return int((b - a).total_seconds() // 60)
    seconds = sum((end - start).total_seconds() for start, end in _open_spans(hours, a, b))
    return int(seconds // 60)


def add_minutes(hours: HoursSpec | None, start: datetime, minutes: int) -> datetime:
    """The moment ``minutes`` of business time after ``start`` (plain wall time when ``hours`` is None)."""
    start = _aware(start)
    if hours is None or minutes <= 0:
        return start + timedelta(minutes=max(minutes, 0))
    remaining = timedelta(minutes=minutes)
    zone = zone_of(hours)
    day = start.astimezone(zone).date() - timedelta(days=1)
    for _ in range(MAX_SCAN_DAYS):
        for start_minute, end_minute in _intervals(hours, day):
            span_start, span_end = _local_point(hours, day, start_minute), _local_point(hours, day, end_minute)
            if span_end <= start:
                continue
            span_start = max(span_start, start)
            length = span_end - span_start
            if length >= remaining:
                return span_start + remaining
            remaining -= length
        day += timedelta(days=1)
    return start + timedelta(days=MAX_SCAN_DAYS)  # never open: far in the future, not an error


def spec_from_rows(time_zone: str | None, days: list[dict], holidays: list[str] | None = None) -> HoursSpec:
    """Build a spec from Conv Business Hours rows ({weekday, open_time, close_time, closed})."""
    out = []
    for row in days or []:
        name = str(row.get("weekday") or "")
        if name not in WEEKDAYS:
            continue
        out.append(HoursDay(weekday=WEEKDAYS.index(name), open_minute=_minute(row.get("open_time")),
                            close_minute=_minute(row.get("close_time"), 1440), closed=bool(row.get("closed"))))
    return HoursSpec(time_zone=time_zone or "UTC", days=tuple(out), holidays=tuple(holidays or ()))


def _minute(value, default: int = 0) -> int:
    """Minutes after midnight from a Frappe Time (timedelta, time or 'HH:MM[:SS]')."""
    if value in (None, ""):
        return default
    if isinstance(value, timedelta):
        return int(value.total_seconds() // 60)
    if isinstance(value, time):
        return value.hour * 60 + value.minute
    parts = str(value).split(":")
    try:
        return int(parts[0]) * 60 + int(parts[1] if len(parts) > 1 else 0)
    except ValueError:
        return default


def load_spec(company: str, name: str | None) -> HoursSpec | None:
    """The Company's Conv Business Hours record as a spec (None when unset or not the Company's)."""
    if not name:
        return None
    import json

    import frappe

    row = frappe.db.get_value("Conv Business Hours", {"name": name, "company": company}, ["time_zone", "holidays_json"],
                              as_dict=True)
    if not row:
        return None
    days = frappe.get_all("Conv Hours Day", filters={"parent": name, "parenttype": "Conv Business Hours"},
                          fields=["weekday", "open_time", "close_time", "closed"], order_by="idx asc", limit=50)
    try:
        holidays = [str(d)[:10] for d in json.loads(row.holidays_json or "[]")]
    except (ValueError, TypeError):
        holidays = []
    return spec_from_rows(row.time_zone, [dict(d) for d in days], holidays)


# --------------------------------------------------------------------------- the Company's schedules (settings)


def list_hours(company: str) -> list[dict]:
    import frappe

    from reckon_sales_agent.conversations import service

    out = service.config_list(company, "Conv Business Hours", ["name", "title", "time_zone", "holidays_json"], order_by="title asc")
    for row in out:
        row["days"] = [dict(d, open_time=str(d.open_time or ""), close_time=str(d.close_time or "")) for d in frappe.get_all(
            "Conv Hours Day", filters={"parent": row["name"], "parenttype": "Conv Business Hours"},
            fields=["weekday", "open_time", "close_time", "closed"], order_by="idx asc")]
    return out


def save_hours(company: str, actor: str, data: dict, name: str | None = None) -> str:
    import json

    from reckon_sales_agent.contracts.errors import ValidationFailed
    from reckon_sales_agent.conversations import service

    title = " ".join(str(data.get("title") or "").split())
    zone = str(data.get("time_zone") or "")
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise ValidationFailed("Choose a time zone from the list, for example Asia/Dhaka.") from None
    if not title or len(title) > 60:
        raise ValidationFailed("Give the schedule a name (up to 60 characters).")
    days = []
    for row in (data.get("days") or [])[:30]:
        if row.get("weekday") not in WEEKDAYS:
            raise ValidationFailed("Choose a weekday from the list.")
        start, end = _minute(row.get("open_time")), _minute(row.get("close_time"), 1440)
        if not row.get("closed") and not 0 <= start < end <= 1440:
            raise ValidationFailed("The closing time must be after the opening time.")
        days.append({"weekday": row["weekday"], "open_time": row.get("open_time"), "close_time": row.get("close_time"),
                     "closed": 1 if row.get("closed") else 0})
    holidays = [str(h)[:10] for h in (data.get("holidays") or [])[:100]]
    for h in holidays:
        try:
            date.fromisoformat(h)
        except ValueError:
            raise ValidationFailed("Write holidays like 2026-12-25.") from None
    values = {"title": title, "time_zone": zone, "holidays_json": json.dumps(holidays)}
    service.authorize(company, actor, "manage_config")
    return service.config_save(company, actor, "Conv Business Hours", values, tuple(values), name, children={"days": days})


def delete_hours(company: str, actor: str, name: str) -> None:
    from reckon_sales_agent.conversations import service

    service.config_delete(company, actor, "Conv Business Hours", name)
