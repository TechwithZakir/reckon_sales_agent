"""Was this helpful: one answer per article per visitor per day. Owner: CA4.

A visitor is an IP hash (an HMAC with a daily salt), never the address itself. The Company comes from the article, read on
the server. The comment is plain text (control characters removed) and is always escaped when shown.
"""

from __future__ import annotations

import hashlib
import hmac
import re

MAX_COMMENT = 500
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def hash_ip(ip: str, day: str, secret: str) -> str:
    """HMAC-SHA256 of the address with a per-day salt, shortened. The address is not recoverable and a hash from one day
    does not match the next day."""
    key = hashlib.sha256(f"{secret}:{day}".encode()).digest()
    return hmac.new(key, str(ip or "").encode(), hashlib.sha256).hexdigest()[:32]


def clean_comment(comment: str | None) -> str:
    text = _CONTROL.sub("", str(comment or "")).strip()
    return " ".join(text.split())[:MAX_COMMENT]


def record_feedback(portal: str, article: str, helpful: bool, comment: str | None, ip_hash: str) -> bool:
    """Store one answer. False when the article is not a published article of this portal, or this visitor already
    answered today. Never raises for a normal duplicate."""
    import frappe
    from frappe.utils import get_datetime, now_datetime, today

    if not re.fullmatch(r"[0-9a-f]{16,64}", str(ip_hash or "")):
        return False
    row = frappe.db.get_value("Help Article", article, ["name", "company", "portal", "status"], as_dict=True)
    if not row or row["portal"] != portal or row["status"] != "Published":
        return False
    start = get_datetime(today())
    if frappe.db.exists("Help Article Feedback", {"article": article, "ip_hash": ip_hash, "created_at": [">=", start]}):
        return False
    doc = frappe.get_doc({"doctype": "Help Article Feedback", "company": row["company"], "article": article,
                          "helpful": 1 if helpful else 0, "comment": clean_comment(comment), "ip_hash": ip_hash,
                          "created_at": now_datetime()})
    doc.flags.ignore_permissions = True
    doc.insert()
    table = frappe.qb.DocType("Help Article")
    column = table.helpful_yes if helpful else table.helpful_no
    frappe.qb.update(table).set(column, column + 1).where(table.name == article).run()
    return True
