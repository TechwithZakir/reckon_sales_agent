#!/usr/bin/env python3
"""Gentle load test for a SANDBOX site (stdlib asyncio). NOT for production, never run by CI or release.sh.

    python3 scripts/load_test.py --base-url https://erpdev.reckon.tech --token KEY:SECRET \
        --concurrency 4 --requests 200 [--i-understand-this-is-not-production]

The shared server has 2 CPUs and runs both the sandbox and production sites, so the limits are deliberately low:
concurrency is capped at 8, total requests at 2000, and a per-second rate cap applies. The test only calls the
read-only dashboard endpoint (and ping), so it creates no data and spends no provider budget. It stops early if more
than 5% of calls fail or the 95th percentile exceeds 5 seconds, and prints a summary. See docs/runbooks/load-test.md.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
import urllib.request

MAX_CONCURRENCY, MAX_REQUESTS, MAX_RATE_PER_SECOND = 8, 2000, 10
PRODUCTION_HOSTS = ("app.reckon.tech",)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p * (len(ordered) - 1))))]


def validate(base_url: str, concurrency: int, requests: int, acknowledged: bool) -> str | None:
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
    if not 1 <= requests <= MAX_REQUESTS:
        return f"Requests must be 1 to {MAX_REQUESTS}."
    return None


def _call(url: str, token: str) -> tuple[bool, float]:
    started = time.monotonic()
    headers = {"Authorization": f"token {token}"} if token else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:  # noqa: S310
            response.read(100_000)
            return response.status == 200, time.monotonic() - started
    except Exception:  # noqa: BLE001
        return False, time.monotonic() - started


async def run(base_url: str, token: str, concurrency: int, requests: int, call=_call) -> dict:
    url = f"{base_url.rstrip('/')}/api/method/reckon_sales_agent.api_v1_ops.get_dashboard"
    queue: asyncio.Queue = asyncio.Queue()
    for _ in range(requests):
        queue.put_nowait(1)
    latencies: list[float] = []
    failures = 0
    stop = False
    spacing = 1.0 / MAX_RATE_PER_SECOND

    async def worker() -> None:
        nonlocal failures, stop
        while not stop:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            ok, seconds = await asyncio.to_thread(call, url, token)
            latencies.append(seconds)
            failures += 0 if ok else 1
            done = len(latencies)
            if done >= 20 and (failures / done > 0.05 or percentile(latencies, 0.95) > 5.0):
                stop = True
            await asyncio.sleep(spacing * concurrency)

    started = time.monotonic()
    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return {"requests": len(latencies), "failures": failures, "stopped_early": stop,
            "seconds": round(time.monotonic() - started, 1), "p50": round(percentile(latencies, 0.5), 3),
            "p95": round(percentile(latencies, 0.95), 3)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--token", default=os.environ.get("RSA_SMOKE_TOKEN", ""))
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--i-understand-this-is-not-production", action="store_true", dest="ack")
    args = parser.parse_args(argv)
    problem = validate(args.base_url, args.concurrency, args.requests, args.ack)
    if problem:
        print(problem)
        return 2
    summary = asyncio.run(run(args.base_url, args.token, args.concurrency, args.requests))
    print(summary)
    return 1 if summary["stopped_early"] else 0


if __name__ == "__main__":
    sys.exit(main())
