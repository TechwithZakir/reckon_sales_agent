"""Territory pickers for the Lead Finder: places (with Bangla names) and business categories.

Read-only reference data from ``discovery/gazetteer.py``. It holds no customer data, so it
needs a signed-in user but no Company.
"""

from __future__ import annotations

import frappe

from reckon_sales_agent.discovery import gazetteer


@frappe.whitelist()
def territory_catalog() -> dict:
    """Countries and their major cities, the Bangladesh divisions > districts > areas, and the categories."""
    return {
        "countries": gazetteer.country_presets(),
        "bangladesh": gazetteer.bangladesh_tree(),
        "categories": gazetteer.category_catalog(),
        "result_cap": gazetteer.PROVIDER_RESULT_CAP,
    }


@frappe.whitelist()
def split_place(location: str) -> list[str]:
    """The smaller areas inside a place (empty when it cannot be split), for the "split this area" button."""
    return gazetteer.sub_areas(location, 40)
