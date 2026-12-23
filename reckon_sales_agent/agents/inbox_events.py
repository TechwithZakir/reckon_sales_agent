"""Live inbox: tell the Company's team the moment a conversation changes, so Conversations updates without a reload.

``notify_inbox`` publishes one realtime event per team member, and per platform staff member (Administrator, System
Manager, vendor superuser) whose working Company is that Company, because staff see that Company's conversations too.
The event carries no message text: each browser asks again, under its own permissions. The page refreshes the
affected lead, and keeps a slow poll only as a fallback if the live connection drops. A failed notification never
fails the change itself.
"""

from __future__ import annotations

EVENT = "rsa_inbox"
# Same as reckon_saas_platform.constants.TENANT_BYPASS_ROLES; read from there when the platform is installed.
STAFF_ROLES = frozenset({"Administrator", "System Manager", "Reckon Vendor Superuser"})


def _staff_roles() -> frozenset:
    try:
        from reckon_saas_platform.constants import TENANT_BYPASS_ROLES
    except ImportError:
        return STAFF_ROLES
    return frozenset(TENANT_BYPASS_ROLES)


def staff_for(company: str) -> list[str]:
    """Platform staff whose working Company (their Company default, as current_company() reads it) is ``company``."""
    import frappe

    users = set(frappe.get_all("Has Role", filters={"role": ("in", sorted(_staff_roles())), "parenttype": "User"},
                               pluck="parent", limit=500))
    users.add("Administrator")
    users.discard("Guest")
    enabled = set(frappe.get_all("User", filters={"name": ("in", sorted(users)), "enabled": 1}, pluck="name"))
    if frappe.db.exists("DocType", "Tenant User Assignment"):
        # A tenant login never counts as staff (the platform's own rule), so it is reached as a team member instead.
        enabled -= set(frappe.get_all("Tenant User Assignment", filters={"user": ("in", sorted(enabled)), "active": 1},
                                      pluck="user"))
    return sorted(u for u in enabled if frappe.defaults.get_user_default("Company", user=u) == company)


def recipients(company: str) -> list[str]:
    import frappe

    team = set()
    if frappe.db.exists("DocType", "Tenant User Assignment"):
        team = set(frappe.get_all("Tenant User Assignment", filters={"company": company, "active": 1},
                                  pluck="user", limit=500))
    try:
        team |= set(staff_for(company))
    except Exception:  # staff are a convenience on top of the team
        frappe.log_error(title="Sales Agent live inbox: staff lookup failed")
    return sorted(team)


def notify_inbox(company: str | None, prospect: str | None = None) -> None:
    import frappe

    if not company:
        return
    for user in recipients(company):
        try:
            frappe.publish_realtime(EVENT, {"company": company, "prospect": prospect}, user=user, after_commit=True)
        except Exception:  # realtime is a convenience: the change is already saved
            frappe.log_error(title="Sales Agent live inbox notification failed")
