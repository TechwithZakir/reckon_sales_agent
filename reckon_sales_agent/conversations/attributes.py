"""Custom attribute definitions, contact profile helpers and value validation. Owner: CA1.

Contact attributes live in ``Conv Contact Profile.attributes_json`` (never in Sales Prospect). The profile is created on
first use under the Company lock, because uniqueness of (Company, contact) is kept in code, not by an index.
"""

from __future__ import annotations

import json
import re
from datetime import date

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import service

DATA_TYPES = ("Text", "Number", "Date", "List", "Link", "Checkbox")
_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
MAX_ATTRIBUTES = 50


def validate_value(data_type: str, value, options: str | None = None):
    """The cleaned value for one attribute, or ``ValidationFailed`` with a plain sentence."""
    if data_type == "Checkbox":
        if isinstance(value, bool):
            return value
        if str(value).lower() in ("1", "true", "yes", "on"):
            return True
        if str(value).lower() in ("0", "false", "no", "off", ""):
            return False
        raise ValidationFailed("Choose yes or no.")
    text = " ".join(str(value if value is not None else "").split())
    if not text:
        return ""
    if data_type == "Number":
        try:
            number = float(text)
        except ValueError:
            raise ValidationFailed("Enter a number.") from None
        return int(number) if number == int(number) else number
    if data_type == "Date":
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            raise ValidationFailed("Enter a date like 2026-12-31.") from None
    if data_type == "List":
        choices = [o.strip() for o in (options or "").splitlines() if o.strip()]
        if text not in choices:
            raise ValidationFailed("Choose a value from the list.")
        return text
    if len(text) > (140 if data_type == "Link" else 500):
        raise ValidationFailed("That value is too long.")
    return text


def list_definitions(company: str, applies_to: str | None = None) -> list[dict]:
    extra = {"applies_to": applies_to} if applies_to else None
    return service.config_list(company, "Conv Attribute Definition",
                               ["name", "applies_to", "key", "label", "data_type", "options", "show_in_prechat",
                                "required_in_prechat"], extra, order_by="key asc")


def save_definition(company: str, actor: str, data: dict, name: str | None = None) -> str:
    key = str(data.get("key") or "").strip()
    if not _KEY.match(key):
        raise ValidationFailed("The key can use lowercase letters, numbers and _ (start with a letter, up to 32).")
    if data.get("data_type") not in DATA_TYPES or data.get("applies_to") not in ("Contact", "Conversation"):
        raise ValidationFailed("Choose where it applies and what kind of value it holds.")
    if data["data_type"] == "List" and not str(data.get("options") or "").strip():
        raise ValidationFailed("Add the choices, one per line.")
    service.authorize(company, actor, "manage_config")
    import frappe

    service._company_lock(company)
    clash = frappe.get_all("Conv Attribute Definition", filters={"company": company, "key": key,
                                                                 "applies_to": data["applies_to"]}, pluck="name")
    if any(c != name for c in clash):
        raise ValidationFailed("That key is already used.")
    values = {"applies_to": data["applies_to"], "key": key, "label": " ".join(str(data.get("label") or key).split())[:60],
              "data_type": data["data_type"], "options": str(data.get("options") or "")[:1000],
              "show_in_prechat": 1 if data.get("show_in_prechat") else 0,
              "required_in_prechat": 1 if data.get("required_in_prechat") else 0}
    return service.config_save(company, actor, "Conv Attribute Definition", values, tuple(values), name)


def delete_definition(company: str, actor: str, name: str) -> None:
    service.config_delete(company, actor, "Conv Attribute Definition", name)


def ensure_profile(company: str, prospect: str) -> str:
    import frappe

    service.own(company, "Sales Prospect", prospect)
    name = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect})
    if name:
        return name
    service._company_lock(company)
    name = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect})
    if name:
        return name
    return frappe.get_doc({"doctype": "Conv Contact Profile", "company": company, "prospect": prospect,
                           "attributes_json": "{}", "consent_state": "Unknown"}).insert(ignore_permissions=True).name


CONSENT_STATES = ("Given", "Withdrawn")
STOP_WORDS = frozenset({"stop", "unsubscribe", "stop all", "cancel subscription", "opt out", "optout"})


def is_stop_keyword(text: str | None) -> bool:
    """Pure: the whole message is a stop word (a sentence that merely contains one is not)."""
    return " ".join(str(text or "").lower().replace(".", " ").replace("!", " ").split()) in STOP_WORDS


