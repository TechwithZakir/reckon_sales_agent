"""The one place social adapters make HTTP calls: fixed vendor hosts only, never a redirect, always a timeout.

An adapter never follows a URL that a vendor's answer contains. A failed call becomes a ``ChannelError`` with a plain
message; the response body is never copied into it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import requests

from reckon_sales_agent.providers.social.errors import failure, map_failure

MAX_BYTES = 4_000_000


@dataclass
class Reply:
    status: int
    data: object = field(default_factory=dict)
    headers: dict = field(default_factory=dict)


class Transport:
    def __init__(self, session=None, timeout: int = 30):
        self.session = session or requests.Session()
        self.timeout = timeout

    def send(self, method: str, url: str, *, headers=None, params=None, data=None, json=None, files=None) -> Reply:
        try:
            response = self.session.request(method, url, headers=headers, params=params, data=data, json=json,
                                            files=files, timeout=self.timeout, allow_redirects=False)
        except requests.Timeout:
            raise failure("The platform", "unavailable", vendor_code="timeout") from None
        except requests.RequestException:
            raise failure("The platform", "unavailable", vendor_code="network") from None
        body: object = {}
        content = getattr(response, "content", b"") or b""
        if content and len(content) <= MAX_BYTES:
            try:
                body = response.json()
            except ValueError:
                body = {}
        headers_out = {str(k).lower(): v for k, v in dict(getattr(response, "headers", {}) or {}).items()}
        return Reply(int(response.status_code), body, headers_out)


def checked(reply: Reply, platform: str, family: str, ok_in_body=None) -> dict:
    """The JSON object of a successful reply, else the classified failure. ``ok_in_body(data)`` may return a failure."""
    if reply.status >= 300:
        raise map_failure(platform, family, reply.status, reply.data, reply.headers)
    data = reply.data if isinstance(reply.data, dict) else {}
    if ok_in_body is not None and ok_in_body(data):
        raise map_failure(platform, family, 400, data, reply.headers)
    return data
