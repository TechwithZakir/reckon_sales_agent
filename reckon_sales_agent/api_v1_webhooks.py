"""Inbound provider webhooks (design 14.2): thin, safe receivers that map a callback to a job and enqueue.

Addresses (guests may call them; the signature is the only credential):
  /api/method/reckon_sales_agent.api_v1_webhooks.media_event   image provider job events
  /api/method/reckon_sales_agent.api_v1_webhooks.video_event   video and voice provider job events
  /api/method/reckon_sales_agent.api_v1_webhooks.canva_event   Canva notifications (acknowledged only)

Order for every request: size limit, provider switched on (a secret is configured), signature and timestamp
(``webhooks.verify``), replay protection, JSON shape, job lookup and Company mapping, idempotency on ``event_id``,
enqueue, answer 2xx quickly. The worker (``process_event``) re-checks that the job still belongs to the Company.

Secrets are site config values, never DocType fields and never in the code: ``rsa_webhook_secret_media``,
``rsa_webhook_secret_video``, ``rsa_webhook_secret_canva``; ``<name>_previous`` is accepted during a rotation.
Nothing secret is logged: only the provider, a short reason code and a shortened event id.
"""

from __future__ import annotations

import frappe
from frappe.rate_limiter import rate_limit

from reckon_sales_agent import job_guard
from reckon_sales_agent.webhooks import verify as wv

SIGNATURE_HEADER = "Reckon-Webhook-Signature"
EVENT_TTL_SECONDS = 7 * 24 * 3600
PROVIDERS = {
    # provider -> (job DocType, what the worker does with it)
    "media": ("Media Generation Job", "media"),
    "video": ("Video Generation Job", "video"),
    "canva": ("Canva Design", "ack"),
}


# --------------------------------------------------------------------------- seams (replaced in tests)


def _raw_body() -> bytes:
    """The raw bytes, read with a hard cap so a huge body is never held in memory."""
    stream = frappe.request.stream
    return stream.read(wv.DEFAULT_MAX_BYTES + 1) if stream is not None else b""


def _declared_length() -> int | None:
    value = frappe.request.headers.get("Content-Length")
    return int(value) if value and str(value).isdigit() else None


def _signature_header() -> str | None:
    return frappe.request.headers.get(SIGNATURE_HEADER)


def _secrets(provider: str) -> list[str]:
    key = f"rsa_webhook_secret_{provider}"
    return [str(frappe.conf.get(k) or "") for k in (key, key + "_previous")]


class _CacheStore:
    """Atomic set-if-absent in the shared cache (Redis), namespaced by site."""

    def first_time(self, key: str, ttl_seconds: int) -> bool:
        return bool(frappe.cache.set(f"{frappe.local.site}|{key}", 1, nx=True, ex=ttl_seconds))

    def forget(self, key: str) -> None:
        frappe.cache.delete(f"{frappe.local.site}|{key}")


def _store() -> _CacheStore:
    return _CacheStore()


def _find_company(doctype: str, name: str) -> str | None:
    row = frappe.db.get_value(doctype, name, ["company"], as_dict=True)
    return (row or {}).get("company") if row else None


def _enqueue(provider: str, record: str, event_type: str, event_id: str, company: str) -> None:
    # The caller is Guest (the signature is its only credential). The Company was found on the server from the job record;
    # the job is queued as the system user with that Company, and the worker re-checks ownership (``process_event``).
    job_guard.enqueue_for_company("reckon_sales_agent.api_v1_webhooks.process_event", company, queue="short",
                                  enqueue_after_commit=True, job_id=f"rsa-wh-{provider}-{event_id}", deduplicate=True,
                                  provider=provider, record=record, event_type=event_type, event_id=event_id)


def _log(provider: str, code: str, event_id: str = "") -> None:
    """Short, secret-free line. Never the header, the body or the secret."""
    frappe.logger("rsa_webhooks").info("webhook %s %s %s", provider, code, event_id[:24])


# --------------------------------------------------------------------------- the receiver


def _respond(status: int, payload: dict) -> dict:
    frappe.local.response["http_status_code"] = status
    return payload


def receive(provider: str) -> dict:
    """Handle one callback. Always returns a small JSON object; the status is set on the response."""
    if provider not in PROVIDERS:
        return _respond(404, {"status": "unknown"})
    doctype, _kind = PROVIDERS[provider]
    try:
        wv.check_size(_declared_length(), None)
        body = _raw_body()
        wv.check_size(None, body)
        store = _store()
        wv.verify(_secrets(provider), _signature_header(), body, replay=store, scope=provider)
        event = wv.parse_envelope(body)
        company = _find_company(doctype, event.job_id)
        if not company:
            _log(provider, "unknown_job", event.event_id)
            return _respond(200, {"status": "ignored"})  # nothing to retry: the job is not ours (or not saved yet)
        if event.tenant_id and event.tenant_id != company:
            _log(provider, "company_mismatch", event.event_id)
            return _respond(200, {"status": "ignored"})
        if not store.first_time(f"rsa_wh_event:{provider}:{event.event_id}", EVENT_TTL_SECONDS):
            return _respond(200, {"status": "duplicate"})
        try:
            _enqueue(provider, event.job_id, event.type, event.event_id, company)
        except Exception:
            store.forget(f"rsa_wh_event:{provider}:{event.event_id}")  # let the sender retry
            _log(provider, "enqueue_failed", event.event_id)
            return _respond(503, {"status": "try_again"})
        _log(provider, "accepted", event.event_id)
        return _respond(200, {"status": "accepted"})
    except wv.WebhookRejected as exc:
        _log(provider, exc.code)
        return _respond(exc.status, {"status": "rejected", "reason": exc.public_reason})
    except Exception:  # noqa: BLE001 - a webhook answer never carries an internal error
        _log(provider, "error")
        return _respond(500, {"status": "error"})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=600, seconds=60)
def media_event() -> dict:
    return receive("media")


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=600, seconds=60)
def video_event() -> dict:
    return receive("video")


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=300, seconds=60)
def canva_event() -> dict:
    return receive("canva")


# --------------------------------------------------------------------------- the worker


def process_event(provider: str, record: str, event_type: str, event_id: str, company: str) -> str:
    """RQ job. Re-checks that the job still belongs to the Company, then hands the event to the owning service.

    A service takes part by offering ``handle_provider_event(company, job_id, event_type, event_id)``; without it the
    event is only recorded (providers that finish synchronously do not need a callback).
    """
    try:
        job_guard.worker_guard(company)
    except job_guard.JobRefused as exc:
        return f"refused: {exc}"
    doctype, kind = PROVIDERS[provider]
    if _find_company(doctype, record) != company:
        return "ignored"
    if kind == "ack":
        return "acknowledged"
    if kind == "media":
        from reckon_sales_agent.media.service import build_media_service as build
    else:
        from reckon_sales_agent.media.video.service import build_video_service as build
    handler = getattr(build(), "handle_provider_event", None)
    if handler is None:
        return "recorded"
    handler(company, record, event_type, event_id)
    return "handled"
