"""One plain "this page does not exist" page for every public page of the app (CA4).

A visitor, or the owner, must never see "Server Error", a traceback or a file path, and the page must not reveal whether a
help center, form or link exists (private, archived, never created and mistyped all look the same). The page is built here,
as a short self-contained HTML string, so it is identical whether the site runs in developer mode or not and does not depend on
any portal data. Pure except for ``apply``, which writes into the Frappe page context.
"""

from __future__ import annotations

from html import escape

TEXT = {
    "en": ("This page does not exist", "The page may have moved, or the address may be wrong.", "Go to the main site"),
    "bn": ("এই পাতাটি নেই", "পাতাটি হয়তো সরিয়ে নেওয়া হয়েছে, অথবা ঠিকানাটি ভুল।", "মূল সাইটে যান"),
}
HOME = "/"
NO_LEAK_HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff",
                   "Referrer-Policy": "no-referrer"}


def plain_404_html(home: str = HOME) -> str:
    """The page body (English and Bangla together, so no language has to be guessed). No reason, no portal name, no id."""
    parts = []
    for lang in ("en", "bn"):
        title, help_text, back = TEXT[lang]
        parts.append(f'<section lang="{lang}"><h1>{escape(title)}</h1><p>{escape(help_text)}</p>'
                     f'<p><a href="{escape(home, quote=True)}">{escape(back)}</a></p></section>')
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow"><title>404</title>'
            '<style>body{font:16px/1.5 system-ui,sans-serif;margin:0;display:flex;min-height:100vh;align-items:center;justify-content:center;'
            'background:#f8fafc;color:#0f172a}main{max-width:520px;padding:24px}section{margin:0 0 28px}h1{font-size:22px;margin:0 0 8px}'
            'a{color:#2563eb}</style></head><body><main>' + "".join(parts) + "</main></body></html>")


def apply(context, home: str = HOME) -> None:
    """Turn the current page into the plain 404: status 404, never cached, never indexed. Does not raise."""
    import frappe

    frappe.local.response["http_status_code"] = 404
    context.http_status_code = 404
    context.not_found = 1
    context.plain_404 = plain_404_html(home)
    context.no_header = context.no_breadcrumbs = context.no_sidebar = 1
    context.show_sidebar = 0
    context.title = "404"
    context.headers = dict(NO_LEAK_HEADERS)
    try:
        for name, value in NO_LEAK_HEADERS.items():
            frappe.local.response_headers.set(name, value)
    except Exception:  # noqa: BLE001 - a missing header object must not break the page
        pass
