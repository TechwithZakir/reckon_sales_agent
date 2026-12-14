"""Dates worth a post, for the idea generator and the weekly plan (pure).

Fixed-date days are exact. Eid, Ramadan and Durga Puja follow the moon or a lunar calendar, so the table below is
APPROXIMATE (it can be a day out) and is shown to the owner as "check the date". Dates after 2027 are not listed:
the AI is then told only about the fixed days and the shopping seasons.
"""

from __future__ import annotations

from datetime import date, timedelta

FIXED = (  # (month, day, name, kind)
    (2, 13, "Pohela Falgun", "fixed"), (2, 21, "Language Martyrs' Day (Shaheed Dibash)", "fixed"),
    (3, 26, "Independence Day", "fixed"), (4, 14, "Pohela Boishakh (Bengali New Year)", "fixed"),
    (11, 11, "11.11 sales day", "fixed"), (12, 16, "Victory Day", "fixed"),
)
APPROXIMATE = {  # lunar dates: approximate, confirm before use
    2026: ((2, 18, "Ramadan begins"), (3, 20, "Eid ul-Fitr"), (5, 27, "Eid ul-Adha"), (10, 20, "Durga Puja (Bijoya Dashami)")),
    2027: ((2, 8, "Ramadan begins"), (3, 9, "Eid ul-Fitr"), (5, 16, "Eid ul-Adha"), (10, 9, "Durga Puja (Bijoya Dashami)")),
}
SEASONS = (  # (first month, last month, name)
    (6, 9, "Monsoon"), (12, 2, "Winter"),
)


def black_friday(year: int) -> date:
    nov1 = date(year, 11, 1)
    thursdays = [nov1 + timedelta(days=i) for i in range(30) if (nov1 + timedelta(days=i)).weekday() == 3
                 and (nov1 + timedelta(days=i)).month == 11]
    return thursdays[3] + timedelta(days=1)


def upcoming(today: date, days: int = 21) -> list[dict]:
    """Dates from ``today`` to ``today + days``: {date, name, approximate}. Sorted by date."""
    end = today + timedelta(days=days)
    found: list[dict] = []
    for year in {today.year, end.year}:
        for month, day, name, _kind in FIXED:
            found.append({"date": date(year, month, day), "name": name, "approximate": False})
        found.append({"date": black_friday(year), "name": "Black Friday", "approximate": False})
        for month, day, name in APPROXIMATE.get(year, ()):
            found.append({"date": date(year, month, day), "name": name, "approximate": True})
    rows = sorted((r for r in found if today <= r["date"] <= end), key=lambda r: r["date"])
    for first, last, name in SEASONS:
        in_season = (first <= today.month <= last) if first <= last else (today.month >= first or today.month <= last)
        if in_season:
            rows.append({"date": today, "name": f"{name} season", "approximate": False})
    return rows


def describe(rows: list[dict]) -> str:
    if not rows:
        return "Nothing special in this period."
    return "; ".join(f"{r['date'].isoformat()} {r['name']}" + (" (approximate, check the date)" if r["approximate"] else "")
                     for r in rows)
