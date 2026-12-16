"""Fast checks to run before every push (the same things CI's unit job fails on, in about 30 seconds).

    python scripts/prepush_check.py          # ruff, JSON, node --check, hooks/patches/DocType guards, release tests,
                                             # and every test file you changed or added
    python scripts/prepush_check.py --full   # the whole unit suite as well (about 4 minutes)
    python scripts/prepush_check.py --worktree   # check the files on disk instead of the commit (not what CI sees)

By default everything runs on a clean `git archive` of HEAD, i.e. exactly what you are about to push. In a checkout
shared by several sessions the files on disk hold other people's uncommitted edits and untracked files, so a check run
on them can pass while the pushed commit fails (a file you forgot to `git add`, a test that needs someone's unstaged change).
Commit first, then run this.

Then push, and run `python scripts/ci_status.py --wait`. Exit code 0 means nothing here would fail CI's unit job.
It cannot run the Frappe v16 bench job (install, migrate, smoke test); that only runs on GitHub.
"""
from __future__ import annotations

import glob
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ROOT = REPO  # the tree being checked (a clean archive of HEAD unless --worktree)


def run(label: str, cmd: list[str]) -> bool:
    print(f"== {label}", flush=True)
    done = subprocess.run(cmd, cwd=ROOT)
    if done.returncode:
        print(f"!! {label} FAILED", flush=True)
    return done.returncode == 0


def git_lines(*args: str) -> list[str]:
    try:
        out = subprocess.check_output(["git", *args], cwd=REPO, text=True, stderr=subprocess.DEVNULL)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    return [line for line in out.splitlines() if line.strip()]


def changed_test_modules(base: str | None) -> list[str]:
    """Test files this push adds or changes: committed since the remote main, plus anything still uncommitted."""
    paths = set(git_lines("diff", "--name-only", "HEAD"))
    for ref in ([base] if base else []) + ["origin/main"]:
        if git_lines("rev-parse", "--verify", "-q", ref):
            paths |= set(git_lines("diff", "--name-only", f"{ref}...HEAD"))
            break
    return sorted(Path(p).stem for p in paths if p.startswith("tests/test_") and p.endswith(".py") and (ROOT / p).is_file())


def check_json() -> bool:
    print("== JSON files under reckon_sales_agent/", flush=True)
    bad = []
    for path in glob.glob(str(ROOT / "reckon_sales_agent" / "**" / "*.json"), recursive=True):
        try:
            with open(path, encoding="utf-8") as handle:
                json.load(handle)
        except ValueError as exc:
            bad.append(f"{path}: {exc}")
    print("\n".join(bad) or "ok")
    return not bad


def check_node() -> bool:
    node = shutil.which("node")
    if not node:
        print("== node --check: node not installed, SKIPPED (CI will run it)")
        return True
    files = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.js") if "node_modules" not in p.parts)
    print(f"== node --check on {len(files)} .js files", flush=True)
    failed = [f for f in files if subprocess.run([node, "--check", f], cwd=ROOT).returncode]
    return not failed


def main(argv: list[str]) -> int:
    global ROOT
    if "--worktree" in argv:
        return checks(argv)
    dirty = git_lines("status", "--porcelain", "--untracked-files=no")
    if dirty:
        print(f"note: {len(dirty)} uncommitted change(s) are NOT checked (and will not be pushed); checking HEAD only.")
    with tempfile.TemporaryDirectory(prefix="rsa-prepush-") as tmp:
        archive = subprocess.run(["git", "archive", "HEAD"], cwd=REPO, capture_output=True)
        if archive.returncode:
            print("!! git archive HEAD failed; falling back to the files on disk")
            return checks(argv)
        subprocess.run(["tar", "-x", "-C", tmp], input=archive.stdout, check=True)
        ROOT = Path(tmp)
        return checks(argv)


def checks(argv: list[str]) -> int:
    py = sys.executable
    ok = True
    ruff = [py, "-m", "ruff"] if subprocess.run([py, "-m", "ruff", "--version"], capture_output=True).returncode == 0 else None
    if ruff:
        ok &= run("ruff check .", [*ruff, "check", "."])
    else:
        print("!! ruff is not installed in this Python (pip install ruff); CI will run it")
        ok = False
    ok &= check_json()
    ok &= check_node()
    ok &= run("guards, release and workflow tests", [py, "-m", "unittest", "discover", "-s", "tests", "-p", "test_release_*.py"])
    modules = changed_test_modules(None)
    if modules and "--full" not in argv:
        runner = ("import sys, unittest; sys.path.insert(0, 'tests'); "
                  "r = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])); "
                  "sys.exit(not r.wasSuccessful())")
        ok &= run(f"changed tests: {', '.join(modules)}", [py, "-c", runner, *modules])
    if "--full" in argv:
        ok &= run("the whole unit suite", [py, "-m", "unittest", "discover", "-s", "tests"])
    print("\nPRE-PUSH CHECK " + ("PASSED" if ok else "FAILED: fix the lines marked !! before you push"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
