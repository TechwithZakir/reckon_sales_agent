"""Save to Reckon: the API behind the Chrome extension (sprint LC1). Contract: ``docs/lead-agent/leadcapture-api.md``.

Extension functions (``me``, ``lookup``, ``resolve``, ``capture``, ``lists``) are guest-allowed: they authenticate with
``X-Reckon-Token: rsl_<token_id>.<secret>`` and ignore session cookies completely. The Company comes from the stored token,
never from the request. Desk functions (``status``, ``issue_token``, ``list_tokens``, ``revoke_token``, ``revoke_all``) use the
normal Frappe session for the token page. All logic is in ``leadcapture/service.py``.
"""

from __future__ import annotations

import json

import frappe
from werkzeug.wrappers import Response

from reckon_sales_agent.leadcapture import inputs, service
from reckon_sales_agent.leadcapture import scopes as scope_rules
from reckon_sales_agent.leadcapture.errors import CaptureError

MAX_BODY = 32 * 1024
UNREADABLE = "The request could not be read."


def _reply(ok: bool, data: dict | None = None, error: str | None = None, code: str | None = None, status: int = 200,
           retry_after: int = 0) -> Response:
    body = {"ok": ok}
    if ok:
        body["data"] = data or {}
    else:
        body["error"] = error or "Something went wrong."
        body["code"] = code or "server_error"
        if retry_after:
            body["retry_after"] = int(retry_after)
    response = Response(json.dumps(body, default=str, ensure_ascii=False), status=status, mimetype="application/json")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if retry_after:
        response.headers["Retry-After"] = str(int(retry_after))
    return response


def _body() -> dict:
    kind = (frappe.request.content_type or "").split(";")[0].strip().lower()
    if kind not in ("application/json", "text/plain"):
        raise CaptureError(415, "bad_request", UNREADABLE)
    length = frappe.request.content_length
    if length is not None and length > MAX_BODY:
        raise CaptureError(413, "too_large", "That is too large.")
    raw = frappe.request.get_data() or b""
    if len(raw) > MAX_BODY:
        raise CaptureError(413, "too_large", "That is too large.")
    try:
        data = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        raise CaptureError(400, "bad_request", UNREADABLE) from None
    if not isinstance(data, dict):
        raise CaptureError(400, "bad_request", UNREADABLE)
    return data


def _query() -> dict:
    args = getattr(frappe.request, "args", None) or {}
    return {k: args.get(k) for k in ("place_id", "domain", "phone", "name", "city", "source_url") if args.get(k) is not None}


def _token_header() -> str:
    """``Bearer rsl_...`` from the ``X-Reckon-Token`` header. Frappe itself rejects any other two-part ``Authorization`` header
    (Bearer or token) before our code runs, so the extension sends the token in its own header."""
    value = (frappe.get_request_header("X-Reckon-Token") or "").strip()
    return "Bearer " + value if value else ""


def _run(method: str, handler) -> Response:
    """Check the method, authenticate by token only, run as the token's user, answer in the one JSON shape."""
    try:
        if frappe.request.method != method:
            raise CaptureError(405, "bad_method", "That is not how this function is called.")
        caller = service.authenticate(_token_header(), getattr(frappe.local, "request_ip", "") or "")
        with service.acting_as(caller.user):
            result = handler(caller)
        frappe.db.commit()
        return _reply(True, result)
    except CaptureError as exc:
        if exc.code != "token_revoked_burst":  # that one already saved the revocation
            frappe.db.rollback()
        return _reply(False, error=exc.message, code=exc.code, status=exc.status, retry_after=exc.retry_after)
    except Exception:  # noqa: BLE001 - nothing from the request or the token is logged
        frappe.db.rollback()
        frappe.log_error(title="Save to Reckon request failed")
        return _reply(False, error="Something went wrong. Please try again.", code="server_error", status=500)


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def me():
    """Check the token and show who it belongs to, its limits and what is left."""
    return _run("GET", service.me)


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def lookup():
    """Is this business already saved? Query: place_id, domain, phone, name + city, source_url."""
    return _run("GET", lambda caller: service.lookup(caller, _query()))


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def resolve():
    """Which business is this page? Body: page_url, page_title, lat, lng, region (name optional)."""
    return _run("POST", lambda caller: service.resolve(caller, _body()))


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def capture():
    """Save one business. Header Idempotency-Key is required."""
    return _run("POST", lambda caller: service.capture(caller, frappe.get_request_header("Idempotency-Key"), _body()))


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def lists():
    """Tags and open campaigns the extension may file a business under."""
    return _run("GET", service.lists)


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def consent_wording():
    """The short note the extension shows near the Save button."""
    return _run("GET", service.consent_wording)


# --------------------------------------------------------------------------- Desk functions (session)


def _desk() -> dict:
    """The logged-in user's context: their Company comes from the server, never from the browser."""
    from reckon_sales_agent.tenant import current_company
    from reckon_sales_agent.usage import assert_entitled

    if frappe.session.user == "Guest" or not scope_rules.may_use(frappe.get_roles()):
        frappe.throw(frappe._("You do not have access to this page."), frappe.PermissionError)
    company = current_company()
    assert_entitled(company)
    return service.desk_context(frappe.session.user, company, frappe.get_roles())


def _desk_error(exc: CaptureError):
    kinds = {403: frappe.PermissionError, 404: frappe.DoesNotExistError}
    frappe.throw(exc.message, kinds.get(exc.status, frappe.ValidationError))


@frappe.whitelist(methods=["GET"])
def status() -> dict:
    ctx = _desk()
    return service.desk_status(ctx["company"], ctx["manager"])


@frappe.whitelist(methods=["POST"])
def issue_token(label: str = "") -> dict:
    """A new connection for the extension. The full token is in the answer once and is never stored or shown again."""
    ctx = _desk()
    try:
        return service.desk_issue(ctx, label)
    except CaptureError as exc:
        _desk_error(exc)


@frappe.whitelist(methods=["GET"])
def list_tokens(all_users: int = 0) -> dict:
    ctx = _desk()
    return service.desk_list(ctx, bool(int(all_users or 0)))


@frappe.whitelist(methods=["POST"])
def revoke_token(token_id: str = "") -> dict:
    ctx = _desk()
    try:
        return service.desk_revoke(ctx, token_id)
    except CaptureError as exc:
        _desk_error(exc)


@frappe.whitelist(methods=["POST"])
def revoke_all(user: str = "") -> dict:
    ctx = _desk()
    try:
        return service.desk_revoke_all(ctx, inputs.clean_text(user, 140))
    except CaptureError as exc:
        _desk_error(exc)
