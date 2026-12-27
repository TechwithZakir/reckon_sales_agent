"""WhatsApp Embedded Signup: a customer Company connects its OWN WhatsApp number in one step (no tokens copied by hand).

We are a Meta Tech Provider with one shared Meta app. The customer signs in with Facebook inside the Integrations page and
picks or creates a number; Meta returns a one-time code plus the WhatsApp Business Account (WABA) and phone number IDs.
This module orchestrates: ``providers.whatsapp_signup`` makes every Graph call (a fake transport in tests), this module checks
ids, refuses a number another Company holds, stores the encrypted token in the Company's own ``Sales WhatsApp Connection``,
points the Company's settings at the account, makes the one WhatsApp inbox and writes audit rows (never a token or PIN).

The state of a connection (``connection_state``) is a pure function. ``connection_for_account`` is what webhook routing calls.
The shared company account is never touched: a WhatsApp Account is only written when it is this Company's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from reckon_sales_agent.conversations.wa_numbers import MAX_NUMBERS

ID = re.compile(r"^\d{5,25}$")
DOCTYPE = "Sales WhatsApp Connection"

NOT_CONNECTED, WAITING, CONNECTED, EXPIRED, DISCONNECTED = (
    "not_connected", "waiting_for_meta", "connected", "token_expired", "disconnected")


@dataclass(frozen=True)
class State:
    code: str
    can_connect: bool
    can_disconnect: bool
    tone: str                                   # "on" | "warn" | "off"


def connection_state(row: dict | None, app_status: str | None, now: datetime) -> State:
    """The plain state of a Company's WhatsApp connection (pure).

    ``app_status`` is the platform setting "Unknown" / "Not live" / "Live"; only "Not live" changes anything, and only for a
    Company that has no live connection yet (nothing is assumed when it is Unknown)."""
    status = (row or {}).get("status")
    if row and status == "Connected":
        expires = row.get("token_expires_on")
        if expires and now >= expires:
            return State(EXPIRED, True, True, "warn")
        return State(CONNECTED, False, True, "on")
    if row and status == "Token expired":
        return State(EXPIRED, True, True, "warn")
    if app_status == "Not live":
        return State(WAITING, False, False, "warn")
    if row and status == "Disconnected":
        return State(DISCONNECTED, True, False, "off")
    return State(NOT_CONNECTED, True, False, "off")


def state_text(code: str) -> str:
    """The sentence the customer reads (translated by the caller's gettext)."""
    from frappe import _

    return {
        NOT_CONNECTED: _("Not connected. Connect your own WhatsApp number to chat with customers here."),
        WAITING: _("Waiting for Meta approval. WhatsApp connection opens as soon as Meta approves our app. Nothing to do."),
        CONNECTED: _("Connected. Customer messages arrive in Conversations. To reply, add a payment method to your WhatsApp account in Meta's WhatsApp Manager."),
        EXPIRED: _("The connection has expired. Connect WhatsApp again; your conversations are kept."),
        DISCONNECTED: _("Disconnected. Your conversations are kept. Connect again whenever you like."),
    }[code]


@dataclass(frozen=True)
class Connection:
    company: str
    phone_number_id: str
    waba_id: str
    status: str
    token: str = field(default="", repr=False)   # never shown in a log or a repr


def may_use_account(account: str | None, current: str | None, own: list[str], system: bool) -> bool:
    """May this person set the Company's WhatsApp account to ``account``? (pure)

    The system provider may pick any. A Company may only keep the one it uses, switch it off, or use one it connected itself."""
    return not account or system or account == current or account in own


def check_ids(code: str, waba_id: str, phone_number_id: str) -> None:
    """Raise a ValidationError when the values Meta sent us are not what a signup returns."""
    import frappe
    from frappe import _

    from reckon_sales_agent.providers.whatsapp_signup import valid_code

    if not valid_code(code or ""):
        frappe.throw(_("The sign-in code is missing. Start the WhatsApp connection again."))
    if not ID.match(waba_id or "") or not ID.match(phone_number_id or ""):
        frappe.throw(_("Meta did not return the WhatsApp account and number. Finish the steps in Meta, then try again."))


# --------------------------------------------------------------------------- Frappe side


def _client(client=None):
    from reckon_sales_agent.providers.whatsapp_signup import MetaSignup
    from reckon_sales_agent.usage import platform_settings

    if client is not None:
        return client
    platform = platform_settings()
    secret = platform.get_password("meta_app_secret", raise_exception=False) if platform.get("meta_app_secret") else ""
    return MetaSignup(platform.get("meta_app_id") or "", secret)


def _fail(error) -> None:
    import frappe
    from frappe import _

    frappe.throw(_(str(error)))


_FIELDS = ["name", "company", "status", "phone_number_id", "waba_id", "whatsapp_account", "display_phone", "verified_name",
           "token_expires_on", "connected_on", "disconnected_on", "last_checked", "last_error"]
_RANK = {"Connected": 0, "Token expired": 1, "Disconnected": 2}


def pick_row(rows_newest_first: list[dict]) -> dict | None:
    """The Company's current connection among its rows (pure): a connected one first, then an expired one, then the
    latest disconnected one. ``company`` is not unique on the DocType, so this is decided in code."""
    ranked = sorted(enumerate(rows_newest_first), key=lambda t: (_RANK.get(t[1].get("status"), 3), t[0]))
    return ranked[0][1] if ranked else None


def _rows(company: str) -> list[dict]:
    import frappe

    rows = frappe.get_all(DOCTYPE, filters={"company": company}, limit=20, order_by="modified desc", fields=_FIELDS)
    return [dict(r) for r in rows]


def _row(company: str, account: str | None = None) -> dict | None:
    """The connection for one of the Company's numbers, or its current one when no number is named."""
    rows = _rows(company)
    return pick_row([r for r in rows if r.get("whatsapp_account") == account] if account else rows)


def _by_phone(phone_number_id: str) -> dict | None:
    """Whoever holds this number (any Company), read without permission checks. Never shown to the customer."""
    import frappe

    rows = frappe.get_all(DOCTYPE, filters={"phone_number_id": phone_number_id}, limit=1, fields=_FIELDS)
    return rows[0] if rows else None


def refusal(company: str, mine: list[dict], held: dict | None, phone_number_id: str) -> str | None:
    """Why a signup must be refused (pure): another Company holds the number, or this Company has no room for one more.
    ``mine`` are this Company's connections. The other Company is never named."""
    if held and held.get("company") != company and held.get("status") != "Disconnected":
        return "This WhatsApp number is already connected to another Company."
    live = [r for r in mine if r.get("status") in ("Connected", "Token expired")]
    if len(live) >= MAX_NUMBERS and phone_number_id not in [r.get("phone_number_id") for r in live]:
        return "Your Company has as many WhatsApp numbers as it can have. Disconnect one first."
    return None


def _token(row_name: str) -> str:
    from frappe.utils.password import get_decrypted_password

    return get_decrypted_password(DOCTYPE, row_name, "access_token", raise_exception=False) or ""


def _account_token_is_encrypted() -> bool:
    """The provider app's WhatsApp Account must keep its token in a Password field, or we do not write it there."""
    import frappe

    field_ = frappe.get_meta("WhatsApp Account").get_field("token")
    return bool(field_ and field_.fieldtype == "Password")


def _audit(company: str, event: str, detail: dict | None = None) -> None:
    from reckon_sales_agent.conversations import service

    service.audit(company, None, event, "system", "System", detail or {})


def status(company: str) -> dict:
    """What the page shows for this Company: the state and plain words. Never a token."""
    from frappe import _
    from frappe.utils import now_datetime

    from reckon_sales_agent.usage import platform_settings

    row = _row(company)
    app_status = platform_settings().get("whatsapp_app_status") or "Unknown"
    state = connection_state(row, app_status, now_datetime())
    numbers = _numbers(company, app_status)
    can_add = app_status != "Not live" and len([n for n in numbers if n["state"] != DISCONNECTED]) < MAX_NUMBERS
    return {"numbers": numbers, "can_add": can_add, "state": state.code, "tone": state.tone, "text": state_text(state.code), "can_connect": state.can_connect,
            "can_disconnect": state.can_disconnect, "number": (row or {}).get("display_phone") or "",
            "name": (row or {}).get("verified_name") or "",
            "connected_on": str((row or {}).get("connected_on") or ""),
            "problem": _("The last check did not pass. Connect again.") if row and row.get("last_error") else ""}


def _numbers(company: str, app_status: str) -> list[dict]:
    """Every number of the Company in plain words, the main one first. Never a token."""
    from frappe.utils import now_datetime

    from reckon_sales_agent.conversations.wa_numbers import main_account

    main, now, out = main_account(company), now_datetime(), []
    for row in _rows(company):
        state = connection_state(row, app_status, now)
        out.append({"account": row.get("whatsapp_account") or "", "number": row.get("display_phone") or "",
                    "name": row.get("verified_name") or "", "state": state.code, "tone": state.tone,
                    "main": bool(main and row.get("whatsapp_account") == main), "own": True,
                    "can_disconnect": state.can_disconnect})
    if main and not any(n["account"] == main for n in out):  # an account given by the system provider
        out.append({"account": main, "number": "", "name": main, "state": CONNECTED, "tone": "on", "main": True,
                    "own": False, "can_disconnect": False})
    return sorted(out, key=lambda n: not n["main"])


def connection_for_account(account: str) -> Connection | None:
    """The Company that connected this WhatsApp Account, from the server's own record (never from a message).
    None for an account with no live connection of ours (for example the shared account), or when two rows claim it."""
    import frappe

    if not account:
        return None
    rows = frappe.get_all(DOCTYPE, filters={"whatsapp_account": account, "status": "Connected"}, limit=2,
                          fields=["name", "company", "phone_number_id", "waba_id", "status"])
    if len(rows) != 1:
        return None
    r = rows[0]
    return Connection(r.company, r.phone_number_id, r.waba_id, r.status, _token(r.name))


def finish(company: str, code: str, waba_id: str, phone_number_id: str, client=None, now: datetime | None = None) -> str:
    """Connect a customer's number to their Company. Returns the WhatsApp Account's name."""
    import frappe
    from frappe import _
    from frappe.utils import now_datetime

    from reckon_sales_agent.conversations import intake
    from reckon_sales_agent.providers.whatsapp_signup import SignupError, new_pin

    if "frappe_whatsapp" not in frappe.get_installed_apps():
        frappe.throw(_("Install the Frappe WhatsApp app (frappe_whatsapp) on this site first."))
    if not _account_token_is_encrypted():
        frappe.throw(_("This version of the WhatsApp app cannot keep the connection safely. Ask your system provider."))
    check_ids(code, waba_id, phone_number_id)
    now = now or now_datetime()

    held = _by_phone(phone_number_id)
    taken = frappe.db.get_value("WhatsApp Account", {"phone_id": phone_number_id}, "name")
    owner = frappe.db.get_value("Sales Agent Settings", {"whatsapp_account": taken}, "name") if taken else None
    why = refusal(company, _rows(company), held, phone_number_id) or (
        "This WhatsApp number is already connected to another Company." if owner and owner != company else None)
    if not why and owner == company and not (held and held.get("company") == company):
        why = "This number is already set up for your Company."  # a working account set up by hand is left alone
    if why:
        frappe.throw(_(why))

    existing = held   # this number's own row (ours, or one another Company released); None for a new number
    meta = _client(client)
    try:
        grant = meta.exchange_code(code)
        info = meta.phone_info(grant.token, phone_number_id)
        pin = _stored_pin(existing["name"]) if existing and existing.get("phone_number_id") == phone_number_id else ""
        pin = pin or new_pin()
        # Meta allows 10 register calls per number per 72 hours: a number we registered that only needs a new token is not registered again.
        if not (existing and existing.get("phone_number_id") == phone_number_id and existing.get("status") == "Token expired"):
            meta.register(grant.token, phone_number_id, pin)
        meta.subscribe(grant.token, waba_id)
    except SignupError as exc:
        _audit(company, "whatsapp_connect_failed", {"kind": exc.kind, "code": exc.code})
        _fail(exc)

    values = {"company": company, "status": "Connected", "phone_number_id": phone_number_id, "waba_id": waba_id,
              "display_phone": info.display_phone, "verified_name": info.verified_name, "access_token": grant.token,
              "register_pin": pin, "connected_on": now, "disconnected_on": None, "last_error": None, "last_checked": now,
              "token_expires_on": now + timedelta(seconds=grant.expires_in) if grant.expires_in else None}
    verify = _verify_token()
    title = f"{company} WhatsApp"
    if not taken and frappe.db.exists("WhatsApp Account", title[:140]):  # the Company's next number
        title = f"{company[:100]} WhatsApp {info.display_phone or phone_number_id[-4:]}"
    account_name = taken or frappe.get_doc({
        "doctype": "WhatsApp Account", "account_name": title[:140], "phone_id": phone_number_id,
        "business_id": waba_id, "app_id": _app_id(), "token": grant.token, "webhook_verify_token": verify,
        "status": "Active"}).insert(ignore_permissions=True).name
    if taken:  # this Company's own account (checked above): refresh its token and ids
        doc = frappe.get_doc("WhatsApp Account", taken)
        doc.token, doc.business_id, doc.status = grant.token, waba_id, "Active"
        doc.save(ignore_permissions=True)
    values["whatsapp_account"] = account_name
    if existing:
        doc = frappe.get_doc(DOCTYPE, existing["name"])
        doc.update(values)  # also takes over a number another Company disconnected
        doc.save(ignore_permissions=True)
    else:
        frappe.get_doc({"doctype": DOCTYPE, **values}).insert(ignore_permissions=True)

    settings = frappe.get_doc("Sales Agent Settings", company)
    settings.whatsapp_account = settings.get("whatsapp_account") or account_name  # the main number stays the main one
    settings.whatsapp_enabled = 1
    settings.save(ignore_permissions=True)
    intake.default_inbox(company, "WhatsApp", account_name)
    _audit(company, "whatsapp_token_refreshed" if existing and existing.get("company") == company and existing.get("status") != "Disconnected"
           else "whatsapp_connected",
           {"phone_number_id": phone_number_id, "waba_id": waba_id})
    return account_name


def disconnect(company: str, client=None, now: datetime | None = None, account: str | None = None) -> bool:
    """Stop receiving this Company's WhatsApp messages: unsubscribe (best effort), delete our copy of the token and PIN, keep every conversation. Returns False when there was nothing to disconnect."""
    import frappe
    from frappe.utils import now_datetime

    from reckon_sales_agent.providers.whatsapp_signup import SignupError

    row = _row(company, account)
    if not row or row.get("status") == "Disconnected":
        return False
    now = now or now_datetime()
    token = _token(row["name"])
    try:
        shared = any(r.get("waba_id") == row["waba_id"] and r.get("status") == "Connected" for r in _rows(company)
                     if r["name"] != row["name"])
        if token and not shared:
            _client(client).unsubscribe(token, row["waba_id"])
    except SignupError:
        pass  # an expired token cannot unsubscribe; we still stop using it and delete it
    doc = frappe.get_doc(DOCTYPE, row["name"])
    doc.update({"status": "Disconnected", "access_token": "", "register_pin": "", "disconnected_on": now,
                "token_expires_on": None})
    doc.save(ignore_permissions=True)
    others = [r for r in _rows(company) if r["name"] != row["name"]]
    account = row.get("whatsapp_account")
    if account and frappe.db.exists("WhatsApp Account", account) and _account_token_is_encrypted():
        frappe.db.set_value("WhatsApp Account", account, "token", "")  # its status field is left as the provider app has it
    settings = frappe.get_doc("Sales Agent Settings", company)
    if account and settings.get("whatsapp_account") == account:  # only this connection's own account, never the shared one
        following = next((r.get("whatsapp_account") for r in others if r.get("status") == "Connected"), None)
        settings.whatsapp_enabled = 1 if following else 0
        settings.whatsapp_account = following  # None lets a released number move to the Company that owns it
        settings.save(ignore_permissions=True)
    _audit(company, "whatsapp_disconnected", {"phone_number_id": row["phone_number_id"]})
    return True


def check(company: str, client=None, now: datetime | None = None, account: str | None = None) -> dict:
    """Ask Meta whether the saved token still works; mark the connection expired when it does not."""
    import frappe
    from frappe.utils import now_datetime

    from reckon_sales_agent.providers.whatsapp_signup import SignupError

    row = _row(company, account)
    if not row or row.get("status") != "Connected":
        return status(company)
    now = now or now_datetime()
    doc = frappe.get_doc(DOCTYPE, row["name"])
    try:
        _client(client).phone_info(_token(row["name"]), row["phone_number_id"])
        doc.update({"last_checked": now, "last_error": None})
    except SignupError as exc:
        doc.update({"last_checked": now, "last_error": exc.kind})
        if exc.kind == "token":
            doc.update({"status": "Token expired"})
            _audit(company, "whatsapp_token_expired", {"phone_number_id": row["phone_number_id"]})
    doc.save(ignore_permissions=True)
    return status(company)


def mark_token_expired(company: str, now: datetime | None = None, account: str | None = None) -> bool:
    """Meta answered 190 or 0 for this Company's token (for example while sending): mark the connection "Token expired" so the page
    offers Reconnect. Idempotent: True only the first time (when the status changed); nothing but ids is logged."""
    import frappe
    from frappe.utils import now_datetime

    row = _row(company, account)
    if not row or row.get("status") != "Connected":
        return False
    frappe.db.set_value(DOCTYPE, row["name"], {"status": "Token expired", "last_error": "token",
                                               "last_checked": now or now_datetime()})
    _audit(company, "whatsapp_token_expired", {"phone_number_id": row["phone_number_id"]})
    return True


def _stored_pin(row_name: str) -> str:
    from frappe.utils.password import get_decrypted_password

    return get_decrypted_password(DOCTYPE, row_name, "register_pin", raise_exception=False) or ""


def _app_id() -> str:
    from reckon_sales_agent.usage import platform_settings

    return platform_settings().get("meta_app_id") or ""


def _verify_token() -> str:
    from reckon_sales_agent.usage import platform_settings

    platform = platform_settings()
    return platform.get_password("meta_verify_token", raise_exception=False) if platform.get("meta_verify_token") else ""
