"""Staff notifications (Notification Log plus the realtime hint). Owner: CA1.

Only people of the Company are notified, only as their own switches allow, and the subject is a fixed plain sentence:
never message text, names or contact data. Customers are never touched here. A failure never fails the change.
"""

from __future__ import annotations

KIND_PREF = {"assigned": "on_assigned", "mention": "on_mention", "new_message": "on_new_in_my_inbox",
             "sla_risk": "on_sla_risk", "sla_breach": "on_sla_risk", "handoff": None, "team": None}
KINDS = tuple(KIND_PREF)
# The alerts that can also be emailed, and the Company setting that switches each one.
EMAIL_SETTING = {"new_chat": "alert_email_new_chat", "handoff": "alert_email_handoff"}


def emails(event: str | None, settings: dict) -> bool:
    """Does the Company want this alert by email? On unless the owner switched it off. Pure."""
    field = EMAIL_SETTING.get(event or "")
    value = settings.get(field) if field else 0
    return bool(field) and (value is None or bool(int(value)))


def wants(kind: str, pref: dict | None) -> bool:
    """Does the person's setting allow this kind? No saved setting means yes; hand-offs and team messages always do."""
    field = KIND_PREF.get(kind)
    if field is None:
        return kind in KIND_PREF
    return True if pref is None else bool(pref.get(field, 1))


def notify(company: str, user: str, kind: str, conversation: str, subject: str, email: str | None = None) -> None:
    import frappe

    try:
        if kind not in KIND_PREF or not user:
            return
        if not frappe.db.exists("Tenant User Assignment", {"company": company, "user": user, "active": 1}):
            return
        if not frappe.db.get_value("Sales Conversation", {"name": conversation, "company": company}, "name"):
            return
        pref = frappe.db.get_value("Conv Notification Pref", {"company": company, "user": user},
                                   ["on_assigned", "on_mention", "on_new_in_my_inbox", "on_sla_risk"], as_dict=True)
        if not wants(kind, dict(pref) if pref else None):
            return
        frappe.get_doc({"doctype": "Notification Log", "for_user": user, "type": "Assignment" if kind == "assigned"
                        else "Alert", "from_user": "Administrator", "document_type": "Sales Conversation",
                        "document_name": conversation, "subject": str(subject)[:140],
                        "link": f"/desk/sales-inbox/{conversation}"  # a tap on the phone opens the chat
                        }).insert(ignore_permissions=True)
        if email:
            _email(company, user, conversation, str(subject)[:140], email)
    except Exception:
        frappe.log_error(title="Conversation notification failed", message=f"conversation {conversation}")


def _email(company: str, user: str, conversation: str, subject: str, event: str) -> None:
    """One short email with a link to the chat: never message text, names or contact data."""
    import frappe

    from reckon_sales_agent.usage import get_settings

    if not emails(event, get_settings(company)):
        return
    address = frappe.db.get_value("User", {"name": user, "enabled": 1}, "email")
    if not address:
        return
    url = frappe.utils.get_url(f"/desk/sales-inbox/{conversation}")
    frappe.sendmail(recipients=[address], subject=subject, delayed=True,
                    message=f'<p>{frappe.utils.escape_html(subject)}</p><p><a href="{url}">{frappe._("Open the chat")}</a></p>')
