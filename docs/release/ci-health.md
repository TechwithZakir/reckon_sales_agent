# CI health: how every session keeps main green

Work goes straight to `main`, and several sessions push in parallel, so a red commit costs everyone and the owner gets
a failure email for it. Two scripts make that rare.

## Before you push

```
python scripts/prepush_check.py          # about 20 seconds
python scripts/prepush_check.py --full   # also the whole unit suite (about 4 minutes); use after wide changes
```

**Commit first, then run it.** It checks a clean `git archive` of HEAD, i.e. exactly the commit you are about to push, not the
files on disk. The checkout is shared by several sessions, so the files on disk hold other people's uncommitted edits
(and your own unstaged ones); a check on those passes while the pushed commit fails. `--worktree` checks the disk instead.

It runs what the CI "Lint and unit tests" job fails on: `ruff check .`, JSON validity, `node --check` on every `.js`
file, the guard and release tests, and every test file you changed or added. Use a venv that has the CI packages
(`requests beautifulsoup4 ruff pyyaml tomli anthropic pydantic langgraph google-api-python-client google-auth-oauthlib
google-genai openai`); on Python 3.10 `tomli` is needed because `tomllib` arrived in 3.11. CI runs Python 3.10, 3.11
and 3.12, so write for 3.10.

The guard tests (`tests/test_release_guards.py`) catch what used to show up only in the bench job:

| Guard | Catches |
| --- | --- |
| hooks.py dotted paths | A scheduler, doc-event, permission, override or after_migrate path that names a module or function that does not exist |
| patches.txt | An entry whose module is missing or has no `execute()`, or a duplicate entry |
| website_route_rules | A route that points at a page missing from `www/` |
| DocType JSON lint | Folder or file name not matching the DocType, wrong module, unknown fieldtype, Link or Table target that does not exist, a Table target that is not a child table, Select default not in its options, `unique` on `company` (allowed only for a one-row-per-company DocType named `field:company`), `field_order` out of step with `fields`, child table with permission rows, permission rows with no role or no right |

If a Link points at a Frappe, ERPNext, CRM or platform DocType that is not in `EXTERNAL_DOCTYPES` in that test, add it
there (this is the only reason to touch the list).

When you add a module to a reviewed inventory (SSRF outbound, tenant matrix, licence allowlist), add it in the same commit.

### The pattern behind the red runs of 15–16 December

Runs #395, #405 and #406 (commits 275685d, 1f43307, 3624d32) failed only the Python unit step: ruff was clean and one test
failed on a clean archive of each commit: `test_ui_conv_static.TestLabels.test_every_label_has_bangla` and
`test_leadqueue_api.PageFilesTests.test_every_page_string_has_a_bangla_row`. Every time, a page string was pushed
without its row in `translations/bn.csv`. `bn.csv` is edited by every session and sits uncommitted in the shared
checkout, so the rows existed on the pusher's disk but were not in the commit. A later commit added them. Run #396 failed
at "Install bench" (a network or package problem on the runner, not the code).
Prevention: commit your `bn.csv` rows with the strings, and use the clean-archive check above.

## After you push

```
python scripts/ci_status.py --wait       # waits for every run of HEAD; exit 0 green, 1 failed, 2 pending, 3 rate limited
python scripts/ci_status.py              # one look at HEAD
python scripts/ci_status.py --failing    # recent failed runs on main, with the failed job and step
```

A failure is yours to fix right away, even when another session's commit caused it: say so in the session notes and
push the smallest fix. Never skip a test or loosen a security check to get green.

### The rate limit

GitHub allows 60 unauthenticated requests an hour per IP and all sessions share it. The script therefore:

- caches every answer under the OS temp folder (`rsa-ci-status-cache`) for 90 seconds, so sessions asking about the same
  commit share one call;
- revalidates older answers with `If-None-Match`; a 304 answer does not count against the limit;
- fetches the jobs and steps only for failed runs;
- when the limit is used up, prints `GitHub API rate limited until HH:MM` and exits with code 3; the reset time is
  remembered so nobody retries before it, and a cached answer is shown (marked stale) when there is one.

**Owner:** save a read-only GitHub token (fine-grained, this repository only, "Actions: read" and "Contents: read") in
`~/.reckon_ci_token`, or set `GITHUB_TOKEN`. That raises the limit to 5000 an hour. The token is sent only to
api.github.com and is never printed, cached or committed.

## What cannot be checked before a push

The "Install, migrate and smoke-test on Frappe v16" job runs only on GitHub: a real migrate, a second migrate, the module
import check, the smoke test and the tenant scoping audit. The guard tests above cover the common causes, but always read
CI after the push.
