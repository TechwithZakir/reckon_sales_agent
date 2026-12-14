#!/usr/bin/env python3
"""Gentle load test of the Conversation Agent on a SANDBOX site (stdlib asyncio). NOT for production, never run by CI.

    # the website widget: open a chat, send one short message, poll twice (creates synthetic conversations in the sandbox)
    python3 scripts/conv_load_test.py widget --base-url https://erpdev.reckon.tech --widget-key <24-char key> \
        --sessions 20 --concurrency 4 --i-understand-this-is-not-production

    # the agents' inbox: list, count and open conversations with a sandbox API token (read-only)
    python3 scripts/conv_load_test.py inbox --base-url https://erpdev.reckon.tech --token KEY:SECRET \
        --requests 200 --concurrency 4 --i-understand-this-is-not-production

It extends the pattern of ``scripts/load_test.py`` (same caps, same refusal of the production host, same early stop) and
adds what a chat needs: every synthetic message says it is a load test, the widget scenario never exceeds the widget's own
per-address limits (it stays under 20 new chats per hour per address, so it refuses --sessions above 18), and the run stops
if the server starts answering 429 (that is the limiter working, not a failure to push through). It prints numbers only:
never a token, a key or a message. See docs/runbooks/conversation-agent.md ("Load test") and docs/runbooks/load-test.md.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import urllib.error
import urllib.request

MAX_CONCURRENCY, MAX_REQUESTS, MAX_RATE_PER_SECOND = 8, 2000, 10
MAX_SESSIONS = 18                       # the widget allows 20 new chats an hour per address (abuse.DEFAULT_LIMITS["open"]["ip"])
PRODUCTION_HOSTS = ("app.reckon.tech",)
STOP_ERROR_RATE, STOP_P95_SECONDS, STOP_RATE_LIMITED = 0.05, 5.0, 3
SYNTHETIC_TEXT = "Load test message, please ignore. This is synthetic."
BASE_PATH = "/api/method/reckon_sales_agent"


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p * (len(ordered) - 1))))]


def validate(base_url: str, concurrency: int, count: int, acknowledged: bool, scenario: str = "inbox") -> str | None:
    """Return a reason the run must not start, or None."""
    host = base_url.split("//", 1)[-1].split("/", 1)[0].lower()
    if host in PRODUCTION_HOSTS:
        return "Refusing: that is the production site."
    if not acknowledged:
        return "Pass --i-understand-this-is-not-production to confirm the target is a sandbox."
    if not base_url.startswith("https://"):
        return "Use an https:// base URL."
    if not 1 <= concurrency <= MAX_CONCURRENCY:
        return f"Concurrency must be 1 to {MAX_CONCURRENCY} on the shared server."
    if scenario == "widget":
        if not 1 <= count <= MAX_SESSIONS:
            return f"Sessions must be 1 to {MAX_SESSIONS} (the widget limits new chats per address)."
    elif not 1 <= count <= MAX_REQUESTS:
        return f"Requests must be 1 to {MAX_REQUESTS}."
    return None


# --------------------------------------------------------------------------- one HTTP call


def _http(url: str, body: dict | None, headers: dict[str, str]) -> tuple[int, dict | None, float]:
    """(status, parsed JSON or None, seconds). The widget wants a text/plain JSON body (no CORS preflight)."""
    started = time.monotonic()
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            raw = response.read(200_000)
            status = response.status
    except urllib.error.HTTPError as exc:
        raw, status = exc.read(200_000), exc.code
    except Exception:  # noqa: BLE001
        return 0, None, time.monotonic() - started
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    return status, parsed, time.monotonic() - started


class Tally:
    """Counts only. ``record`` returns True when the run must stop."""

    def __init__(self) -> None:
        self.latencies: list[float] = []
        self.failures = 0
        self.rate_limited = 0
        self.stopped_reason = ""

    def record(self, ok: bool, seconds: float, status: int = 200) -> bool:
        self.latencies.append(seconds)
        if status == 429:
            self.rate_limited += 1
        elif not ok:
            self.failures += 1
        done = len(self.latencies)
        if self.rate_limited >= STOP_RATE_LIMITED:
            self.stopped_reason = "the server's rate limits are answering (stop; this is the limiter working)"
        elif done >= 20 and self.failures / done > STOP_ERROR_RATE:
            self.stopped_reason = "more than 5% of calls failed"
        elif done >= 20 and percentile(self.latencies, 0.95) > STOP_P95_SECONDS:
            self.stopped_reason = "the 95th percentile went above 5 seconds"
        return bool(self.stopped_reason)

    def summary(self, started: float) -> dict:
        return {"calls": len(self.latencies), "failures": self.failures, "rate_limited": self.rate_limited,
                "stopped_early": bool(self.stopped_reason), "stop_reason": self.stopped_reason,
                "seconds": round(time.monotonic() - started, 1), "p50": round(percentile(self.latencies, 0.5), 3),
                "p95": round(percentile(self.latencies, 0.95), 3), "max": round(max(self.latencies or [0.0]), 3)}


# --------------------------------------------------------------------------- scenarios


async def run_widget(base_url: str, key: str, sessions: int, concurrency: int, call=_http) -> dict:
    """Each session: open, send one message, poll twice. All through the real guest endpoints."""
    root = f"{base_url.rstrip('/')}{BASE_PATH}.api_v1_conversations_public"
    headers = {"Content-Type": "text/plain;charset=UTF-8"}
    tally = Tally()
    queue: asyncio.Queue = asyncio.Queue()
    for number in range(sessions):
        queue.put_nowait(number)
    spacing = 1.0 / MAX_RATE_PER_SECOND
    stop = False

    async def step(name: str, body: dict) -> tuple[bool, dict]:
        nonlocal stop
        status, data, seconds = await asyncio.to_thread(call, f"{root}.{name}", body, headers)
        ok = status == 200 and bool(data and data.get("ok"))
        if tally.record(ok, seconds, status):
            stop = True
        await asyncio.sleep(spacing * concurrency)
        return ok, (data or {}).get("data") or {}

    async def worker() -> None:
        while not stop:
            try:
                number = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            ok, opened = await step("widget_open", {"key": key, "page_url": "https://example.com/load-test"})
            token = opened.get("token")
            if not ok or not token or stop:
                continue
            await asyncio.sleep(3)   # a person does not type in under a second; the spam check looks at this
            await step("widget_send", {"token": token, "text": f"{SYNTHETIC_TEXT} ({number})", "client_id": f"load{number:08d}",
                                       "typing_ms": 3000})
            for _ in range(2):
                if stop:
                    break
                await step("widget_poll", {"token": token})

    started = time.monotonic()
    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return {"scenario": "widget", "sessions": sessions, **tally.summary(started)}


async def run_inbox(base_url: str, token: str, requests: int, concurrency: int, call=_http) -> dict:
    """Read-only: counts, the conversation list and the first conversation's messages, as an agent's inbox would."""
    root = f"{base_url.rstrip('/')}{BASE_PATH}.api_v1_conversations"
    headers = {"Authorization": f"token {token}", "Content-Type": "application/json"} if token else {}
    tally = Tally()
    plan = ["get_counts", "list_conversations", "list_conversations", "list_changes"]
    queue: asyncio.Queue = asyncio.Queue()
    for number in range(requests):
        queue.put_nowait(plan[number % len(plan)])
    spacing = 1.0 / MAX_RATE_PER_SECOND
    stop = False
    first: dict = {}

    async def worker() -> None:
        nonlocal stop
        while not stop:
            try:
                name = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            body = {"tab": "all", "limit": 30} if name == "list_conversations" else {}
            status, data, seconds = await asyncio.to_thread(call, f"{root}.{name}", body, headers)
            message = (data or {}).get("message") or data or {}
            ok = status == 200
            if name == "list_conversations" and ok and not first:
                rows = (message.get("data") or message).get("rows") if isinstance(message, dict) else None
                if rows:
                    first["id"] = rows[0].get("name") or rows[0].get("id")
            if tally.record(ok, seconds, status):
                stop = True
            if first.get("id") and not stop and tally.latencies and len(tally.latencies) % 5 == 0:
                _s, _d, secs = await asyncio.to_thread(call, f"{root}.list_messages", {"id": first["id"]}, headers)
                if tally.record(_s == 200, secs, _s):
                    stop = True
            await asyncio.sleep(spacing * concurrency)

    started = time.monotonic()
    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return {"scenario": "inbox", "requests": requests, **tally.summary(started)}


# --------------------------------------------------------------------------- command line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="scenario", required=True)
    widget = sub.add_parser("widget", help="open, send and poll through the website widget")
    widget.add_argument("--widget-key", default=os.environ.get("RSA_WIDGET_KEY", ""))
    widget.add_argument("--sessions", type=int, default=10)
    inbox = sub.add_parser("inbox", help="read the agents' inbox with an API token")
    inbox.add_argument("--token", default=os.environ.get("RSA_SMOKE_TOKEN", ""))
    inbox.add_argument("--requests", type=int, default=100)
    for p in (widget, inbox):
        p.add_argument("--base-url", required=True)
        p.add_argument("--concurrency", type=int, default=2)
        p.add_argument("--i-understand-this-is-not-production", action="store_true", dest="ack")
    args = parser.parse_args(argv)
    count = args.sessions if args.scenario == "widget" else args.requests
    problem = validate(args.base_url, args.concurrency, count, args.ack, args.scenario)
    if not problem and args.scenario == "widget" and not args.widget_key:
        problem = "Give the sandbox widget key with --widget-key (or RSA_WIDGET_KEY)."
    if not problem and args.scenario == "inbox" and not args.token:
        problem = "Give a sandbox API token with --token KEY:SECRET (or RSA_SMOKE_TOKEN)."
    if problem:
        print(problem)
        return 2
    if args.scenario == "widget":
        summary = asyncio.run(run_widget(args.base_url, args.widget_key, args.sessions, args.concurrency))
    else:
        summary = asyncio.run(run_inbox(args.base_url, args.token, args.requests, args.concurrency))
    print(json.dumps(summary))
    return 1 if summary["stopped_early"] else 0


if __name__ == "__main__":
    sys.exit(main())
