"""Read GitHub Actions results for a commit (stdlib only; no gh needed).

Usage:
    python scripts/ci_status.py              # HEAD of the current branch
    python scripts/ci_status.py <sha>        # a given commit
    python scripts/ci_status.py --wait       # wait until every run for HEAD finishes (up to 25 minutes)
    python scripts/ci_status.py --recent     # the latest 10 runs

Exit code: 0 all green, 1 a run failed, 2 still running or nothing found.
Set GITHUB_TOKEN, or put a read-only token in ~/.reckon_ci_token (optional), to raise the rate limit from 60 to 5000 requests an hour;
the token is only sent to api.github.com and never printed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = os.environ.get("CI_REPO", "TechwithZakir/reckon_sales_agent")
API = f"https://api.github.com/repos/{REPO}"


def _token_file() -> str | None:
    """Optional read-only token kept outside the repo: ~/.reckon_ci_token (never printed, never committed)."""
    path = os.path.join(os.path.expanduser("~"), ".reckon_ci_token")
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip() or None
    except OSError:
        return None


def _get(path: str) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ci-status"}
    token = os.environ.get("GITHUB_TOKEN") or _token_file()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(urllib.request.Request(API + path, headers=headers), timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            sys.exit("GitHub rate limit reached (60 an hour without GITHUB_TOKEN). Wait, or set GITHUB_TOKEN.")
        raise


def _head() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def runs_for(sha: str) -> list[dict]:
    return _get(f"/actions/runs?head_sha={sha}&per_page=20").get("workflow_runs", [])


def failed_steps(run_id: int) -> list[str]:
    out = []
    for job in _get(f"/actions/runs/{run_id}/jobs?per_page=50").get("jobs", []):
        if job.get("conclusion") in ("failure", "timed_out", "cancelled"):
            steps = [s["name"] for s in job.get("steps", []) if s.get("conclusion") == "failure"]
            out.append(f"  job '{job['name']}' failed at: {', '.join(steps) or 'setup'}  {job.get('html_url', '')}")
    return out


def report(sha: str) -> int:
    runs = runs_for(sha)
    if not runs:
        print(f"No runs yet for {sha[:7]}.")
        return 2
    code = 0
    for run in runs:
        state = run["conclusion"] or run["status"]
        print(f"#{run['run_number']} {run['name']}: {state}  ({sha[:7]})")
        if run["conclusion"] in ("failure", "timed_out", "cancelled"):
            code = 1
            print("\n".join(failed_steps(run["id"])))
        elif run["status"] != "completed" and code == 0:
            code = 2
    return code


def main(argv: list[str]) -> int:
    if "--recent" in argv:
        for run in _get("/actions/runs?per_page=10").get("workflow_runs", []):
            print(f"#{run['run_number']} {run['name']} {run['head_sha'][:7]} {run['conclusion'] or run['status']}")
        return 0
    sha = next((a for a in argv if not a.startswith("--")), None) or _head()
    try:  # a short sha from git log works too
        sha = subprocess.check_output(["git", "rev-parse", sha], text=True, stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    if "--wait" in argv:
        deadline = time.time() + 25 * 60
        while True:
            code = report(sha)
            if code != 2 or time.time() > deadline:
                return code
            time.sleep(45)
    return report(sha)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
