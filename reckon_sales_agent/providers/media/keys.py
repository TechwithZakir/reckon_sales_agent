"""Where a media provider key comes from: site config first, then the platform settings page. Pure and testable.

The owner enters the OpenAI key once on the platform settings page (Sales Agent Platform Settings, section "OpenAI",
field "OpenAI API key"). A key in the site config (``rsa_openai_api_key``) still wins, so a bench can override it.
The value is never logged or returned.
"""

from __future__ import annotations

from collections.abc import Callable

# site-config key -> field on Sales Agent Platform Settings
PLATFORM_FIELDS = {"rsa_openai_api_key": "openai_api_key"}


def make_conf_get(conf_get: Callable[[str], str], platform_password: Callable[[str], str]) -> Callable[[str], str]:
    def get(key: str) -> str:
        value = conf_get(key)
        if value:
            return str(value)
        field = PLATFORM_FIELDS.get(key)
        return str(platform_password(field) or "") if field else ""

    return get


def frappe_conf_get() -> Callable[[str], str]:
    import frappe

    def platform_password(field: str) -> str:
        try:
            return frappe.get_single("Sales Agent Platform Settings").get_password(field, raise_exception=False) or ""
        except Exception:  # noqa: BLE001 - a missing settings row means "not set"; never echo the error text
            return ""

    return make_conf_get(lambda key: str(frappe.conf.get(key) or ""), platform_password)
