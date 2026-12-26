"""Background job: put a customer's voice note into words, then let the assistant answer it.

The audio is read into memory, transcribed and dropped; nothing is stored here. If anything fails, or speech-to-text is off,
the message stays "[sent audio]" and the assistant answers that as before (it asks the customer to type)."""

from __future__ import annotations

import time
from urllib.parse import urlsplit

MAX_BYTES = 10 * 1024 * 1024          # several minutes of voice; longer files are not voice notes
META_HOSTS = ("fbcdn.net", "fbsbx.com", "cdninstagram.com", "facebook.com")


def meta_audio_url(url: str) -> bool:
    """Pure: an https address on Meta's own file servers. Anything else is never fetched."""
    try:
        parts = urlsplit(str(url or ""))
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in META_HOSTS)


def file_name(data: bytes) -> str:
    """Pure: speech-to-text services pick the decoder from the extension."""
    if data.startswith(b"OggS"):
        return "voice.ogg"
    if data[4:8] == b"ftyp":
        return "voice.mp4"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "voice.webm"
    if data.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        return "voice.mp3"
    return "voice.wav"


def _download(url: str) -> bytes:
    import requests

    from reckon_sales_agent.research.url_safety import validate_url

    if not meta_audio_url(url):
        return b""
    validate_url(url)  # also refuses a name that resolves to a private address
    response = requests.get(url, timeout=30, stream=True, allow_redirects=False)
    response.raise_for_status()
    data = b""
    for chunk in response.iter_content(65536):
        data += chunk
        if len(data) > MAX_BYTES:
            return b""
    return data


def _whatsapp_file(name: str) -> bytes:
    """The file the WhatsApp app saved. It may be attached a moment after the message record, so wait briefly."""
    import frappe

    url = None
    for _ in range(5):
        url = frappe.db.get_value("WhatsApp Message", name, "attach")
        if url:
            break
        time.sleep(2)
        frappe.db.commit()  # see what the webhook has saved since
    if not url:
        return b""
    data = frappe.get_doc("File", {"file_url": url}).get_content()
    return data if isinstance(data, bytes) and len(data) <= MAX_BYTES else b""


def hear(company: str, conversation: str, message: str, audio: dict) -> None:
    import frappe

    from reckon_sales_agent import job_guard, usage
    from reckon_sales_agent.agents import voice
    from reckon_sales_agent.conversations import messages, service

    try:
        job_guard.require_company_context(company, getattr(frappe.session, "user", None))
    except job_guard.JobRefused:
        return
    service.own(company, "Sales Conversation", conversation)
    where = {"name": message, "company": company, "conversation": conversation, "message_type": "Incoming"}
    if not frappe.db.exists("Sales Chat Message", where):
        return
    try:
        usage.assert_entitled(company)
        data = _whatsapp_file(audio["wa_message"]) if audio.get("wa_message") else _download(audio.get("url"))
        words = voice._transcribe(data, file_name(data))[:4000] if data else ""
        if words:
            frappe.db.set_value("Sales Chat Message", message, {"text": f"🎤 {words}", "body_text": f"🎤 {words}"})
            frappe.db.set_value("Sales Conversation", conversation, "last_message_preview", messages.preview_text(words))
    except Exception:  # noqa: BLE001 - the assistant still answers
        frappe.log_error(title="Voice note could not be read", message=f"conversation {conversation}")
    service.request_assistant(company, conversation, message)
