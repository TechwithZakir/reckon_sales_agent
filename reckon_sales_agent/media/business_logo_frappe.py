"""Read the logo set on the Company record (ERPNext ``Company.company_logo``). Imports Frappe.

Read only, and only the stored record that is attached to this very Company: a web address, a path outside the site's
files or another record's attachment is never opened. Nothing is created on this server.
"""

from __future__ import annotations

import frappe

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.media.brand_logo import MAX_LOGO_BYTES

NONE_SET = "No logo is set on your business record. Upload one here instead."


def record(company: str) -> str | None:
    if not frappe.get_meta("Company").has_field("company_logo"):
        return None
    url = str(frappe.db.get_value("Company", company, "company_logo") or "")
    if not url.startswith(("/files/", "/private/files/")) or ".." in url:
        return None
    return frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": "Company", "attached_to_name": company,
                                        "is_folder": 0}, "name")


def read(company: str) -> bytes:
    name = record(company)
    if not name:
        raise ValidationFailed(NONE_SET, "no usable company logo")
    doc = frappe.get_doc("File", name)
    if int(doc.file_size or 0) > MAX_LOGO_BYTES:
        raise ValidationFailed("The logo file is empty or larger than 5 MB.", "company logo too large")
    data = doc.get_content()
    return data.encode() if isinstance(data, str) else data
