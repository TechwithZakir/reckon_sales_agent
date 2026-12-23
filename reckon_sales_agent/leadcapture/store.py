"""Database access for tokens and receipts. Every query names the Company; nothing here trusts the request."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import frappe

from . import idempotency, tokens
from . import scopes as scope_rules
from .errors import CaptureError

TOKEN = "Sales Extension Token"
RECEIPT = "Sales Capture Receipt"
LIST_FIELDS = ["name", "token_id", "label", "user", "status", "scopes", "expires_on", "last_used_on", "last_used_ip",
               "use_count", "revoked_on", "revoked_by", "revoke_reason", "creation", "company"]


def pepper() -> bytes:
    """Site-config pepper, else one derived from the site's encryption key (Frappe creates that key on first use)."""
    conf = dict(frappe.conf or {})
    if not conf.get("leadcapture_token_pepper") and not conf.get("encryption_key"):
        from frappe.utils.password import get_encryption_key

        conf["encryption_key"] = get_encryption_key()
    return tokens.pepper_from_conf(conf)


# --------------------------------------------------------------------------- tokens


def issue(company: str, user: str, label: str, now: datetime) -> dict:
    token_id, secret, full = tokens.new_token()
    expires = tokens.expiry(now)
    frappe.get_doc({
        "doctype": TOKEN, "company": company, "token_id": token_id, "label": label, "user": user, "status": "Active",
        "scopes": scope_rules.join_scopes(scope_rules.DEFAULT_SCOPES), "expires_on": expires, "use_count": 0,
        "secret_hash": tokens.hash_secret(pepper(), secret),
    }).insert(ignore_permissions=True)
    return {"token": full, "token_id": token_id, "label": label, "expires_on": str(expires),
            "scopes": list(scope_rules.DEFAULT_SCOPES), "shown_once": True}


def active_count(company: str, user: str, now: datetime) -> int:
    return len(frappe.get_all(TOKEN, filters={"company": company, "user": user, "status": "Active",
                                              "expires_on": [">", now]}, pluck="name"))


def find(token_id: str) -> dict | None:
    row = frappe.db.get_value(TOKEN, token_id, ["name", "token_id", "company", "user", "status", "scopes", "expires_on",
                                                 "secret_hash", "label", "use_count"], as_dict=True)
    return dict(row) if row else None


def touch(token_id: str, ip: str, now: datetime, count: int) -> None:
    frappe.db.set_value(TOKEN, token_id, {"last_used_on": now, "last_used_ip": (ip or "")[:64], "use_count": int(count or 0) + 1},
                        update_modified=False)


def mark_expired(token_id: str) -> None:
    frappe.db.set_value(TOKEN, token_id, "status", "Expired", update_modified=False)


def revoke(token_id: str, by: str, reason: str, now: datetime) -> bool:
    row = frappe.db.get_value(TOKEN, token_id, ["status"], as_dict=True)
    if not row or row.get("status") == "Revoked":
        return False
    frappe.db.set_value(TOKEN, token_id, {"status": "Revoked", "revoked_on": now, "revoked_by": (by or "")[:140],
                                          "revoke_reason": (reason or "")[:200]}, update_modified=False)
    return True


def listing(company: str, user: str | None = None) -> list[dict]:
    filters = {"company": company}
    if user:
        filters["user"] = user
    rows = frappe.get_all(TOKEN, filters=filters, fields=LIST_FIELDS, order_by="creation desc", limit=200)
    return [dict(r) for r in rows]


def revokable(company: str, user: str | None = None) -> list[str]:
    filters = {"company": company, "status": "Active"}
    if user:
        filters["user"] = user
    return list(frappe.get_all(TOKEN, filters=filters, pluck="name"))


# --------------------------------------------------------------------------- receipts


def claim_receipt(company: str, user: str, token_id: str, key: str, body_hash: str, now: datetime) -> dict | None:
    """Reserve this key. None: the key is ours, go ahead. Otherwise the existing receipt (a replay, a conflict or a rival).

    The name is a unique hash, so two requests with one key cannot both claim it.
    """
    name = idempotency.receipt_name(company, user, key)
    existing = frappe.db.get_value(RECEIPT, name, ["name", "request_hash", "response", "expires_on", "company"], as_dict=True)
    if existing and existing.get("company") == company:
        if existing.get("expires_on") and existing["expires_on"] > now:
            return dict(existing)
        frappe.db.delete(RECEIPT, {"name": name})  # older than 7 days: the key may be used again
    try:
        frappe.get_doc({"doctype": RECEIPT, "company": company, "receipt_key": name, "user": user, "token_id": token_id,
                        "request_hash": body_hash, "expires_on": now + timedelta(days=idempotency.KEEP_DAYS),
                        "response": ""}).insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        rival = frappe.db.get_value(RECEIPT, name, ["name", "request_hash", "response", "expires_on", "company"], as_dict=True)
        if rival and rival.get("company") == company:
            return dict(rival)
        raise CaptureError(500, "server_error", "Something went wrong. Please try again.") from None
    return None


def finish_receipt(company: str, user: str, key: str, response: dict, prospect: str | None) -> None:
    frappe.db.set_value(RECEIPT, idempotency.receipt_name(company, user, key),
                        {"response": json.dumps(response, ensure_ascii=False, default=str), "prospect": prospect or "",
                         "result": response.get("result", "")}, update_modified=False)


def drop_receipt(company: str, user: str, key: str) -> None:
    frappe.db.delete(RECEIPT, {"name": idempotency.receipt_name(company, user, key)})


def purge(now: datetime) -> dict:
    """Daily housekeeping, for every Company: forget receipts past their 7 days; mark tokens past their end date as Expired."""
    receipts = frappe.get_all(RECEIPT, filters=[["expires_on", "is", "set"], ["expires_on", "<", now]], pluck="name", limit=5000)
    for name in receipts:
        frappe.db.delete(RECEIPT, {"name": name})
    expired = frappe.get_all(TOKEN, filters=[["status", "=", "Active"], ["expires_on", "is", "set"], ["expires_on", "<", now]], pluck="name", limit=5000)
    for name in expired:
        mark_expired(name)
    return {"receipts": len(receipts), "tokens": len(expired)}
