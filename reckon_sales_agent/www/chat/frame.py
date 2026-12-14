"""The website chat widget frame: /chat/<public_key>/frame is loaded in an iframe by public/js/rsa_widget.js.

The page identifies a Company only through its public key. An unknown, switched-off or origin-less key gets the same
"not found" as any other missing page. The browser enforces the allowed-websites list through the
``Content-Security-Policy: frame-ancestors`` header set here."""

import json

import frappe

from reckon_sales_agent.conversations.widget import config as widget_config
from reckon_sales_agent.conversations.widget import session as sessions

no_cache = 1
sitemap = 0

API = "/api/method/reckon_sales_agent.api_v1_conversations_public."


def security_headers(allowed: str | None) -> dict:
    return {
        "Content-Security-Policy": f"frame-ancestors {sessions.frame_ancestors(allowed)}",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-store",
    }


def get_context(context):
    key = str(frappe.form_dict.get("public_key") or "")[:40]
    found = widget_config.load_by_key(key)
    if not found:
        raise frappe.DoesNotExistError
    cfg, inbox = found
    headers = security_headers(cfg.get("allowed_origins"))
    # Both are set because the site's page renderer reads one or the other depending on the Frappe version.
    context.headers = headers
    try:
        for name, value in headers.items():
            frappe.local.response_headers.set(name, value)
    except Exception:  # noqa: BLE001 - a missing header object must not break the page
        pass
    context.no_header = 1
    context.no_breadcrumbs = 1
    context.no_sidebar = 1
    context.show_sidebar = 0
    context.title = "Chat"
    context.boot = json.dumps({
        "key": key,
        "api": API,
        "parents": sessions.allowed_list(cfg.get("allowed_origins")),
    })
    return context