def record_consent(company: str, prospect: str, state: str, version: str | None, actor: str | None) -> bool:
    """Save a contact's consent with the time and the wording version, and audit it (no contact details in the audit).

    ``Given`` never overwrites ``Withdrawn`` (only a person's explicit choice may, so ``actor`` must then be a person);
    returns whether anything changed."""
    import frappe

    if state not in CONSENT_STATES:
        raise ValidationFailed("Consent is either given or withdrawn.")
    profile = ensure_profile(company, prospect)
    current = frappe.db.get_value("Conv Contact Profile", profile, "consent_state")
    if current == state or (state == "Given" and current == "Withdrawn" and not service._is_person(actor)):
        return False
    values = {"consent_state": "Withdrawn"} if state == "Withdrawn" else {"consent_state": "Given"}
    values["consent_at"] = service.to_site(service.utcnow())
    if version:
        values["consent_text_version"] = str(version)[:64]
    frappe.db.set_value("Conv Contact Profile", profile, values)
    service.audit(company, None, "consent_given" if state == "Given" else "consent_withdrawn", actor,
                  service.actor_type_of(actor), {"profile": profile, "version": values.get("consent_text_version")})
    return True


def set_consent(company: str, actor: str, prospect: str, state: str) -> bool:
    """A person records what the contact told them: "Withdrawn" (asked us not to contact them) at any time, or "Given"
    only while the contact has not withdrawn (a withdrawn contact must agree again themselves, in the chat)."""
    import frappe

    service.authorize(company, actor, "set_status")
    if state not in CONSENT_STATES:
        raise ValidationFailed("Choose agreed or asked not to be contacted.")
    service.own(company, "Sales Prospect", prospect)
    profile = ensure_profile(company, prospect)
    if state == "Given" and frappe.db.get_value("Conv Contact Profile", profile, "consent_state") == "Withdrawn":
        raise ValidationFailed("This contact asked us to stop. They need to agree again themselves.")
    return record_consent(company, prospect, state, None, actor)


def _folded_profile(keep: dict, drop: dict) -> dict:
    """Pure: the profile fields a merged person ends with. Anything that limits contact wins (asked to stop, blocked);
    details the kept person lacks are filled from the other."""
    def load(raw):
        try:
            data = json.loads(raw or "{}")
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    attrs = {**load(drop.get("attributes_json")), **load(keep.get("attributes_json"))}
    values = {"attributes_json": json.dumps(attrs, sort_keys=True)}
    if "Withdrawn" in (keep.get("consent_state"), drop.get("consent_state")):
        values["consent_state"] = "Withdrawn"
    elif keep.get("consent_state") in (None, "", "Unknown") and drop.get("consent_state") == "Given":
        values["consent_state"] = "Given"
    if drop.get("blocked") and not keep.get("blocked"):
        values["blocked"] = 1
        values["block_reason"] = drop.get("block_reason")
    if not keep.get("preferred_language") and drop.get("preferred_language"):
        values["preferred_language"] = drop.get("preferred_language")
    return values


def merge_contacts(company: str, actor: str, prospect: str, into: str) -> dict:
    """Join one person (``prospect``, the duplicate) into another (``into``, the one kept): their conversations, messages,
    notes and surveys move over, and nothing is deleted. A person who asked us to stop, or was blocked, stays that way."""
    import frappe

    from reckon_sales_agent import crm_sync

    service.authorize(company, actor, "erase_contact")
    service.own(company, "Sales Prospect", prospect)
    service.own(company, "Sales Prospect", into)
    if prospect == into:
        raise ValidationFailed("Choose a different person to merge with.")
    fields = ["name", "attributes_json", "consent_state", "blocked", "block_reason", "preferred_language"]
    mine = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect}, fields, as_dict=True)
    kept = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": into}, fields, as_dict=True)
    try:
        log = crm_sync.merge_prospects(frappe._dict(name=prospect), into)
    except frappe.ValidationError as exc:
        raise ValidationFailed(str(exc)) from exc
    if mine and kept:  # both had a profile: one person must end with one
        frappe.db.set_value("Conv Contact Profile", kept.name, _folded_profile(kept, mine))
        frappe.delete_doc("Conv Contact Profile", mine.name, force=True, ignore_permissions=True)
    service.audit(company, None, "contacts_merged", actor, service.actor_type_of(actor), {"into": into, "from": prospect})
    return {"into": into, "moved": {k: len(v) for k, v in (log.get("moved") or {}).items()}}


