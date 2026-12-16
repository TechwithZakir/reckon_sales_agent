"""One-click rating page: /rate/<token> from a "how did we do?" link. The token is a CSAT link token; the page only
shows a 1-5 choice and posts it. The token is removed from the address bar as soon as the page loads."""

import json

import frappe

no_cache = 1
sitemap = 0

API = "/api/method/reckon_sales_agent.api_v1_conversations_public."


def get_context(context):
    token = str(frappe.form_dict.get("token") or "")[:400]
    if not token:
        raise frappe.DoesNotExistError
    context.headers = {"Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                       "X-Frame-Options": "DENY"}
    context.no_header = 1
    context.no_breadcrumbs = 1
    context.no_sidebar = 1
    context.title = "Rate our help"
    from reckon_sales_agent.conversations import csat

    # An used, expired or unknown link says so at once, instead of showing a form that cannot be sent.
    context.boot = json.dumps({"api": API, "token": token, "closed": not csat.link_open_for_token(token)})
    return context
