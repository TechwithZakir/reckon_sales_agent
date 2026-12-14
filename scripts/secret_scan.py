#!/usr/bin/env python3
"""Secret scan for the repository (CI job `secrets`; also run by hand before a release).

Stdlib only, so it runs anywhere. Scans files tracked by git (or the whole tree outside git) for the shapes of live
credentials: provider keys, private keys, Google/Stripe/Slack/GitHub tokens, signed URLs with a signature, and
assignments of a long literal to a secret-looking name. Test fixtures that need a fake value use an obvious marker
(``fake``, ``example``, ``test``, ``dummy``, ``xxxx``) or are listed in ``.github/secret-scan-allowlist.txt``
(``path-glob`` per line, ``#`` comments).

Exit status 0 = clean, 1 = something looks like a secret (the match is printed with the value hidden).
"""
from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWLIST = ROOT / ".github" / "secret-scan-allowlist.txt"
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".docx", ".woff", ".woff2", ".ttf", ".mp4",
                 ".zip", ".pyc", ".svg", ".lock"}
MAX_BYTES = 2_000_000

SHAPES = {
    "private key block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY"),
    "OpenAI/Anthropic style key": re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{32,}"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    "Google OAuth client secret": re.compile(r"\bGOCSPX-[0-9A-Za-z_\-]{20,}"),
    "AWS access key id": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    "Stripe live key": re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{16,}"),
    "Paddle live key": re.compile(r"\bpdl_live_[A-Za-z0-9_]{20,}"),
    "signed URL": re.compile(r"https?://[^\s'\"]+[?&](?:X-Goog-Signature|X-Amz-Signature|Signature|sig)=[A-Za-z0-9%_\-]{24,}"),
    "bearer token literal": re.compile(r"[Bb]earer\s+[A-Za-z0-9_\-\.]{30,}"),
    "secret assigned a long literal": re.compile(
        r"""(?ix)\b[\w]*(?:secret|token|api_?key|password|passwd|private_?key)[\w]*\s*[:=]\s*['"][A-Za-z0-9_\-+/=\.]{24,}['"]"""),
}
HARMLESS = re.compile(r"(?i)(fake|example|dummy|sample|placeholder|x{4,}|\*{4,}|test|redacted|changeme|your[_-]|<.+>|\$\{|\{\{|"
                      r"drive[-_]?id|secret-?marker|not-a-real|abcdef|0{8,}|1234567)")


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
        return [ROOT / p for p in out.decode("utf-8", "replace").split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts and "node_modules" not in p.parts]


def allowed(rel: str) -> bool:
    if not ALLOWLIST.exists():
        return False
    for line in ALLOWLIST.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and fnmatch.fnmatch(rel, line):
            return True
    return False


def scan_text(text: str) -> list[tuple[int, str]]:
    """Return (line number, shape name) for each line that looks like a live secret."""
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > 4000:
            continue
        for name, pattern in SHAPES.items():
            match = pattern.search(line)
            if match and not HARMLESS.search(match.group(0)) and not HARMLESS.search(line):
                hits.append((number, name))
                break
    return hits


def scan(paths=None) -> list[tuple[str, int, str]]:
    findings = []
    for path in paths or tracked_files():
        rel = path.relative_to(ROOT).as_posix() if path.is_absolute() else str(path)
        if path.suffix.lower() in SKIP_SUFFIXES or not path.is_file() or allowed(rel):
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            text = path.read_bytes().decode("utf-8", "ignore")
        except OSError:
            continue
        findings += [(rel, number, name) for number, name in scan_text(text)]
    return findings


def main() -> int:
    findings = scan()
    for rel, number, name in findings:
        print(f"{rel}:{number}: looks like {name} (value hidden)")
    print(f"secret scan: {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
