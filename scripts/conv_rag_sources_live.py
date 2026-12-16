"""Load and remove the FAQ test sources used by the live Support assistant check, with one command each.

Usage (sandbox only, never production; same rules and environment as conv_rag_eval_live.py):
    RSA_EVAL_COOKIE='sid=...' python scripts/conv_rag_sources_live.py load   https://erpdev.example.tech ev.json
    RSA_EVAL_COOKIE='sid=...' python scripts/conv_rag_sources_live.py remove https://erpdev.example.tech ev.json

``ev.json`` is a list of FAQ entries, each {"question": ..., "answer": ...} (``title``/``q`` and ``text``/``a`` are accepted
too), or an object with that list under ``faqs``, ``kb``, ``sources`` or ``items`` (an optional ``language``/``l`` of en or bn is
kept). A ready file is scripts/data/conv_rag_live_sources.json (the 9 Acme help rows of the test fakes). A FAQ source is titled with its question, so
``remove`` deletes only the sources of the signed-in Company whose type is FAQ and whose title matches a question in the
file: nothing else is touched. ``load`` skips questions that already exist. The cookie is never printed. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conv_rag_eval_live import Refused, check_target  # noqa: E402

API = "/api/method/reckon_sales_agent.api_v1_conversations_ai."


def read_entries(path: str) -> list[dict]:
    """The FAQ entries of the file as [{"question", "answer"}]. Pure apart from reading the file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        raw = next((raw[k] for k in ("faqs", "kb", "sources", "items") if isinstance(raw.get(k), list)), [])
    entries = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        question = " ".join(str(item.get("question") or item.get("title") or item.get("q") or "").split())
        answer = str(item.get("answer") or item.get("text") or item.get("a") or "").strip()
        if question and answer:
            entry = {"question": question, "answer": answer}
            language = item.get("language") or item.get("l")
            if language in ("en", "bn"):
                entry["language"] = language
            entries.append(entry)
    return entries


def call(base: str, method: str, http: str, cookie: str, csrf: str = "", fields: dict | None = None, timeout: int = 60):
    headers = {"Cookie": cookie, "Accept": "application/json"}
    data = None
    if csrf:
        headers["X-Frappe-CSRF-Token"] = csrf
    if http == "POST":
        data = urllib.parse.urlencode(fields or {}).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(base + API + method, data=data, headers=headers, method=http)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:      # noqa: S310 - checked by check_target
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError):
        return None
    message = payload.get("message") if isinstance(payload, dict) else None
    if isinstance(message, dict) and isinstance(message.get("data"), dict):
        message = message["data"]
    return message


def existing_faqs(base: str, cookie: str, csrf: str) -> dict[str, str] | None:
    """{title: id} of the FAQ sources, or None when the list could not be read."""
    message = call(base, "list_sources", "GET", cookie, csrf)
    if not isinstance(message, dict) or not isinstance(message.get("items"), list):
        return None
    return {row.get("title"): row.get("id") for row in message["items"]
            if row.get("kind") == "FAQ" and row.get("title")}


def load(base: str, entries: list[dict], cookie: str, csrf: str) -> dict:
    have = existing_faqs(base, cookie, csrf)
    if have is None:
        return {"error": "Could not read the source list (check the cookie and the right to manage the assistant)."}
    added = skipped = failed = 0
    for entry in entries:
        if entry["question"][:140] in have:
            skipped += 1
            continue
        reply = call(base, "add_source", "POST", cookie, csrf,
                     {"kind": "FAQ", "data": json.dumps(entry, ensure_ascii=False)})
        if isinstance(reply, dict) and reply.get("id"):
            added += 1
        else:
            failed += 1
    return {"added": added, "skipped": skipped, "failed": failed}


def remove(base: str, entries: list[dict], cookie: str, csrf: str) -> dict:
    have = existing_faqs(base, cookie, csrf)
    if have is None:
        return {"error": "Could not read the source list (check the cookie and the right to manage the assistant)."}
    removed = failed = 0
    for entry in entries:
        source = have.get(entry["question"][:140])
        if not source:
            continue
        reply = call(base, "delete_source", "POST", cookie, csrf, {"id": source})
        if isinstance(reply, dict) and reply.get("done"):
            removed += 1
        else:
            failed += 1
    return {"removed": removed, "failed": failed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("action", choices=("load", "remove"))
    parser.add_argument("url")
    parser.add_argument("file")
    parser.add_argument("--allow-host", action="store_true")
    args = parser.parse_args(argv)
    try:
        base = check_target(args.url, args.allow_host)
        cookie = os.environ.get("RSA_EVAL_COOKIE", "").strip()
        if not cookie:
            raise Refused("Set RSA_EVAL_COOKIE to the sandbox session cookie (it is never printed).")
        entries = read_entries(args.file)
        if not entries:
            raise Refused("No FAQ entries found in that file.")
    except (Refused, OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    csrf = os.environ.get("RSA_EVAL_CSRF", "").strip()
    result = (load if args.action == "load" else remove)(base, entries, cookie, csrf)
    print(json.dumps(result))
    return 1 if result.get("error") or result.get("failed") else 0


if __name__ == "__main__":
    sys.exit(main())
