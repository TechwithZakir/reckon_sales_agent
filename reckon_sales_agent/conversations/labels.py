"""Conversation labels: the Company's master list and how deleting one cleans the conversations. Owner: CA1."""

from __future__ import annotations

from reckon_sales_agent.contracts.errors import ValidationFailed
from reckon_sales_agent.conversations import service

COLOURS = ("grey", "red", "orange", "amber", "green", "teal", "blue", "indigo", "purple", "pink")


def clean(data: dict) -> dict:
    title = " ".join(str(data.get("title") or "").split())
    if not title or len(title) > 40 or "," in title:
        raise ValidationFailed("Give the label a short name without commas (up to 40 characters).")
    colour = data.get("colour") or "grey"
    if colour not in COLOURS:
        raise ValidationFailed("Choose a colour from the list.")
    return {"title": title, "colour": colour, "description": str(data.get("description") or "")[:300],
            "show_on_sidebar": 1 if data.get("show_on_sidebar") else 0}


def list_labels(company: str) -> list[dict]:
    return service.config_list(company, "Conv Label", ["name", "title", "colour", "description", "show_on_sidebar"],
                               order_by="title asc")


def save_label(company: str, actor: str, data: dict, name: str | None = None) -> str:
    values = clean(data)
    service.authorize(company, actor, "manage_config")
    service.unique_title(company, "Conv Label", "title", values["title"], name)
    return service.config_save(company, actor, "Conv Label", values, tuple(values), name)


def delete_label(company: str, actor: str, name: str) -> None:
    import frappe

    service.authorize(company, actor, "manage_config")
    service.own(company, "Conv Label", name)
    conversations = set()
    for row in frappe.get_all("Conv Conversation Label", filters={"company": company, "label": name},
                              fields=["name", "conversation"], limit=100000):
        conversations.add(row.conversation)
        frappe.delete_doc("Conv Conversation Label", row.name, force=True, ignore_permissions=True)
    service.config_delete(company, actor, "Conv Label", name)
    for conversation in conversations:
        frappe.db.set_value("Sales Conversation", conversation, "labels_text",
                            ", ".join(service._label_titles(company, conversation)), update_modified=False)
