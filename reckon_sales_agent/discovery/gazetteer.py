"""Places and business categories for territory campaigns (pure: no Frappe imports).

* A gazetteer of Bangladesh (divisions, districts, busy city areas, all with Bangla
  names) and country presets with their major cities worldwide.
* A category list: English and Bangla keyword sets, plus Google place types.
* Sub-area splitting: ``expand_places`` swaps a broad place for its parts so a plan can
  ask for more results than one search returns (Places Text Search stops at 60).

Place labels follow the form the planner already uses: ``"Mirpur, Dhaka"`` for an area
and ``"Gazipur"`` for a district or city.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from reckon_sales_agent.discovery.data.bangladesh import AREAS, DIVISIONS
from reckon_sales_agent.discovery.data.categories import CATEGORIES
from reckon_sales_agent.discovery.data.world import COUNTRIES

PROVIDER_RESULT_CAP = 60  # Places Text Search returns at most 60 results per query
MAX_PLACES = 40  # a plan never cross-multiplies more places than this
DEFAULT_COUNTRY = "BD"

# Broad to narrow; only a broader place can be split into narrower ones.
KIND_RANK = {"country": 0, "division": 1, "district": 2, "city": 2, "area": 3}


@dataclass(frozen=True)
class Place:
    key: str
    name: str
    bn: str
    kind: str  # country | division | district | city | area
    country: str  # ISO code
    label: str  # what goes into a search: "Mirpur, Dhaka"
    parent: str = ""
    children: tuple[str, ...] = ()


def norm(text: str | None) -> str:
    """Case-folded, whitespace-collapsed form used for matching place names."""
    value = " ".join(str(text or "").replace("‌", "").split()).lower()
    return re.sub(r"\s*,\s*", ", ", value)


@lru_cache(maxsize=1)
def _build() -> tuple[dict[str, Place], dict[str, list[str]], dict[str, str]]:
    places: dict[str, Place] = {}
    index: dict[str, list[str]] = {}
    countries: dict[str, str] = {}

    def add(place: Place, *names: str) -> None:
        places[place.key] = place
        for name in {norm(n) for n in (place.label, *names) if n}:
            index.setdefault(name, []).append(place.key)

    for code, name, bn, aliases, cities in COUNTRIES:
        ckey = f"country:{code}"
        for alias in (code, name, bn, *aliases):
            countries[norm(alias)] = code
        kids: list[str] = []
        if code == "BD":
            for div, div_bn, districts in DIVISIONS:
                dkey = f"bd:division:{norm(div)}"
                dist_keys = []
                for district, district_bn in districts:
                    key = f"bd:district:{norm(district)}"
                    dist_keys.append(key)
                    area_keys = []
                    for area, area_bn in AREAS.get(district, ()):
                        akey = f"{key}:{norm(area)}"
                        area_keys.append(akey)
                        add(Place(akey, area, area_bn, "area", code, f"{area}, {district}", key),
                            f"{area_bn}, {district_bn}", f"{area}, {district_bn}", f"{area_bn} {district_bn}")
                    add(Place(key, district, district_bn, "district", code, district, dkey, tuple(area_keys)),
                        district_bn, f"{district} district", f"{district_bn} জেলা")
                add(Place(dkey, div, div_bn, "division", code, f"{div} Division", ckey, tuple(dist_keys)),
                    f"{div_bn} বিভাগ", f"{div} division")
                kids.append(dkey)
        else:
            for city in cities:
                key = f"{code.lower()}:city:{norm(city)}"
                add(Place(key, city, "", "city", code, city, ckey), f"{city}, {name}")
                kids.append(key)
        add(Place(ckey, name, bn, "country", code, name, "", tuple(kids)), bn, *aliases)
    return places, index, countries


def get_place(key: str) -> Place | None:
    return _build()[0].get(key)


def resolve_place(label: str | None) -> Place | None:
    """The gazetteer place a free-text label means, or None. Ambiguous names (two matches) resolve to None.

    A plain district name wins over a division of the same name, so ``Dhaka`` is the city and
    ``Dhaka Division`` the division. A trailing country (``Mirpur, Dhaka, Bangladesh``) is ignored.
    """
    places, index, _countries = _build()
    text = norm(label)
    if not text:
        return None
    candidates = [text]
    parts = [p.strip() for p in text.split(",")]
    if len(parts) > 1 and parts[-1] in _build()[2]:
        candidates.append(", ".join(parts[:-1]))
    for candidate in candidates:
        keys = list(dict.fromkeys(index.get(candidate, [])))
        if len(keys) > 1:  # prefer the narrowest-named match only when one is a district
            districts = [k for k in keys if places[k].kind in ("district", "city")]
            keys = districts if len(districts) == 1 else keys
        if len(keys) == 1:
            return places[keys[0]]
    return None


def children_of(place: Place) -> list[Place]:
    places = _build()[0]
    return [places[k] for k in place.children if k in places]


def expand_with_origin(labels: list[str], min_places: int, max_places: int = MAX_PLACES) -> list[tuple[str, str]]:
    """Like ``expand_places`` but each result carries the label it was split from (itself when not split)."""
    items = [(x, x) for x in dict.fromkeys(x for x in labels if x and x.strip())]
    while len(items) < min_places:
        best = None
        for i, (label, _origin) in enumerate(items):
            place = resolve_place(label)
            if place and place.children and (best is None or KIND_RANK[place.kind] < best[0]):
                best = (KIND_RANK[place.kind], i, place)
        if best is None:
            break
        _rank, i, place = best
        merged = items[:i] + [(c.label, items[i][1]) for c in children_of(place)] + items[i + 1:]
        seen: set[str] = set()
        items = []
        for label, origin in merged:
            if label.lower() not in seen:
                seen.add(label.lower())
                items.append((label, origin))
        items = items[:max_places]
    return items


def expand_places(labels: list[str], min_places: int, max_places: int = MAX_PLACES) -> list[str]:
    """Split broad places into smaller ones until there are at least ``min_places`` (or nothing splits).

    The broadest place that can be split goes first (a division into districts, a district into
    its areas, a country into its major cities). Unknown labels are kept as they are. Never
    returns more than ``max_places`` labels.
    """
    return [label for label, _origin in expand_with_origin(labels, min_places, max_places)]


def sub_areas(label: str | None, limit: int = 10) -> list[str]:
    """The smaller places inside ``label`` (empty when it cannot be split further)."""
    place = resolve_place(label)
    return [c.label for c in children_of(place)][:limit] if place else []


# Countries ------------------------------------------------------------------------------


def country_code(name: str | None) -> str:
    """ISO 3166 alpha-2 code for a country name in English or Bangla (or a code), else ''."""
    return _build()[2].get(norm(name), "")


def country_name(code: str | None) -> str:
    place = get_place(f"country:{str(code or '').upper()}")
    return place.name if place else ""


def country_of_label(label: str | None) -> str:
    place = resolve_place(label)
    return place.country if place else ""


def describe_place(label: str | None) -> dict:
    """What the planner knows about a search area, for plan previews: kind, Bangla name, whether it splits."""
    place = resolve_place(label)
    if not place:
        return {"kind": "", "bn": "", "can_split": False, "country": ""}
    return {"kind": place.kind, "bn": place.bn, "can_split": bool(place.children), "country": place.country}


def country_presets() -> list[dict]:
    """Countries for a picker: code, names and the major cities."""
    out = []
    for code, name, bn, _aliases, cities in COUNTRIES:
        out.append({"code": code, "name": name, "bn": bn, "cities": list(cities)})
    return out


def bangladesh_tree() -> list[dict]:
    """Divisions -> districts -> areas with Bangla names, for a location picker."""
    out = []
    for div, div_bn, districts in DIVISIONS:
        out.append({
            "name": div, "bn": div_bn, "label": f"{div} Division",
            "districts": [{"name": d, "bn": d_bn, "label": d,
                           "areas": [{"name": a, "bn": a_bn, "label": f"{a}, {d}"} for a, a_bn in AREAS.get(d, ())]}
                          for d, d_bn in districts],
        })
    return out


# Categories -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    label_bn: str
    keywords: tuple[str, ...]
    keywords_bn: tuple[str, ...]
    place_types: tuple[str, ...]


@lru_cache(maxsize=1)
def _categories() -> dict[str, Category]:
    return {row[0]: Category(*row) for row in CATEGORIES}


def categories() -> list[Category]:
    return list(_categories().values())


def get_category(category_id: str | None) -> Category | None:
    return _categories().get(str(category_id or "").strip().lower())


def category_terms(category_ids: list[str], *, english: int = 3, bangla: int = 2) -> list[str]:
    """Search keywords for the chosen categories: English first, then Bangla, de-duplicated."""
    terms: list[str] = []
    for cid in category_ids or []:
        cat = get_category(cid)
        if cat:
            terms.extend(cat.keywords[:english])
            terms.extend(cat.keywords_bn[:bangla])
    return list(dict.fromkeys(terms))


def place_types_for(category_ids: list[str]) -> list[str]:
    types: list[str] = []
    for cid in category_ids or []:
        cat = get_category(cid)
        if cat:
            types.extend(cat.place_types)
    return list(dict.fromkeys(types))


def find_category(term: str | None) -> Category | None:
    """The category a free-text keyword belongs to (its id, label or any keyword), else None."""
    needle = norm(term)
    if not needle:
        return None
    for cat in categories():
        names = {norm(cat.id), norm(cat.label), norm(cat.label_bn), *map(norm, cat.keywords),
                 *map(norm, cat.keywords_bn)}
        if needle in names:
            return cat
    return None


def category_catalog() -> list[dict]:
    return [{"id": c.id, "label": c.label, "label_bn": c.label_bn, "keywords": list(c.keywords),
             "keywords_bn": list(c.keywords_bn), "place_types": list(c.place_types)} for c in categories()]
