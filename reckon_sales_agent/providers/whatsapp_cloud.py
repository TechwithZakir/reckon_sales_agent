"""WhatsApp Cloud API calls made with ONE Company's own token and phone number (ES3). Owner: CA1. No Frappe import.

The business token is the customer's own (Embedded Signup). It is sent in the ``Authorization`` header only, never in the
address, a log or an error. A failure is a ``SignupError`` (CA3's provider module) with a plain sentence, a ``kind`` and the
Meta error code only; ``kind == "token"`` (Graph 190 or 0, HTTP 401) means the connection must be made again, and the
caller must never retry it in a loop. Tests pass a fake transport; the host is fixed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from reckon_sales_agent.providers.whatsapp_signup import (
    HOST,
    VERSION,
    SignupError,
    Transport,
    default_transport,
    explain,
    valid_id,
)
from reckon_sales_agent.providers.whatsapp_templates import WhatsAppTemplate, count_params

VERSION_OK = re.compile(r"^v\d{2}\.\d$")
TEMPLATE_PAGE = 100
MAX_PAGES = 20


def graph_version(configured: object = None) -> str:
    """The Graph version from configuration (site config ``whatsapp_graph_version``), else the default of the signup module."""
    text = str(configured or "").strip()
    return text if VERSION_OK.match(text) else VERSION


def digits(phone: str) -> str:
    return "".join(c for c in str(phone or "") if c.isdigit())


def text_payload(to: str, body: str) -> dict:
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": digits(to), "type": "text",
            "text": {"preview_url": False, "body": str(body)[:4000]}}


def template_payload(to: str, name: str, language: str, params: tuple[str, ...] = ()) -> dict:
    template: dict = {"name": name, "language": {"code": language or "en"}}
    if params:
        template["components"] = [{"type": "body", "parameters": [{"type": "text", "text": str(p)[:1024]} for p in params]}]
    return {"messaging_product": "whatsapp", "to": digits(to), "type": "template", "template": template}


def body_of(components) -> str:
    for part in components if isinstance(components, list) else []:
        if isinstance(part, dict) and str(part.get("type")).upper() == "BODY":
            return str(part.get("text") or "")
    return ""


@dataclass(frozen=True)
class CloudResult:
    message_id: str | None


class WhatsAppCloud:
    def __init__(self, transport: Transport | None = None, version: str | None = None):
        self._send = transport or default_transport
        self._base = f"{HOST}/{graph_version(version)}"

    def _call(self, method: str, path: str, token: str, params: dict | None = None, json: dict | None = None) -> dict:
        if not token:
            raise SignupError("Meta no longer accepts this connection. Connect WhatsApp again.", "token", 190)
        status, body = self._send(method, f"{self._base}/{path}", {"params": params, "json": json,
                                                                   "headers": {"Authorization": f"Bearer {token}"}})
        if status >= 400 or (isinstance(body.get("error"), dict) and body["error"]):
            raise explain(status, body)
        return body

    def _message(self, token: str, phone_number_id: str, payload: dict) -> CloudResult:
        if not valid_id(phone_number_id) or not payload.get("to"):
            raise SignupError("The number to write to or from is not valid.", "bad_request")
        body = self._call("POST", f"{phone_number_id}/messages", token, json=payload)
        sent = body.get("messages")
        first = sent[0] if isinstance(sent, list) and sent and isinstance(sent[0], dict) else {}
        return CloudResult(str(first.get("id")) if first.get("id") else None)

    def send_text(self, token: str, phone_number_id: str, to: str, body: str) -> CloudResult:
        return self._message(token, phone_number_id, text_payload(to, body))

    def send_template(self, token: str, phone_number_id: str, to: str, name: str, language: str,
                      params: tuple[str, ...] = ()) -> CloudResult:
        return self._message(token, phone_number_id, template_payload(to, name, language, params))

    def approved_templates(self, token: str, waba_id: str) -> list[WhatsAppTemplate]:
        """Every APPROVED template of this WABA (all pages, capped)."""
        if not valid_id(waba_id):
            raise SignupError("The WhatsApp account is not valid.", "bad_request")
        out: list[WhatsAppTemplate] = []
        after = None
        for _page in range(MAX_PAGES):
            params = {"fields": "name,status,category,language,components", "status": "APPROVED", "limit": TEMPLATE_PAGE}
            if after:
                params["after"] = after
            body = self._call("GET", f"{waba_id}/message_templates", token, params=params)
            for row in body.get("data") if isinstance(body.get("data"), list) else []:
                if not isinstance(row, dict) or str(row.get("status") or "").upper() != "APPROVED" or not row.get("name"):
                    continue
                text = body_of(row.get("components"))
                out.append(WhatsAppTemplate(str(row["name"]), str(row.get("language") or "en"),
                                            str(row.get("category") or "").title(), text, count_params(text)))
            cursors = (body.get("paging") or {}).get("cursors") if isinstance(body.get("paging"), dict) else None
            after = cursors.get("after") if isinstance(cursors, dict) and (body.get("paging") or {}).get("next") else None
            if not after:
                break
        return sorted(out, key=lambda t: (t.name, t.language))
