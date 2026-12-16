"""The Company's approved WhatsApp templates (typed adapter over the frappe_whatsapp "WhatsApp Templates" record).

Business code asks a ``TemplateSource`` and gets ``WhatsAppTemplate`` values; only this file knows the frappe_whatsapp
field names. Tests pass a fake source. Nothing here sends anything, and no token is read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

PARAM = re.compile(r"\{\{\s*(\d{1,2})\s*\}\}")
APPROVED = "approved"
MAX_PARAM = 200


@dataclass(frozen=True)
class WhatsAppTemplate:
    name: str            # what the provider needs to send it
    language: str        # for example "en" or "bn"
    category: str        # Utility, Marketing, Authentication
    body: str            # the text with {{1}} style holes
    params: int          # how many holes the body has

    def preview(self, values: tuple[str, ...] = ()) -> str:
        """The body with the holes filled (a missing value stays as the hole)."""
        return PARAM.sub(lambda m: values[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(values) else m.group(0),
                         self.body)


class TemplateSource(Protocol):
    def approved(self, whatsapp_account: str) -> list[WhatsAppTemplate]: ...


def count_params(body: str) -> int:
    numbers = {int(n) for n in PARAM.findall(body or "")}
    return max(numbers) if numbers else 0


def clean_param(value: object) -> str:
    """One filled hole: plain one-line text. A comma would split it in the provider's comma-separated list."""
    return " ".join(str(value or "").replace(",", " ").split())[:MAX_PARAM]


class FrappeWhatsAppTemplates:
    """Reads ``WhatsApp Templates`` of the given WhatsApp account. Only APPROVED ones are returned."""

    def approved(self, whatsapp_account: str) -> list[WhatsAppTemplate]:
        import frappe

        if not whatsapp_account or "frappe_whatsapp" not in frappe.get_installed_apps() \
                or not frappe.db.table_exists("WhatsApp Templates"):
            return []
        meta = frappe.get_meta("WhatsApp Templates")
        wanted = [f for f in ("template_name", "actual_name", "language", "language_code", "category", "template",
                              "status", "whatsapp_account") if meta.has_field(f) or f == "name"]
        filters = {"whatsapp_account": whatsapp_account} if meta.has_field("whatsapp_account") else {}
        out = []
        for row in frappe.get_all("WhatsApp Templates", filters=filters, fields=["name", *wanted], limit=500):
            if str(row.get("status") or "").lower() != APPROVED:
                continue
            name = row.get("actual_name") or row.get("template_name") or row.get("name")
            body = row.get("template") or ""
            if name:
                out.append(WhatsAppTemplate(str(name), str(row.get("language_code") or row.get("language") or "en"),
                                            str(row.get("category") or ""), str(body), count_params(body)))
        return sorted(out, key=lambda t: t.name)
