#!/usr/bin/env python3
"""Static safety check for the "Save to Reckon" extension. Exit code 1 and a list of problems when a rule is broken.

Rules (they exist so a later edit cannot quietly widen what the extension can do):
  * Manifest V3; permissions are exactly a subset of activeTab, scripting, storage.
  * No host_permissions; the only optional host permission is https://*/* (the user's own site, granted at setup).
  * No <all_urls>, tabs, cookies, webRequest, history, sidePanel, externally_connectable, content_scripts,
    web_accessible_resources.
  * Strict CSP: script-src 'self', no unsafe-eval or unsafe-inline, no remote script sources.
  * No innerHTML/outerHTML/insertAdjacentHTML/document.write, eval, new Function, string timers, importScripts,
    dynamic or remote imports, inline scripts, inline event handlers, remote <script src>.
  * Nothing that scrapes or browses by itself: no tab creation or navigation, no scrolling, no window.open.
  * executeScript is used in exactly one file and only with the page reader function.
  * English and Bangla message files have the same keys; every key the code or HTML uses exists.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED_PERMISSIONS = {"activeTab", "scripting", "storage"}
ALLOWED_OPTIONAL_HOSTS = {"https://*/*"}
FORBIDDEN_MANIFEST_KEYS = ["host_permissions", "externally_connectable", "content_scripts", "web_accessible_resources", "declarative_net_request", "chrome_url_overrides", "devtools_page", "sandbox", "update_url"]
SKIP_DIRS = {"tests", "tools", "node_modules", "dev"}  # dev/ is the QA harness: never shipped (STORE.md)

JS_FORBIDDEN = [
    (r"\binnerHTML\b", "innerHTML"),
    (r"\bouterHTML\b", "outerHTML"),
    (r"\binsertAdjacentHTML\b", "insertAdjacentHTML"),
    (r"\bdocument\.write(ln)?\b", "document.write"),
    (r"\beval\s*\(", "eval()"),
    (r"\bnew\s+Function\b", "new Function"),
    (r"\bFunction\s*\(", "Function()"),
    (r"\bset(Timeout|Interval)\s*\(\s*[\"'`]", "string timer"),
    (r"\bimportScripts\b", "importScripts"),
    (r"\bimport\s*\(", "dynamic import"),
    (r"\bfrom\s+[\"']https?:", "remote import"),
    (r"\bchrome\.(cookies|webRequest|webNavigation|history|declarativeNetRequest|debugger|management|downloads|bookmarks|topSites|sidePanel|identity|alarms|offscreen)\b", "chrome API outside the allowed permissions"),
    (r"\bchrome\.tabs\.(create|update|reload|duplicate|executeScript|sendMessage|remove|move|goBack|goForward)\b", "tab creation or navigation"),
    (r"\bchrome\.windows\.(create|update)\b", "window creation"),
    (r"\bwindow\.open\s*\(", "window.open"),
    (r"\b(scrollTo|scrollBy|scrollIntoView|scrollTop\s*=)", "scrolling"),
    (r"\bXMLHttpRequest\b", "XMLHttpRequest (use fetch in api.js)"),
    (r"\bWebSocket\b", "WebSocket"),
    (r"\bdocument\.cookie\b", "document.cookie"),
    (r"\blocalStorage\b|\bsessionStorage\b", "page storage (use chrome.storage)"),
    (r"\bnavigator\.sendBeacon\b", "sendBeacon"),
]
HTML_FORBIDDEN = [
    (r"<script(?![^>]*\bsrc=)[^>]*>", "inline script"),
    (r"<script[^>]*\bsrc=[\"']?(https?:)?//", "remote script"),
    (r"\son[a-z]+\s*=", "inline event handler"),
    (r"javascript:", "javascript: url"),
    (r"<iframe|<object|<embed", "embedded frame or object"),
    (r"<link[^>]*href=[\"']?(https?:)?//", "remote stylesheet"),
]
# A remote URL string is fine in docs and in the site-address example; fetch targets are only built in api.js/urls.js.
FETCH_FILES = {"api.js"}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def code_files(ext: str):
    for p in sorted(ROOT.rglob(f"*{ext}")):
        rel = p.relative_to(ROOT)
        if rel.parts[0] in SKIP_DIRS:
            continue
        yield p


def strip_js_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"(?m)(^|[^:\\\"'`])//.*$", r"\1", text)


def check_manifest(problems: list[str]) -> dict:
    path = ROOT / "manifest.json"
    if not path.exists():
        problems.append("manifest.json is missing")
        return {}
    m = json.loads(read(path))
    if m.get("manifest_version") != 3:
        problems.append("manifest_version must be 3")
    perms = set(m.get("permissions", []))
    if not perms <= ALLOWED_PERMISSIONS:
        problems.append(f"permissions widened: {sorted(perms - ALLOWED_PERMISSIONS)} (allowed: {sorted(ALLOWED_PERMISSIONS)})")
    if "activeTab" not in perms:
        problems.append("activeTab permission is expected (reading the page only after the user's click)")
    optional_perms = set(m.get("optional_permissions", []))
    if optional_perms:
        problems.append(f"optional_permissions must be empty, found {sorted(optional_perms)}")
    optional_hosts = set(m.get("optional_host_permissions", []))
    if not optional_hosts <= ALLOWED_OPTIONAL_HOSTS:
        problems.append(f"optional_host_permissions widened: {sorted(optional_hosts - ALLOWED_OPTIONAL_HOSTS)}")
    for key in FORBIDDEN_MANIFEST_KEYS:
        if key in m:
            problems.append(f"manifest key not allowed: {key}")
    if "<all_urls>" in read(path):
        problems.append("<all_urls> must not appear in the manifest")
    csp = (m.get("content_security_policy") or {}).get("extension_pages", "")
    if not csp:
        problems.append("content_security_policy.extension_pages is required")
    else:
        if "script-src 'self'" not in csp:
            problems.append("CSP must contain script-src 'self'")
        if "unsafe-eval" in csp or "unsafe-inline" in csp or "wasm-unsafe-eval" in csp:
            problems.append("CSP must not allow unsafe-eval / unsafe-inline")
        script_src = re.search(r"script-src([^;]*)", csp)
        if script_src and re.search(r"https?:|\*", script_src.group(1)):
            problems.append("CSP script-src must not list remote sources")
        if "object-src 'none'" not in csp:
            problems.append("CSP must contain object-src 'none'")
    for rel in [m.get("background", {}).get("service_worker"), m.get("action", {}).get("default_popup"), *m.get("icons", {}).values(), *m.get("action", {}).get("default_icon", {}).values()]:
        if rel and not (ROOT / rel).exists():
            problems.append(f"manifest points to a missing file: {rel}")
    if m.get("default_locale") != "en":
        problems.append("default_locale must be en")
    if not re.fullmatch(r"\d+(\.\d+){0,3}", str(m.get("version", ""))):
        problems.append("version must look like 1.2.3")
    return m


def check_code(problems: list[str]) -> None:
    exec_script_files = []
    for p in code_files(".js"):
        rel = p.relative_to(ROOT).as_posix()
        text = strip_js_comments(read(p))
        for pattern, label in JS_FORBIDDEN:
            if re.search(pattern, text):
                problems.append(f"{rel}: {label}")
        if re.search(r"chrome\.scripting\.executeScript", text):
            exec_script_files.append(rel)
            if "func: readPage" not in text or "files:" in text:
                problems.append(f"{rel}: executeScript must run only the readPage function (no files, no other code)")
        if p.name not in FETCH_FILES and re.search(r"\bfetch\s*\(", text):
            problems.append(f"{rel}: fetch() outside api.js")
        if p.name != "api.js" and re.search(r"https?://[a-z0-9]", text, flags=re.I):
            # Allowed only as plain text examples inside locale files and comments (comments are already stripped).
            for m in re.finditer(r"[\"'`]https?://[^\"'`]*", text):
                problems.append(f"{rel}: hard-coded web address {m.group(0)[1:60]}")
    if len(exec_script_files) > 1:
        problems.append(f"executeScript used in several files: {exec_script_files}")
    reader = ROOT / "src" / "page_reader.js"
    if reader.exists():
        r = strip_js_comments(read(reader))
        if "isGoogle" in r or "google" not in r.lower():
            problems.append("page_reader.js must refuse to run on Google hosts by itself")
        for banned in ("click(", "dispatchEvent", "fetch(", "XMLHttpRequest", "location.href", "location.assign", "window.scroll", "MutationObserver", "setInterval", "setTimeout"):
            if banned in r:
                problems.append(f"page_reader.js must not use {banned}")
    for p in code_files(".html"):
        rel = p.relative_to(ROOT).as_posix()
        text = read(p)
        for pattern, label in HTML_FORBIDDEN:
            if re.search(pattern, text, flags=re.I):
                problems.append(f"{rel}: {label}")


def message_keys_used() -> set[str]:
    used = set()
    for p in code_files(".js"):
        used.update(re.findall(r"\bt\(\s*'([A-Za-z0-9_]+)'", read(p)))
        used.update(re.findall(r"'(err[A-Z][A-Za-z0-9]*|msg[A-Z][A-Za-z0-9]*)'", read(p)))
    for p in code_files(".html"):
        used.update(re.findall(r"data-i18n(?:-placeholder|-label)?=\"([A-Za-z0-9_]+)\"", read(p)))
    manifest = read(ROOT / "manifest.json")
    used.update(re.findall(r"__MSG_([A-Za-z0-9_]+)__", manifest))
    return used


def check_locales(problems: list[str]) -> None:
    data = {}
    for loc in ("en", "bn"):
        path = ROOT / "_locales" / loc / "messages.json"
        if not path.exists():
            problems.append(f"_locales/{loc}/messages.json is missing")
            return
        data[loc] = json.loads(read(path))
    en, bn = set(data["en"]), set(data["bn"])
    if en != bn:
        problems.append(f"locale keys differ: only in en {sorted(en - bn)}, only in bn {sorted(bn - en)}")
    missing = message_keys_used() - en
    if missing:
        problems.append(f"message keys used but not defined: {sorted(missing)}")
    for loc, msgs in data.items():
        for key, entry in msgs.items():
            if not str(entry.get("message", "")).strip():
                problems.append(f"{loc}: empty message {key}")
            if re.search(r"<[a-z/][^>]*>", str(entry.get("message", "")), flags=re.I):
                problems.append(f"{loc}: {key} contains markup (messages are plain text)")
    for key in ("extName", "extDescription"):
        for loc in data:
            limit = 75 if key == "extName" else 132
            if len(data[loc][key]["message"]) > limit:
                problems.append(f"{loc}: {key} is longer than {limit} characters (Chrome Web Store limit)")
    if any(re.search(r"[ঀ-৿]", data["en"][k]["message"]) for k in data["en"]):
        problems.append("en messages contain Bangla characters")


def run() -> list[str]:
    problems: list[str] = []
    check_manifest(problems)
    check_code(problems)
    check_locales(problems)
    for doc in ("README.md", "STORE.md"):
        if not (ROOT / doc).exists():
            problems.append(f"extension/{doc} is missing")
    return problems


if __name__ == "__main__":
    found = run()
    if found:
        print("Extension static check FAILED:")
        for line in found:
            print(" -", line)
        sys.exit(1)
    print("Extension static check passed.")
