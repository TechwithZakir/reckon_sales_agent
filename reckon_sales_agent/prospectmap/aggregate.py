"""Pure aggregation for the coverage page: counts per city and business type, heat levels, coverage gaps, CSV."""

from __future__ import annotations

import csv
import io
import re

from reckon_sales_agent.prospectmap.places import coords_for

MAX_CITIES = 40
MAX_CATEGORIES = 15
OTHER = "Other"
STATUSES = ("Pending", "Approved", "Deferred", "Rejected")
BANDS = ("high", "medium", "low", "unscored")
GAP_BELOW = 5
_SPACE = re.compile(r"\s+")


def key_of(value) -> str:
    return _SPACE.sub(" ", str(value or "").strip()).casefold()


def label_of(value, empty: str) -> str:
    text = _SPACE.sub(" ", str(value or "").strip())
    return text[:60] if text else empty


def band_of(score) -> str:
    try:
        value = float(score)
    except (TypeError, ValueError):
        return "unscored"
    if value <= 0:
        return "unscored"
    return "high" if value >= 70 else "medium" if value >= 40 else "low"


def heat_level(count: int, maximum: int) -> int:
    """0 for none, 1 to 4 by share of the busiest cell."""
    if count <= 0 or maximum <= 0:
        return 0
    return min(4, 1 + int(3 * (count - 1) / max(1, maximum - 1))) if maximum > 1 else 4


def _top(counts: dict, limit: int) -> list[str]:
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1][1], kv[1][0].casefold()))
    return [k for k, _ in ranked[:limit]]


def build_coverage(rows: list[dict], places: list[str] | None = None, *, gap_below: int = GAP_BELOW) -> dict:
    """rows: {city, industry, review_status, fit_score}. places: the cities the Company's campaigns search."""
    city_counts: dict = {}
    cat_counts: dict = {}
    for r in rows:
        ck, gk = key_of(r.get("city")), key_of(r.get("industry"))
        cl, gl = label_of(r.get("city"), "No city"), label_of(r.get("industry"), "No type")
        city_counts[ck] = (cl, city_counts.get(ck, (cl, 0))[1] + 1)
        cat_counts[gk] = (gl, cat_counts.get(gk, (gl, 0))[1] + 1)
    keep_cities = _top(city_counts, MAX_CITIES)
    keep_cats = _top(cat_counts, MAX_CATEGORIES)
    cells: dict = {}
    other_cities = other_cats = 0
    for r in rows:
        ck, gk = key_of(r.get("city")), key_of(r.get("industry"))
        if ck not in keep_cities:
            other_cities += 1
            continue
        if gk not in keep_cats:
            gk, other_cats = "\0other", other_cats + 1
        cell = cells.setdefault((ck, gk), {"total": 0, "status": dict.fromkeys(STATUSES, 0), "band": dict.fromkeys(BANDS, 0)})
        cell["total"] += 1
        status = r.get("review_status")
        if status in cell["status"]:
            cell["status"][status] += 1
        cell["band"][band_of(r.get("fit_score"))] += 1
    categories = [cat_counts[k][0] for k in keep_cats] + ([OTHER] if other_cats else [])
    cat_keys = keep_cats + (["\0other"] if other_cats else [])
    maximum = max((c["total"] for c in cells.values()), default=0)
    grid = []
    for ck in keep_cities:
        line = {"city": city_counts[ck][0], "total": city_counts[ck][1], "cells": []}
        for gk in cat_keys:
            cell = cells.get((ck, gk))
            n = cell["total"] if cell else 0
            line["cells"].append({"category": categories[cat_keys.index(gk)], "total": n, "level": heat_level(n, maximum),
                                  "status": cell["status"] if cell else dict.fromkeys(STATUSES, 0),
                                  "band": cell["band"] if cell else dict.fromkeys(BANDS, 0)})
        position = coords_for(line["city"])
        line["position"] = list(position) if position else None
        grid.append(line)
    gaps = []
    seen = set()
    for place in places or []:
        k = key_of(place)
        if not k or k in seen:
            continue
        seen.add(k)
        n = city_counts.get(k, ("", 0))[1]
        if n < gap_below:
            gaps.append({"place": label_of(place, ""), "count": n})
    gaps.sort(key=lambda g: (g["count"], g["place"].casefold()))
    return {"total": len(rows), "categories": categories, "cities": grid, "gaps": gaps, "maximum": maximum,
            "hidden_cities": max(0, len(city_counts) - len(keep_cities)), "other_city_rows": other_cities}


def _safe(value) -> str:
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_csv(coverage: dict) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["City", "Business type", "Prospects", "Pending", "Approved", "Deferred", "Rejected", "High fit", "Medium fit",
                "Low fit", "Not scored"])
    for line in coverage["cities"]:
        for cell in line["cells"]:
            if cell["total"]:
                s, b = cell["status"], cell["band"]
                w.writerow([_safe(line["city"]), _safe(cell["category"]), cell["total"], s["Pending"], s["Approved"],
                            s["Deferred"], s["Rejected"], b["high"], b["medium"], b["low"], b["unscored"]])
    return out.getvalue()
