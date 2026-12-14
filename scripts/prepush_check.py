"""Fast checks to run before every push (the same things CI's unit job fails on, in about 30 seconds).

    python scripts/prepush_check.py          # ruff, JSON, node --check, hooks/patches/DocType guards, release tests,
                                             # and every test file you changed or added
    python scripts/prepush_check.py --full   # the whole unit suite as well (about 4 minutes)

Then push, and run `python scripts/ci_status.py --wait`. Exit code 0 means nothing here would fail CI's unit job.
It cannot run the Frappe v16 bench job (install, migrate, smoke test); that only runs on GitHub.
"""
from __future__ import annotations

import glob
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def run(label: str, cmd: list[str]) -> bool:
    print(f"== {label}", flush=True)
    done = subprocess.run(cmd, cwd=REPO)
    if done.returncode:
        print(f"!! {label} FAILED", flush=True)
    return done.returncode == 0


def git_lines(*args: str) -> list[str]:
    try:
        out = subprocess.check_output(["git", *args], cwd=REPO, text=True, stderr=subprocess.DEVNULL)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    return [line for line in out.splitlines() if line.strip()]


def changed_test_modules() -> list[str]:
    paths = set(git_lines("diff", "--name-only", "HEAD")) | set(git_lines("ls-files", "--others", "--exclude-standard"))
    upstream = git_lines("diff", "--name-only", "@{upstream}...HEAD")
    paths |= set(upstream)
    return sorted(Path(p).stem for p in paths if p.startswith("tests/test_") and p.endswith(".py") and (REPO / p).is_file())


def check_json() -> bool:
    print("== JSON files under reckon_sales_agent/", flush=True)
    bad = []
    for path in glob.glob(str(REPO / "reckon_sales_agent" / "**" / "*.json"), recursive=True):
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
    files = [f for f in git_lines("ls-files", "*.js", "--cached", "--others", "--exclude-standard") if (REPO / f).is_file()]
    print(f"== node --check on {len(files)} .js files", flush=True)
    failed = [f for f in files if subprocess.run([node, "--check", f], cwd=REPO).returncode]
    return not failed


def main(argv: list[str]) -> int:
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
    modules = changed_test_modules()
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
