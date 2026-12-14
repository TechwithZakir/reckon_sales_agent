"""Read GitHub Actions results for a commit (stdlib only; no gh needed).

Usage:
    python scripts/ci_status.py              # HEAD of the current branch
    python scripts/ci_status.py <sha>        # a given commit
    python scripts/ci_status.py --wait       # wait until every run for HEAD finishes (up to 25 minutes)
    python scripts/ci_status.py --recent     # the latest 10 runs
    python scripts/ci_status.py --failing    # recent runs that failed (jobs and steps shown for each)

Exit code: 0 all green, 1 a run failed, 2 still running or nothing found, 3 rate limited (the message says until when).

Many sessions share one IP and GitHub allows only 60 unauthenticated requests an hour, so every answer is cached on
disk under the OS temp folder (one file per URL):
  * an answer younger than 90 seconds is reused without any request (many sessions asking for the same commit share one call);
  * an older answer is revalidated with If-None-Match, and a 304 answer does not count against the limit;
  * the jobs/steps call is made only for runs that failed (and cached for good once the run is finished);
  * when GitHub says the limit is used up, the reset time is remembered, nobody calls again before it, and a stale
    cached answer (marked as stale) is shown when one exists.
Set GITHUB_TOKEN, or put a read-only token in ~/.reckon_ci_token (optional), to raise the limit to 5000 an hour;
the token is only sent to api.github.com and never printed or cached.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

REPO = os.environ.get("CI_REPO", "TechwithZakir/reckon_sales_agent")
API = f"https://api.github.com/repos/{REPO}"
TTL_SECONDS = int(os.environ.get("CI_STATUS_TTL", "90"))
DONE_TTL_SECONDS = 24 * 3600  # a finished run's jobs never change
EXIT_RATE_LIMITED = 3

# Seams for the tests (they swap these for fakes).
_urlopen = urllib.request.urlopen
_now = time.time
_sleep = time.sleep


class RateLimited(Exception):
    def __init__(self, reset_at: float):
        super().__init__(f"rate limited until {time.strftime('%H:%M', time.localtime(reset_at))}")
        self.reset_at = reset_at


def _token_file() -> str | None:
    """Optional read-only token kept outside the repo: ~/.reckon_ci_token (never printed, never committed)."""
    path = os.path.join(os.path.expanduser("~"), ".reckon_ci_token")
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip() or None
    except OSError:
        return None


def _token() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or _token_file()


def cache_dir() -> str:
    path = os.environ.get("CI_STATUS_CACHE_DIR") or os.path.join(tempfile.gettempdir(), "rsa-ci-status-cache")
    os.makedirs(path, exist_ok=True)
    return path


def _entry_path(url: str) -> str:
    return os.path.join(cache_dir(), hashlib.sha1(f"{REPO}|{url}".encode()).hexdigest() + ".json")


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def _write_json(path: str, data) -> None:
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, path)
    except OSError:
        pass  # a cache that cannot be written is only slower


def _limit_path() -> str:
    # One limit per caller identity: a token has its own bucket, the shared IP another.
    who = "token" if _token() else "anon"
    return os.path.join(cache_dir(), f"ratelimit-{who}.json")


def _limited_until() -> float | None:
    state = _read_json(_limit_path())
    if state and state.get("reset", 0) > _now():
        return float(state["reset"])
    return None


def _remember_limit(headers, retry_after: int | None = None) -> float:
    reset = None
    try:
        reset = float(headers.get("x-ratelimit-reset"))
    except (TypeError, ValueError):
        pass
    if reset is None:
        reset = _now() + (retry_after if retry_after else 15 * 60)
    _write_json(_limit_path(), {"reset": reset})
    return reset


def _get(path: str, ttl: int | None = None):
    """GET one API path through the disk cache. Returns parsed JSON; raises RateLimited when no answer is possible."""
    url = API + path
    entry_file = _entry_path(url)
    entry = _read_json(entry_file) or {}
    age = _now() - entry.get("fetched", 0)
    if entry.get("body") is not None and age < (TTL_SECONDS if ttl is None else ttl):
        return entry["body"]
    limited = _limited_until()
    if limited:
        if entry.get("body") is not None:
            _note(f"(rate limited until {_hhmm(limited)}; showing a cached answer {int(age)} s old)")
            return entry["body"]
        raise RateLimited(limited)

    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ci-status"}
    token = _token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if entry.get("etag") and entry.get("body") is not None:
        headers["If-None-Match"] = entry["etag"]
    try:
        with _urlopen(urllib.request.Request(url, headers=headers), timeout=30) as resp:
            body = json.load(resp)
            etag = resp.headers.get("ETag")
            remaining = resp.headers.get("x-ratelimit-remaining")
            if remaining == "0":
                _remember_limit(resp.headers)
    except urllib.error.HTTPError as exc:
        if exc.code == 304 and entry.get("body") is not None:
            entry["fetched"] = _now()
            _write_json(entry_file, entry)
            return entry["body"]
        if exc.code in (403, 429):
            retry = None
            try:
                retry = int(exc.headers.get("retry-after"))
            except (TypeError, ValueError):
                pass
            exhausted = exc.headers.get("x-ratelimit-remaining") == "0" or exc.code == 429 or retry
            if exhausted:
                reset = _remember_limit(exc.headers, retry)
                if entry.get("body") is not None:
                    _note(f"(rate limited until {_hhmm(reset)}; showing a cached answer {int(age)} s old)")
                    return entry["body"]
                raise RateLimited(reset) from exc
        raise
    _write_json(entry_file, {"etag": etag, "fetched": _now(), "body": body})
    return body


def _hhmm(epoch: float) -> str:
    return time.strftime("%H:%M", time.localtime(epoch))


def _note(message: str) -> None:
    print(message, file=sys.stderr)


def _head() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def runs_for(sha: str) -> list[dict]:
    return _get(f"/actions/runs?head_sha={sha}&per_page=20").get("workflow_runs", [])


def failed_steps(run_id: int, finished: bool = True) -> list[str]:
    out = []
    body = _get(f"/actions/runs/{run_id}/jobs?per_page=50", ttl=DONE_TTL_SECONDS if finished else None)
    for job in body.get("jobs", []):
        if job.get("conclusion") in ("failure", "timed_out", "cancelled"):
            steps = [s["name"] for s in job.get("steps", []) if s.get("conclusion") == "failure"]
            out.append(f"  job '{job['name']}' failed at: {', '.join(steps) or 'setup'}  {job.get('html_url', '')}")
    return out


FAILED = ("failure", "timed_out", "cancelled")


def report(sha: str) -> int:
    runs = runs_for(sha)
    if not runs:
        print(f"No runs yet for {sha[:7]}.")
        return 2
    code = 0
    for run in runs:
        state = run["conclusion"] or run["status"]
        print(f"#{run['run_number']} {run['name']}: {state}  ({sha[:7]})")
        if run["conclusion"] in FAILED:
            code = 1
            print("\n".join(failed_steps(run["id"])))  # jobs are fetched only for failed runs
        elif run["status"] != "completed" and code == 0:
            code = 2
    return code


def recent(failing_only: bool = False) -> int:
    code = 0
    for run in _get(f"/actions/runs?per_page={30 if failing_only else 10}").get("workflow_runs", []):
        failed = run["conclusion"] in FAILED
        if failing_only and not failed:
            continue
        print(f"#{run['run_number']} {run['name']} {run['head_sha'][:7]} {run['conclusion'] or run['status']}")
        if failed:
            code = 1
            if failing_only:
                print("\n".join(failed_steps(run["id"])))
    return code


def main(argv: list[str]) -> int:
    try:
        return _main(argv)
    except RateLimited as exc:
        print(f"GitHub API {exc}. Many sessions share the 60-an-hour limit; a read-only token in GITHUB_TOKEN or "
              "~/.reckon_ci_token raises it to 5000. Try again after that time.")
        return EXIT_RATE_LIMITED


def _main(argv: list[str]) -> int:
    if "--recent" in argv:
        recent()
        return 0
    if "--failing" in argv:
        return recent(failing_only=True)
    sha = next((a for a in argv if not a.startswith("--")), None) or _head()
    try:  # a short sha from git log works too
        sha = subprocess.check_output(["git", "rev-parse", sha], text=True, stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    if "--wait" in argv:
        deadline = _now() + 25 * 60
        while True:
            code = report(sha)
            if code != 2 or _now() > deadline:
                return code
            _sleep(45)
    return report(sha)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
