"""Save to Reckon: authentication, guards and the five extension functions, plus the Desk token functions.

The Company is the Company of the person the token was issued to; it is read from the stored token, never from the request.
Session cookies are ignored: every extension call runs as the token's user (``acting_as``), whoever the browser is logged in as.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass

import frappe
from frappe.utils import now_datetime

from reckon_sales_agent.campaigns import tags as tag_rules
from reckon_sales_agent.campaigns.suppression import is_suppressed
from reckon_sales_agent.constants import USAGE_DISCOVERY
from reckon_sales_agent.discovery.normalize import (
    apply_field_policy,
    calling_code,
    normalize_domain,
    normalize_name,
    normalize_phone,
)
from reckon_sales_agent.usage import (
    NotEntitled,
    QuotaExceeded,
    assert_entitled,
    get_limit,
    get_used,
    log_activity,
    reserve,
)

from . import idempotency, inputs, places, store, tokens
from . import limits as limit_rules
from . import scopes as scope_rules
from .errors import CaptureError, bad_request, invalid_token

API_VERSION = 1
MAX_MATCHES = 10
MAX_BAD_AUTH = 30            # failed sign-ins per address per 10 minutes
PLATFORM_ROLES = frozenset({"System Manager", "Reckon Vendor Superuser"})

_counters = None
clock = time.time            # tests replace this


def set_counters(counters) -> None:
    global _counters
    _counters = counters


def counters():
    return _counters if _counters is not None else limit_rules.FrappeCounters()


def _limits() -> dict:
    return limit_rules.merged_limits((frappe.conf or {}).get("leadcapture_limits"))


# --------------------------------------------------------------------------- who is calling


@dataclass(frozen=True)
class Caller:
    token_id: str
    company: str
    user: str
    scopes: tuple
    label: str
    expires_on: object
    ip: str


@contextmanager
def acting_as(user: str):
    """Run as the token's user for the call, whatever the browser's own session says; restore afterwards."""
    previous = frappe.session.user
    frappe.set_user(user)
    try:
        yield
    finally:
        frappe.set_user(previous)


def _ip_key(ip: str, ts: float) -> str:
    return f"lc:bad:{hashlib.sha256((ip or '-').encode()).hexdigest()[:16]}:{int(ts // 600)}"


def _user_allowed(user: str, company: str) -> bool:
    if not frappe.db.get_value("User", user, "enabled"):
        return False
    roles = set(frappe.get_roles(user))
    if not scope_rules.may_use(roles):
        return False
    if roles & PLATFORM_ROLES:
        return True
    return bool(frappe.db.exists("Tenant User Assignment", {"user": user, "company": company, "active": 1}))


def authenticate(header, ip: str = "") -> Caller:
    """The Caller for a valid token, else the one uniform 401. Session cookies play no part."""
    ts = clock()
    c = counters()
    if c.get(_ip_key(ip, ts)) >= MAX_BAD_AUTH:
        raise CaptureError(429, "rate_limited", "Too many failed attempts. Please wait a few minutes.", 600)

    def fail():
        c.hit(_ip_key(ip, ts), 600)
        return invalid_token()

    parsed = tokens.parse_bearer(header)
    if not parsed:
        raise fail()
    token_id, secret = parsed
    row = store.find(token_id)
    if not row or not tokens.verify_secret(store.pepper(), secret, row.get("secret_hash")):
        raise fail()
    now = now_datetime()
    if row["status"] != "Active":
        raise fail()
    if tokens.is_expired(row["expires_on"], now):
        store.mark_expired(token_id)
        raise fail()
    if not _user_allowed(row["user"], row["company"]):
        raise fail()
    store.touch(token_id, ip, now, row.get("use_count"))
    return Caller(token_id, row["company"], row["user"], scope_rules.parse_scopes(row["scopes"]), row.get("label") or "",
                  row["expires_on"], ip or "")


def guard(caller: Caller, function: str, kind: str = "request") -> None:
    """Scope, feature switch, subscription, then limits. Raises a plain refusal."""
    if not scope_rules.allows(caller.scopes, function):
        raise CaptureError(403, "forbidden_scope", "This connection is not allowed to do that. Connect again to get a new one.")
    if not int(frappe.db.get_value("Sales Agent Settings", caller.company, "leadcapture_enabled") or 0):
        raise CaptureError(403, "feature_off", "Save to Reckon is switched off for your company. Ask your admin to turn it on.")
    try:
        assert_entitled(caller.company)
    except NotEntitled:
        raise CaptureError(403, "not_entitled", "Your company has no active Sales Agent subscription.") from None
    try:
        limit_rules.enforce(counters(), token_id=caller.token_id, company=caller.company, kind=kind, ts=clock(), limits=_limits())
    except limit_rules.Burst as burst:
        now = now_datetime()
        if store.revoke(caller.token_id, "system", f"Abnormal burst of {burst}", now):
            with acting_as(caller.user):
                log_activity(caller.company, "extension_token_revoked", None,
                             f"Connection '{caller.label}' was switched off: far too many {burst} in one minute.", actor_type="system")
        frappe.db.commit()
        raise CaptureError(429, "token_revoked_burst", "This connection was switched off because it was far too fast. "
                           "Connect again if this was you.") from None


# --------------------------------------------------------------------------- helpers


def places_key(company: str) -> str:
    try:
        return frappe.get_doc("Sales Agent Settings", company).get_password("leadcapture_places_key", raise_exception=False) or ""
    except Exception:  # noqa: BLE001 - no key is a normal state
        return ""


def _full_name(user: str | None) -> str:
    return (frappe.db.get_value("User", user, "full_name") if user else "") or user or ""


def _quota(company: str) -> dict:
    return {"used": get_used(company, USAGE_DISCOVERY), "limit": get_limit(company, USAGE_DISCOVERY)}


def _country_code(company: str) -> str:
    return calling_code(frappe.db.get_value("Company", company, "country") or "")


def _view(row: dict, reasons: list[str]) -> dict:
    by = row.get("captured_by")
    return {"prospect": row["name"], "business_name": row.get("business_name") or "", "city": row.get("city") or "",
            "matched_on": reasons, "status": row.get("review_status") or "", "do_not_contact": bool(row.get("do_not_contact")),
            "saved_by": {"user": by, "name": _full_name(by)} if by else None,
            "saved_on": str(row.get("captured_at") or row.get("first_seen") or row.get("creation") or ""),
            "via": row.get("source_type") or ""}


def find_matches(company: str, *, place_id: str = "", domain: str = "", phone: str = "", name: str = "", city: str = "",
                 source_url: str = "") -> list[dict]:
    """Prospects of this Company that match any key, best first. Local database only."""
    base = {"company": company, "review_status": ["!=", "Merged"]}
    fields = ["name", "business_name", "city", "review_status", "do_not_contact", "captured_by", "captured_at", "first_seen",
              "creation", "source_type"]
    found: dict[str, list[str]] = {}
    rows: dict[str, dict] = {}

    def look(reason: str, extra: dict) -> None:
        for row in frappe.get_all("Sales Prospect", filters={**base, **extra}, fields=fields, limit=MAX_MATCHES):
            rows[row["name"]] = dict(row)
            found.setdefault(row["name"], [])
            if reason not in found[row["name"]]:
                found[row["name"]].append(reason)

    if place_id:
        look("place_id", {"external_id": place_id})
    if source_url:
        look("source_url", {"source_url": source_url})
    host = normalize_domain(domain)
    if host:
        look("domain", {"domain": host})
    number = normalize_phone(phone, _country_code(company)) if phone else ""
    if number:
        look("phone", {"normalized_phone": number})
    normal = normalize_name(name)
    if normal and city:
        look("name_city", {"normalized_name": normal, "city": city})
    order = sorted(found, key=lambda n: (-len(found[n]), n))[:MAX_MATCHES]
    return [_view(rows[n], found[n]) for n in order]


# --------------------------------------------------------------------------- extension functions


def me(caller: Caller) -> dict:
    guard(caller, "me")
    now = now_datetime()
    cap, res = _limits()["token"]["capture"], _limits()["token"]["resolve"]
    return {
        "api_version": API_VERSION, "company": caller.company, "user": caller.user, "full_name": _full_name(caller.user),
        "label": caller.label, "scopes": list(caller.scopes), "expires_on": str(caller.expires_on),
        "days_left": tokens.days_left(caller.expires_on, now), "places_lookup": bool(places_key(caller.company)),
        "limits": {"capture_per_hour": cap[0], "capture_per_day": cap[1], "resolve_per_hour": res[0], "resolve_per_day": res[1]},
        "remaining": limit_rules.remaining(counters(), caller.token_id, clock(), _limits()),
        "quota": _quota(caller.company),
    }


def lookup(caller: Caller, params: dict) -> dict:
    guard(caller, "lookup")
    place_id = inputs.clean_place_id(params.get("place_id"))
    domain = inputs.clean_text(params.get("domain"), 300)
    phone = inputs.clean_text(params.get("phone"), 40)
    name = inputs.clean_text(params.get("name"), 140)
    city = inputs.clean_text(params.get("city"), 140)
    source_url = inputs.clean_url(params.get("source_url"), strip_tracking=True, label="page address")
    if not (place_id or domain or phone or (name and city) or source_url):
        raise bad_request("Send at least a place ID, website, phone, name with city, or page address.")
    matches = find_matches(caller.company, place_id=place_id, domain=domain, phone=phone, name=name, city=city,
                           source_url=source_url)
    flagged = is_suppressed(caller.company, phone=phone or None, website=domain or None)
    return {"already_saved": bool(matches), "suppressed": bool(flagged or any(m["do_not_contact"] for m in matches)),
            "matches": matches}


def resolve(caller: Caller, body: dict) -> dict:
    guard(caller, "resolve", "resolve")
    key = places_key(caller.company)
    if not key:
        raise CaptureError(409, "no_places_key", "Add your own Google Places key in your Sales Agent settings first.")
    page_url = inputs.clean_url(body.get("page_url"), 2000, label="page address")
    title = inputs.clean_text(body.get("page_title"), 300)
    ref = places.parse_reference(page_url, title)
    name = inputs.clean_text(body.get("name"), 200) or ref.name
    lat = inputs.clean_float(body.get("lat"), -90, 90, "latitude")
    lng = inputs.clean_float(body.get("lng"), -180, 180, "longitude")
    lat, lng = (lat, lng) if lat is not None and lng is not None else (ref.lat, ref.lng)
    region = inputs.clean_region(body.get("region")) or ref.region
    if not name:
        raise bad_request("We could not tell which business this page shows. Type its name.")
    found = places.search(key, name, lat, lng, region)
    for candidate in found:
        hit = find_matches(caller.company, place_id=candidate["place_id"])
        candidate["saved"] = hit[0] if hit else None
    return {"reference": {"name": name, "lat": lat, "lng": lng, "region": region}, "candidates": found}


def lists(caller: Caller) -> dict:
    guard(caller, "lists")
    counts: Counter = Counter()
    for row in frappe.get_all("Sales Prospect", filters={"company": caller.company}, fields=["tags"], limit=3000):
        counts.update(tag_rules.normalize(row.get("tags")))
    campaigns = frappe.get_all("Sales Discovery Campaign", filters={"company": caller.company,
                                                                    "status": ["in", ["Draft", "Planned", "Running"]]},
                               fields=["name", "campaign_name"], order_by="modified desc", limit=50)
    return {"tags": [t for t, _n in counts.most_common(50)],
            "campaigns": [{"id": c["name"], "title": c.get("campaign_name") or c["name"]} for c in campaigns]}


def consent_wording(caller: Caller) -> dict:
    """The short note the extension shows near Save: what the business may save, and that it is not legal advice."""
    from reckon_sales_agent.dataprotection.wording import consent_wording as texts

    guard(caller, "consent_wording")
    all_texts = texts()
    return {"extension": all_texts["extension"], "disclaimer": all_texts["disclaimer"]}


# --------------------------------------------------------------------------- capture


def _clean_capture(company: str, body: dict) -> dict:
    name = inputs.clean_text(body.get("business_name"), 140)
    if not name:
        raise bad_request("Give the business a name.")
    email = inputs.clean_email(body.get("email"))
    if len(email) > 140:
        raise bad_request("The email address is not valid.")
    campaign = inputs.clean_text(body.get("discovery_campaign"), 140)
    if campaign and frappe.db.get_value("Sales Discovery Campaign", campaign, "company") != company:
        raise bad_request("That campaign was not found.")
    return {
        "business_name": name, "place_id": inputs.clean_place_id(body.get("place_id")),
        "website": inputs.clean_url(body.get("website"), 1000, label="website"), "email": email,
        "phone": inputs.clean_phone(body.get("phone")), "address": inputs.clean_text(body.get("address"), 300),
        "city": inputs.clean_text(body.get("city"), 140), "country": inputs.clean_text(body.get("country"), 140),
        "category": inputs.clean_text(body.get("category"), 140),
        "source_url": inputs.clean_url(body.get("page_url"), 1000, strip_tracking=True, label="page address"),
        "note": inputs.clean_text(body.get("note"), 1000), "tags": inputs.clean_tags(body.get("tags")),
        "discovery_campaign": campaign,
    }


def _place_fields(company: str, place_id: str, now) -> tuple[dict, dict, object]:
    """Website and phone for the chosen place, under the Places field rules (kept 30 days, never copied to the CRM)."""
    key = places_key(company)
    if not (place_id and key):
        return {}, {}, None
    got = places.details(key, place_id)
    if got is None:
        return {}, {}, None
    fields = {"website": got.website, "phone": got.international_phone or got.national_phone}
    policy = {"website": places.field_policy(), "phone": places.field_policy()}
    return apply_field_policy(fields, policy, got.retrieved_at, "google_places_api", now.date())


def _safe_url(value) -> str:
    try:
        return inputs.clean_url(value, 1000, label="website")
    except CaptureError:
        return ""


def capture(caller: Caller, idem_key, body: dict) -> dict:
    guard(caller, "capture", "capture")
    if not idempotency.valid_key(idem_key):
        raise bad_request("Send an Idempotency-Key of 8 to 80 letters, digits, dashes or underscores.")
    now = now_datetime()
    body_hash = idempotency.request_hash(body if isinstance(body, dict) else {})
    prior = store.claim_receipt(caller.company, caller.user, caller.token_id, idem_key, body_hash, now)
    if prior is not None:
        if prior.get("request_hash") != body_hash:
            raise CaptureError(409, "idempotency_conflict", "That Idempotency-Key was already used for a different save.")
        if not prior.get("response"):
            raise CaptureError(429, "rate_limited", "That save is still being processed. Try again in a moment.", 2)
        return {**json.loads(prior["response"]), "replayed": True}
    try:
        data = _capture_new(caller, _clean_capture(caller.company, body if isinstance(body, dict) else {}), now)
    except BaseException:
        store.drop_receipt(caller.company, caller.user, idem_key)  # a failed attempt is not remembered
        raise
    store.finish_receipt(caller.company, caller.user, idem_key, data, data.get("prospect"))
    return data


def _capture_new(caller: Caller, c: dict, now) -> dict:
    company = caller.company
    matches = find_matches(company, place_id=c["place_id"], domain=c["website"], phone=c["phone"], name=c["business_name"],
                           city=c["city"])
    if matches:
        first = matches[0]
        flags = ["do_not_contact"] if first["do_not_contact"] else []
        return {"result": "duplicate", "prospect": first["prospect"], "business_name": first["business_name"],
                "review_status": first["status"], "capture_method": None, "flagged": bool(flags), "flags": flags,
                "duplicate_of": first, "message": "This business is already saved.", "replayed": False,
                "quota": _quota(company)}
    try:
        reserve(company, USAGE_DISCOVERY, 1)
    except QuotaExceeded:
        raise CaptureError(403, "quota_exceeded", "Your monthly limit for saved businesses is used up.") from None
    kept, provenance, retention_until = _place_fields(company, c["place_id"], now)
    website = c["website"] or _safe_url(kept.get("website"))
    phone = c["phone"] or kept.get("phone") or ""
    for field in ("website", "phone"):  # the provenance only describes values that really came from Places
        if field in provenance and {"website": website, "phone": phone}[field] != kept.get(field):
            provenance.pop(field)
    if not provenance:
        retention_until = None
    suppressed = is_suppressed(company, email=c["email"] or None, phone=phone or None, website=website or None)
    method = "reference" if c["place_id"] else "manual"
    note = f"Saved with the browser extension by {_full_name(caller.user)}." + (f" {c['note']}" if c["note"] else "")
    values = {
        "doctype": "Sales Prospect", "company": company, "business_name": c["business_name"], "website": website or None,
        "email": c["email"] or None, "phone": phone or None, "address": c["address"] or None, "city": c["city"] or None,
        "country": c["country"] or None, "industry": c["category"] or None, "source_type": "extension",
        "external_id": c["place_id"] or None, "source_url": c["source_url"] or None, "capture_method": method,
        "captured_by": caller.user, "captured_at": now, "first_seen": now, "last_seen": now, "review_status": "Pending",
        "review_notes": note[:1000], "tags": tag_rules.to_text(c["tags"]) or None,
        "discovery_campaign": c["discovery_campaign"] or None,
        "retention_until": retention_until, "provenance_json": json.dumps(provenance, sort_keys=True) if provenance else None,
        "domain": normalize_domain(website), "normalized_name": normalize_name(c["business_name"]),
        "normalized_phone": normalize_phone(phone, _country_code(company)) if phone else "",
    }
    if suppressed:
        values.update(do_not_contact=1, contactability="Suppressed")
    doc = frappe.get_doc(values)
    doc.insert(ignore_permissions=True)
    log_activity(company, "prospect_captured_extension", doc,
                 f"{method} via connection '{caller.label}'" + (" (do not contact)" if suppressed else ""))
    flags = ["do_not_contact"] if suppressed else []
    message = ("Saved, but this business is on your do-not-contact list, so it can never be contacted from here."
               if suppressed else "Saved. It waits in your review list.")
    return {"result": "created", "prospect": doc.name, "business_name": c["business_name"], "review_status": "Pending",
            "capture_method": method, "flagged": bool(flags), "flags": flags, "duplicate_of": None, "message": message,
            "replayed": False, "quota": _quota(company)}


# --------------------------------------------------------------------------- Desk functions (session auth, same Company rule)


def desk_context(user: str, company: str, roles) -> dict:
    return {"user": user, "company": company, "manager": scope_rules.may_manage(roles)}


def desk_status(company: str, manager: bool) -> dict:
    return {"enabled": bool(int(frappe.db.get_value("Sales Agent Settings", company, "leadcapture_enabled") or 0)),
            "places_key_set": bool(places_key(company)), "can_manage": manager, "token_days": tokens.TOKEN_DAYS,
            "scopes": list(scope_rules.DEFAULT_SCOPES),
            "extension_api": "/api/method/reckon_sales_agent.api_v1_leadcapture."}


def desk_issue(ctx: dict, label) -> dict:
    if not int(frappe.db.get_value("Sales Agent Settings", ctx["company"], "leadcapture_enabled") or 0):
        raise CaptureError(403, "feature_off", "Save to Reckon is switched off for your company. Turn it on in your Sales Agent settings.")
    clean = inputs.clean_label(label)
    now = now_datetime()
    most = tokens.MAX_ACTIVE_PER_USER
    if store.active_count(ctx["company"], ctx["user"], now) >= most:
        raise bad_request(f"You already have {most} active connections. Switch one off first.")
    issued = store.issue(ctx["company"], ctx["user"], clean, now)
    log_activity(ctx["company"], "extension_token_issued", None, f"Connection '{clean}' for {ctx['user']}.")
    return issued


def _tidy(row: dict, now) -> dict:
    status = row["status"]
    if status == "Active" and tokens.is_expired(row.get("expires_on"), now):
        status = "Expired"
    return {"token_id": row["token_id"], "label": row.get("label") or "", "user": row["user"], "full_name": _full_name(row["user"]),
            "status": status, "created_on": str(row.get("creation") or ""), "expires_on": str(row.get("expires_on") or ""),
            "last_used_on": str(row.get("last_used_on") or ""), "last_used_ip": row.get("last_used_ip") or "",
            "use_count": int(row.get("use_count") or 0), "scopes": list(scope_rules.parse_scopes(row.get("scopes"))),
            "revoked_on": str(row.get("revoked_on") or ""), "revoked_by": row.get("revoked_by") or "",
            "revoke_reason": row.get("revoke_reason") or ""}


def desk_list(ctx: dict, all_users: bool) -> dict:
    now = now_datetime()
    user = None if (all_users and ctx["manager"]) else ctx["user"]
    return {"tokens": [_tidy(r, now) for r in store.listing(ctx["company"], user)]}


def _own_or_managed(ctx: dict, token_id: str) -> dict:
    row = store.find(token_id) if isinstance(token_id, str) and len(token_id) <= 32 else None
    if not row or row["company"] != ctx["company"] or (row["user"] != ctx["user"] and not ctx["manager"]):
        raise CaptureError(404, "not_found", "That connection was not found.")  # another Company's looks the same
    return row


def desk_revoke(ctx: dict, token_id: str) -> dict:
    row = _own_or_managed(ctx, token_id)
    done = store.revoke(row["token_id"], ctx["user"], "Switched off by " + ("its owner" if row["user"] == ctx["user"] else "a manager"),
                        now_datetime())
    if done:
        log_activity(ctx["company"], "extension_token_revoked", None, f"Connection '{row.get('label')}' of {row['user']}.")
    return {"revoked": bool(done)}


def desk_revoke_all(ctx: dict, user) -> dict:
    target = ctx["user"]
    if user and user != ctx["user"]:
        if not ctx["manager"]:
            raise CaptureError(403, "forbidden_scope", "Only a manager can switch off other people's connections.")
        target = inputs.clean_text(user, 140)
    now = now_datetime()
    count = 0
    for name in store.revokable(ctx["company"], target):
        count += 1 if store.revoke(name, ctx["user"], "All connections switched off", now) else 0
    if count:
        log_activity(ctx["company"], "extension_token_revoked", None, f"{count} connection(s) of {target} switched off.")
    return {"revoked": count}


def purge() -> dict:
    """Scheduled daily (hooks.py)."""
    done = store.purge(now_datetime())
    frappe.db.commit()
    return done
