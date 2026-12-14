#!/usr/bin/env python3
"""Post-release smoke test against a running site (stdlib only; read-only; no customer data touched).

    python3 scripts/smoke_test.py --base-url https://erpdev.reckon.tech [--token KEY:SECRET]

Checks, each printed as PASS/FAIL:
  * the site answers /api/method/ping
  * the login page loads
  * the operations dashboard endpoint exists and refuses anonymous callers (401/403, never 500)
  * the media webhook receiver refuses an unsigned request (never 2xx, never 500)
  * no response body contains a secret-shaped value
With ``--token`` (an API key of a System Manager on a SANDBOX site) it also loads the dashboard and fails when a core
section (runtime, database) does not answer. The token is read from the argument or ``RSA_SMOKE_TOKEN`` and is never printed.
Exit status 0 = all passed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

CORE_SECTIONS = ("runtime", "database")
SECRET_SHAPE = re.compile(r"sk-[A-Za-z0-9_\-]{32,}|AIza[0-9A-Za-z_\-]{35}|-----BEGIN [A-Z ]*PRIVATE KEY|X-Goog-Signature=[A-Za-z0-9%]{24,}")


def fetch(url: str, method: str = "GET", data: bytes | None = None, headers: dict | None = None, timeout: float = 20.0):
    """Return (status, body text). HTTP errors return their status; network errors return (0, message)."""
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - the base URL is given by the operator
            return response.status, response.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(200_000).decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def run_checks(base: str, token: str = "", fetcher=fetch) -> list[tuple[str, bool, str]]:
    base = base.rstrip("/")
    results: list[tuple[str, bool, str]] = []
    bodies: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, ok, detail))

    status, body = fetcher(f"{base}/api/method/ping")
    bodies.append(body)
    check("site answers ping", status == 200 and "pong" in body, f"status {status}")

    status, body = fetcher(f"{base}/login")
    bodies.append(body)
    check("login page loads", status == 200, f"status {status}")

    status, body = fetcher(f"{base}/api/method/reckon_sales_agent.api_v1_ops.get_dashboard")
    bodies.append(body)
    check("dashboard endpoint refuses anonymous callers", status in (401, 403), f"status {status}")

    status, body = fetcher(f"{base}/api/method/reckon_sales_agent.api_v1_webhooks.media_event", "POST", b"{}",
                           {"Content-Type": "application/json"})
    bodies.append(body)
    check("unsigned webhook is refused", status in (400, 401, 403, 429), f"status {status}")

    if token:
        status, body = fetcher(f"{base}/api/method/reckon_sales_agent.api_v1_ops.get_dashboard",
                               headers={"Authorization": f"token {token}"})
        bodies.append(body)
        ok = status == 200
        if ok:
            try:
                sections = (json.loads(body).get("message") or {}).get("sections") or {}
                bad = [n for n in CORE_SECTIONS if not (sections.get(n) or {}).get("available")]
                ok = not bad
                detail = f"core sections not answering: {bad}" if bad else f"{len(sections)} sections"
            except ValueError:
                ok, detail = False, "not JSON"
        else:
            detail = f"status {status}"
        check("dashboard loads with every section answering", ok, detail)

    leaked = any(SECRET_SHAPE.search(b) for b in bodies)
    check("no response contains a secret-shaped value", not leaked)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--token", default=os.environ.get("RSA_SMOKE_TOKEN", ""))
    args = parser.parse_args(argv)
    if not args.base_url.startswith(("https://", "http://localhost", "http://127.0.0.1")):
        print("Refusing a non-HTTPS base URL.")
        return 2
    results = run_checks(args.base_url, args.token)
    for name, ok, detail in results:
        print(("PASS " if ok else "FAIL ") + name + (f" ({detail})" if detail and not ok else ""))
    failed = [r for r in results if not r[1]]
    print(f"smoke: {len(results) - len(failed)}/{len(results)} passed against {args.base_url}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
