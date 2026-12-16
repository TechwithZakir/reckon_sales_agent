"""Live evaluation of the Support assistant: the English and Bangla question sets through the playground API.

Usage (sandbox only, never production):
    RSA_EVAL_COOKIE='sid=...' python scripts/conv_rag_eval_live.py https://erpdev.example.tech [--limit 10] [--lang en]

* The URL must be https and its host must name a test site (dev, staging, test, qa, sandbox or preview); anything else is
  refused unless you pass ``--allow-host`` after checking it is not production.
* The session cookie comes from the environment (``RSA_EVAL_COOKIE``); an optional ``RSA_EVAL_CSRF`` is sent as the CSRF
  header. Neither is ever printed or written anywhere. The signed-in user needs the right to manage the assistant.
* Each question is one playground call: nothing is sent to a customer or saved. A call that is answered uses the Company's AI
  budget (about one to three Support AI calls), a hand-over uses none or few, so ``--limit`` keeps a trial small.

The table shows per language: hit (right source cited), wrong source, hand-over, and, for questions that should be handed
over, whether they were. It also prints the number of answered questions as the AI-call estimate. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "tests" / "data" / "conv_eval_questions.json"
ENDPOINT = "/api/method/reckon_sales_agent.api_v1_conversations_ai.playground"
TEST_WORDS = ("dev", "staging", "test", "qa", "sandbox", "preview", "localhost")
ANSWERED = ("Would be sent", "Would wait for approval")
CALLS_PER_ANSWER = 2          # a rough figure for the cost line: the answer plus a possible retry or Claude search step


class Refused(Exception):
    """The run was refused before any request (bad URL, no cookie)."""


def check_target(url: str, allow_host: bool = False) -> str:
    """The cleaned base URL, or Refused. https only; the host must look like a test site unless the caller says otherwise."""
    parts = urllib.parse.urlsplit(str(url or "").strip())
    loopback = parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")   # the offline fake server only
    if (parts.scheme != "https" and not loopback) or not parts.hostname:
        raise Refused("Refusing a non-HTTPS address. Use the https address of the sandbox site.")
    if parts.username or parts.password:
        raise Refused("Leave the user name and password out of the address.")
    host = parts.hostname.lower()
    if not allow_host and not loopback and not any(word in host for word in TEST_WORDS):
        raise Refused("That host does not look like a test site (dev, staging, test, qa, sandbox, preview). "
                      "Check it is not production, then pass --allow-host.")
    return f"{parts.scheme}://{parts.netloc}"


def classify(item: dict, reply: dict | None) -> str:
    """One of hit, wrong_source, handover, correct_handover, missed_handover, error. Pure."""
    if reply is None:
        return "error"
    answered = reply.get("outcome") in ANSWERED
    if item.get("expect") == "handoff":
        return "missed_handover" if answered else "correct_handover"
    if not answered:
        return "handover"
    cited = [s.get("title") for s in reply.get("sources") or []]
    return "hit" if item.get("source") in cited else "wrong_source"


def summarise(results: list[tuple[str, str]]) -> dict:
    """``results`` is a list of (language, class). Counts per language and the answered total. Pure."""
    table: dict = {}
    for language, kind in results:
        row = table.setdefault(language, {})
        row[kind] = row.get(kind, 0) + 1
    answered = sum(n for row in table.values() for k, n in row.items() if k in ("hit", "wrong_source", "missed_handover"))
    return {"table": table, "answered": answered, "ai_calls_estimate": answered * CALLS_PER_ANSWER}


def render(summary: dict) -> str:
    kinds = ("hit", "wrong_source", "handover", "correct_handover", "missed_handover", "error")
    lines = ["lang  " + "  ".join(f"{k:>16}" for k in kinds)]
    for language, row in sorted(summary["table"].items()):
        lines.append(f"{language:<5} " + "  ".join(f"{row.get(k, 0):>16}" for k in kinds))
    lines.append(f"answered questions: {summary['answered']}; estimated Support AI calls: about {summary['ai_calls_estimate']} "
                 "(read the real number from the Company's usage page)")
    return "\n".join(lines)


def ask(base: str, question: str, cookie: str, csrf: str = "", timeout: int = 90) -> dict | None:
    body = urllib.parse.urlencode({"question": question}).encode()
    headers = {"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
    if csrf:
        headers["X-Frappe-CSRF-Token"] = csrf
    request = urllib.request.Request(base + ENDPOINT, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:      # noqa: S310 - https checked by check_target
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None
    message = payload.get("message") if isinstance(payload, dict) else None
    if isinstance(message, dict) and "data" in message and isinstance(message["data"], dict):
        message = message["data"]
    return message if isinstance(message, dict) and "outcome" in message else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("url")
    parser.add_argument("--lang", choices=("en", "bn", "both"), default="both")
    parser.add_argument("--limit", type=int, default=0, help="at most this many questions per language (0 = all)")
    parser.add_argument("--allow-host", action="store_true")
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between questions")
    args = parser.parse_args(argv)
    try:
        base = check_target(args.url, args.allow_host)
        cookie = os.environ.get("RSA_EVAL_COOKIE", "").strip()
        if not cookie:
            raise Refused("Set RSA_EVAL_COOKIE to the sandbox session cookie (it is never printed).")
    except Refused as exc:
        print(str(exc), file=sys.stderr)
        return 2
    csrf = os.environ.get("RSA_EVAL_CSRF", "").strip()
    data = json.loads(DATA.read_text(encoding="utf-8"))
    results, started = [], time.time()
    for language in ("en", "bn") if args.lang == "both" else (args.lang,):
        items = data[language][:args.limit] if args.limit else data[language]
        for item in items:
            results.append((language, classify(item, ask(base, item["q"], cookie, csrf))))
            time.sleep(max(args.pause, 0))
    print(render(summarise(results)))
    print(f"took {time.time() - started:.0f} s")
    return 1 if any(kind == "error" for _l, kind in results) else 0


if __name__ == "__main__":
    sys.exit(main())
