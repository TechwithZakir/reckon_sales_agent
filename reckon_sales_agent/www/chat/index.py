"""Full-page website chat: /chat/<public_key> shows the same chat as the widget, on its own page (a link to share)."""

import json

import frappe

from reckon_sales_agent.conversations.widget import config as widget_config

no_cache = 1
sitemap = 0

API = "/api/method/reckon_sales_agent.api_v1_conversations_public."


def get_context(context):
    key = str(frappe.form_dict.get("public_key") or "")[:40]
    found = widget_config.load_by_key(key)
    if not found:
        raise frappe.DoesNotExistError
    context.headers = {"Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                       "X-Frame-Options": "DENY"}
    context.no_header = 1
    context.no_breadcrumbs = 1
    context.no_sidebar = 1
    context.title = "Chat"
    context.boot = json.dumps({"key": key, "api": API, "parents": [], "page": True})
    return context
