"""Unique indexes recommended by CA4: one Help Article per (portal, locale, slug), one Help Category per (portal, slug), one
Help Portal per slug and per custom domain, one Conv Assistant Settings per Company.

Idempotent and never destructive: an index that already exists is left alone; where duplicates already exist the index is
**not** created, nothing is deleted, and the duplicates are written to the Error Log (title "Unique index skipped") so a person
can merge them; the next ``bench migrate`` tries again. An empty custom domain is stored as NULL first (a unique index would
treat two empty strings as a clash, and NULLs do not clash).
"""

from __future__ import annotations

INDEXES = [
    ("Help Article", ("portal", "locale", "slug"), "unique_help_article_portal_locale_slug"),
    ("Help Category", ("portal", "slug"), "unique_help_category_portal_slug"),
    ("Help Portal", ("slug",), "unique_help_portal_slug"),
    ("Help Portal", ("custom_domain",), "unique_help_portal_custom_domain"),
    ("Conv Assistant Settings", ("company",), "unique_conv_assistant_settings_company"),
]
MAX_REPORTED = 20


def find_duplicates(rows: list[dict], columns: tuple[str, ...]) -> list[tuple]:
    """Value tuples that appear more than once. Case-insensitive (the database compares text that way); a row with any empty
    column is ignored (NULL never clashes). Pure."""
    seen: dict[tuple, int] = {}
    for row in rows:
        values = tuple(row.get(c) for c in columns)
        if any(v in (None, "") for v in values):
            continue
        key = tuple(str(v).casefold() for v in values)
        seen[key] = seen.get(key, 0) + 1
    return [k for k, n in seen.items() if n > 1]


def execute() -> list[str]:
    """Create each missing unique index when the data allows it. Returns a line per index saying what happened."""
    import frappe

    report = []
    for doctype, columns, name in INDEXES:
        if not frappe.db.exists("DocType", doctype):
            report.append(f"{doctype}: not installed, skipped")
            continue
        table = f"tab{doctype}"
        if frappe.db.has_index(table, name):
            report.append(f"{doctype} {columns}: already there")
            continue
        if columns == ("custom_domain",):
            for row in frappe.get_all(doctype, filters={"custom_domain": ""}, pluck="name", limit_page_length=0):
                frappe.db.set_value(doctype, row, "custom_domain", None, update_modified=False)
        rows = frappe.get_all(doctype, fields=list(columns), limit_page_length=0)
        dupes = find_duplicates(rows, columns)
        if dupes:
            frappe.log_error(title="Unique index skipped",
                             message=f"{doctype} {', '.join(columns)}: merge these before the index can be created: "
                                     f"{dupes[:MAX_REPORTED]}")
            report.append(f"{doctype} {columns}: {len(dupes)} duplicate value(s), index not created")
            continue
        frappe.db.add_unique(doctype, list(columns), constraint_name=name)
        report.append(f"{doctype} {columns}: created")
    return report
