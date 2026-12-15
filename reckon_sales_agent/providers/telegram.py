"""The one place that calls the Telegram Bot API (fixed host api.telegram.org). Owner: CA3. No Frappe import.

The bot token is part of Telegram's address by design, so no error text from the HTTP library (it would contain the
address) is ever passed on: failures are plain sentences. 429 carries Telegram's ``retry_after``; 401/403/4xx are permanent.
"""

from __future__ import annotations

import re

HOST = "https://api.telegram.org"
_TOKEN = re.compile(r"\d{5,12}:[A-Za-z0-9_\-]{30,60}")
_METHOD = re.compile(r"[A-Za-z]{3,30}")


class TelegramUnavailable(Exception):
    def __init__(self, message: str, retryable: bool = True, retry_after: int = 0):
        super().__init__(message)
        self.retryable, self.retry_after = retryable, retry_after


def valid_token(token: str) -> bool:
    return bool(_TOKEN.fullmatch(token or ""))


def call(token: str, method: str, payload: dict) -> dict:
    import requests

    if not valid_token(token) or not _METHOD.fullmatch(method or ""):
        raise TelegramUnavailable("The Telegram bot token does not look right.", retryable=False)
    try:
        response = requests.post(f"{HOST}/bot{token}/{method}", json=payload, timeout=20, allow_redirects=False)
    except requests.RequestException:
        raise TelegramUnavailable("Telegram could not be reached. We will try again.") from None
    try:
        body = response.json()
    except ValueError:
        body = {}
    body = body if isinstance(body, dict) else {}
    if response.status_code == 200 and body.get("ok"):
        return body.get("result") or {}
    if response.status_code == 429:
        retry = int((body.get("parameters") or {}).get("retry_after") or 30)
        raise TelegramUnavailable("Telegram asked us to slow down. We will try again shortly.", retry_after=min(retry, 3600))
    if response.status_code in (401, 404):
        raise TelegramUnavailable("Telegram did not accept the bot token. Paste it again from BotFather.", retryable=False)
    if response.status_code == 403:
        raise TelegramUnavailable("This customer has blocked or left the bot, so Telegram will not deliver the reply.",
                                  retryable=False)
    if 400 <= response.status_code < 500:
        raise TelegramUnavailable("Telegram refused this message.", retryable=False)
    raise TelegramUnavailable("Telegram had a problem. We will try again.")


def send(token: str, chat_id: str, text: str) -> str:
    """A text reply through the Company's bot. Returns an id made from Telegram's message id."""
    result = call(token, "sendMessage", {"chat_id": int(chat_id), "text": text[:4000], "disable_web_page_preview": True})
    return f"telegram:{chat_id}:{result.get('message_id') or ''}"
