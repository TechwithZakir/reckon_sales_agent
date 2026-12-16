"""Data protection API (sprint DP1): the Company's policy, a prospect's classification and outreach check, erasure
requests and the log of erasures.

The Company always comes from the logged-in user's tenant (``current_company``); no argument accepts one. Reading is
open to Sales Agent roles; saving the policy and erasing need an approver role (admin, manager). Responses hold
plain-language text and masked values only.
"""

from __future__ import annotations

import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from reckon_sales_agent.constants import APPROVER_ROLES
from reckon_sales_agent.dataprotection import person, service
from reckon_sales_agent.dataprotection.policy import NOTICE_BN, NOTICE_EN
from reckon_sales_agent.tenant import current_company

VIEW_ROLES = frozenset({"Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User",
                        "Reckon Vendor Superuser", "System Manager"})


def _require_viewer() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & VIEW_ROLES):
        frappe.throw(_("You do not have access to data protection."), frappe.PermissionError)


def _require_approver() -> None:
    if frappe.session.user != "Administrator" and not (set(frappe.get_roles()) & APPROVER_ROLES):
        frappe.throw(_("Only Sales Agent admins and managers can do this."), frappe.PermissionError)


@frappe.whitelist(methods=["GET"])
def get_policy() -> dict:
    _require_viewer()
    company = current_company()
    return {"policy": service.load_policy(company).to_dict(),
            "defaults": {"notice_en": NOTICE_EN, "notice_bn": NOTICE_BN},
            "can_edit": bool(frappe.session.user == "Administrator" or set(frappe.get_roles()) & APPROVER_ROLES)}


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def save_policy(policy=None) -> dict:
    _require_approver()
    company = current_company()
    data = json.loads(policy) if isinstance(policy, str) else (policy or {})
    if not isinstance(data, dict):
        frappe.throw(_("The policy is not valid."))
    return {"policy": service.save_policy(company, data).to_dict()}


@frappe.whitelist(methods=["GET"])
def get_classification(prospect: str) -> dict:
    _require_viewer()
    return service.classify_prospect(current_company(), str(prospect))


@frappe.whitelist(methods=["GET"])
def get_outreach_check(prospect: str, notice_ready=0) -> dict:
    _require_viewer()
    return service.check_outreach(current_company(), str(prospect), notice_ready=bool(int(notice_ready or 0)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def erase_prospect(prospect: str, reason: str = "", full=0, confirm: str = "") -> dict:
    """Erases a prospect's personal data. ``confirm`` must repeat the prospect id so a stray click cannot do it."""
    _require_approver()
    company = current_company()
    if str(confirm).strip() != str(prospect).strip():
        frappe.throw(_("Type the prospect ID to confirm the erasure."))
    result = service.erase_prospect(company, str(prospect), reason=(reason or _("Requested by the person"))[:140],
                                    full=bool(int(full or 0)), requested_by=frappe.session.user)
    frappe.db.commit()
    return result


@frappe.whitelist(methods=["GET"])
def get_person_erasure_preview(email: str = "", phone: str = "", prospect: str = "") -> dict:
    """Step 1 of deleting a person's data: how many records would go. Counts only, nothing personal."""
    _require_approver()
    company = current_company()
    try:
        return service.preview_person_erasure(company, prospect=prospect, email=email, phone=phone)
    except ValueError:
        frappe.throw(_("Give an email address, a phone number or a prospect ID."))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60)
def erase_person(email: str = "", phone: str = "", prospect: str = "", reason: str = "requested", full=0,
                 confirm: str = "") -> dict:
    """Step 2: deletes one person's data in the caller's Company. ``confirm`` must be the word ERASE."""
    _require_approver()
    company = current_company()
    if not person.confirmed(confirm):
        frappe.throw(_("Type {0} to confirm.").format(person.CONFIRM_WORD))
    try:
        result = service.erase_person(company, prospect=prospect, email=email, phone=phone, reason=reason,
                                      full=bool(int(full or 0)), requested_by=frappe.session.user)
    except ValueError:
        frappe.throw(_("Give an email address, a phone number or a prospect ID."))
    frappe.db.commit()
    return result


@frappe.whitelist(methods=["GET"])
def get_consent_wording() -> dict:
    """Plain-language texts for the places that record where a person's details came from. Not legal advice."""
    _require_viewer()
    current_company()  # the wording is the same for everyone, but only a user with a Company may read it
    return {
        "consent_source": _("Where did this person agree to hear from us? For example: filled in our website form, "
                            "replied YES to our message, or told us in the shop."),
        "consent_date": _("The day they agreed."),
        "import_statement": _("I confirm these people shared their contact details with us, or have a real business "
                              "reason to hear from us, and they can ask us to stop at any time."),
        "extension": _("Save only details that the business shows publicly for business contact."),
        "review_queue": _("Check where this contact came from before you approve a first message."),
        "disclaimer": _("These are your own rules, not legal advice. Ask your lawyer to check them."),
    }


@frappe.whitelist(methods=["GET"])
def get_erasure_log() -> list[dict]:
    _require_viewer()
    return service.erasure_log(current_company())