def get_attributes(company: str, prospect: str) -> dict:
    import frappe

    raw = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect}, "attributes_json")
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def set_contact_attributes(company: str, actor: str, prospect: str, values: dict) -> dict:
    import frappe

    service.authorize(company, actor, "label")
    defs = {d["key"]: d for d in list_definitions(company, "Contact")}
    if not isinstance(values, dict) or len(values) > 20:
        raise ValidationFailed("Too many values at once.")
    unknown = set(values) - set(defs)
    if unknown:
        raise ValidationFailed("One of these attributes is not defined for your Company.")
    profile = ensure_profile(company, prospect)
    current = get_attributes(company, prospect)
    for key, value in values.items():
        current[key] = validate_value(defs[key]["data_type"], value, defs[key]["options"])
    if len(current) > MAX_ATTRIBUTES:
        raise ValidationFailed("A contact can hold up to 50 attributes.")
    frappe.db.set_value("Conv Contact Profile", profile, "attributes_json", json.dumps(current, sort_keys=True))
    service.audit(company, None, "contact_attributes_set", actor, service.actor_type_of(actor),
                  {"prospect": prospect, "keys": sorted(values)})
    return current


def set_conversation_attribute(company: str, conversation: str, key: str, value: str) -> None:
    """Rule action: store a value on the conversation's contact (only for a key the Company defined)."""
    import frappe

    conv = service.own(company, "Sales Conversation", conversation, ["prospect"])
    if not conv.prospect:
        return
    defs = {d["key"]: d for d in list_definitions(company)}
    if key not in defs:
        raise ValidationFailed("That attribute is not defined.")
    profile = ensure_profile(company, conv.prospect)
    current = get_attributes(company, conv.prospect)
    current[key] = validate_value(defs[key]["data_type"], value, defs[key]["options"])
    frappe.db.set_value("Conv Contact Profile", profile, "attributes_json", json.dumps(current, sort_keys=True))


def set_blocked(company: str, actor: str, prospect: str, blocked: bool, reason: str | None = None) -> None:
    import frappe

    service.authorize(company, actor, "set_status")
    profile = ensure_profile(company, prospect)
    frappe.db.set_value("Conv Contact Profile", profile, {"blocked": 1 if blocked else 0,
                                                          "block_reason": (reason or "")[:200] if blocked else None})
    service.audit(company, None, "contact_blocked" if blocked else "contact_unblocked", actor,
                  service.actor_type_of(actor), {"prospect": prospect})


def add_contact_note(company: str, actor: str, prospect: str, note: str) -> str:
    import frappe

    from reckon_sales_agent.conversations import messages

    service.authorize(company, actor, "note")
    service.own(company, "Sales Prospect", prospect)
    text = messages.clean_text(note, 3000)
    if not text:
        raise ValidationFailed("Write the note first.")
    return frappe.get_doc({"doctype": "Conv Contact Note", "company": company, "prospect": prospect, "note": text,
                           "author": actor}).insert(ignore_permissions=True).name


def contact_panel(company: str, ctx, conversation: str) -> dict:
    """What the right-hand pane shows: attributes, notes (staff only), earlier conversations, consent, CRM link."""
    import frappe

    from reckon_sales_agent.conversations import permissions

    permissions.assert_can(ctx, "view", conversation)
    conv = service.own(company, "Sales Conversation", conversation, ["prospect"])
    prospect = conv.prospect
    row = frappe.db.get_value("Sales Prospect", prospect, ["business_name", "email", "phone", "crm_lead"], as_dict=True) \
        if prospect else None
    profile = frappe.db.get_value("Conv Contact Profile", {"company": company, "prospect": prospect},
                                  ["consent_state", "consent_at", "blocked", "preferred_language"], as_dict=True) \
        if prospect else None
    notes = []
    if prospect and ctx.role != "viewer":
        notes = [{"note": n.note, "author": n.author, "at": service.iso(n.creation)} for n in frappe.get_all(
            "Conv Contact Note", filters={"company": company, "prospect": prospect}, fields=["note", "author", "creation"],
            order_by="creation desc", limit=50)]
    groups = permissions.groups_for(ctx)
    previous = []
    for group in groups:  # earlier conversations, but only those this person may see
        for r in frappe.get_all("Sales Conversation", filters=group + [["prospect", "=", prospect],
                                                                          ["name", "!=", conversation]],
                                fields=["name", "display_id", "status", "last_activity_at"], limit=20):
            previous.append({"id": r.name, "number": r.display_id, "status": r.status,
                             "last_activity_at": service.iso(r.last_activity_at)})
    previous.sort(key=lambda x: x["last_activity_at"] or "", reverse=True)
    return {"contact": {"id": prospect, "name": row.business_name if row else None, "email": row.email if row else None,
                        "phone": row.phone if row else None, "crm_lead": row.crm_lead if row else None},
            "attributes": get_attributes(company, prospect) if prospect else {}, "notes": notes,
            "previous": previous[:20],
            "consent": {"state": profile.consent_state if profile else "Unknown",
                        "at": service.iso(profile.consent_at) if profile else None},
            "blocked": bool(profile.blocked) if profile else False}
