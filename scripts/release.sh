#!/usr/bin/env bash
# Release the Reckon Sales Agent to a shared bench, one site list at a time.
#
#   BENCH_DIR=/home/reckon/frappe-bench SITES="erpdev.reckon.tech app.reckon.tech" ./scripts/release.sh
#
# Order (stops at the first problem, with a message that says what to fix):
#   1. preflight: bench and app exist, working tree clean, the commit to release is on main and CI-green (you confirm)
#   2. database-only backup of every site that has the app, BEFORE anything changes
#   3. record the current commit as the rollback target (release manifest)
#   4. git pull --ff-only, bench migrate ONLY on sites that have reckon_sales_agent installed
#   5. clear cache, restart the supervisor groups, smoke test each site
#   6. write release_manifest.json (commit sha, time, sites) and, only when the smoke passes, mark the commit known-good
#
# Not for production use from a laptop and not run by CI. Never uses production secrets: the smoke test reads its
# own tokens from the environment. The first release on a site is always erpdev (sandbox); app.reckon.tech follows
# only after the sandbox smoke passes (see docs/runbooks/deployment.md).
set -euo pipefail

BENCH_DIR="${BENCH_DIR:-$HOME/frappe-bench}"
APP="reckon_sales_agent"
SITES="${SITES:-erpdev.reckon.tech}"
SUPERVISOR_GROUPS="${SUPERVISOR_GROUPS:-all}"      # e.g. "frappe-bench-web: frappe-bench-workers:"
MANIFEST_DIR="${MANIFEST_DIR:-$BENCH_DIR/apps/$APP/$APP}"
STATE_DIR="${STATE_DIR:-$BENCH_DIR/release-state}"
DRY_RUN="${DRY_RUN:-0}"

fail() { echo "RELEASE STOPPED: $1" >&2; exit 1; }
run() { echo "+ $*"; if [ "$DRY_RUN" = "1" ]; then return 0; fi; "$@"; }

cd "$BENCH_DIR" || fail "BENCH_DIR $BENCH_DIR does not exist."
[ -d "apps/$APP/.git" ] || fail "apps/$APP is not a git checkout."
mkdir -p "$STATE_DIR"

# 1. preflight
[ -z "$(git -C "apps/$APP" status --porcelain)" ] || fail "apps/$APP has local changes. Commit or discard them first."
# bench get-app names the remote "upstream"; a hand-made clone names it "origin". GIT_REMOTE overrides.
REMOTE="${GIT_REMOTE:-$(git -C "apps/$APP" remote | grep -qx origin && echo origin || echo upstream)}"
git -C "apps/$APP" fetch "$REMOTE" main
TARGET="$(git -C "apps/$APP" rev-parse FETCH_HEAD)"
CURRENT="$(git -C "apps/$APP" rev-parse HEAD)"
echo "Current $CURRENT -> target $TARGET"
if [ "${CI_CONFIRMED:-no}" != "yes" ]; then
  fail "Read CI for $TARGET on GitHub, then re-run with CI_CONFIRMED=yes. A red or missing CI result is never released."
fi
for site in $SITES; do
  bench --site "$site" list-apps | grep -q "^$APP" || fail "$APP is not installed on $site; this script never installs it."
done

# 2. database-only backup (files are on Drive, not on the bench)
for site in $SITES; do
  run bench --site "$site" backup --compress
done

# 3. rollback target
echo "$CURRENT" > "$STATE_DIR/previous_commit"
date -u +%FT%TZ > "$STATE_DIR/previous_commit_recorded_at"

# 4. update and migrate
run git -C "apps/$APP" pull --ff-only "$REMOTE" main
for site in $SITES; do
  run bench --site "$site" migrate
done

# 5. cache, restart, smoke
for site in $SITES; do run bench --site "$site" clear-cache; done
run sudo supervisorctl restart $SUPERVISOR_GROUPS
sleep "${RESTART_WAIT:-10}"
SMOKE_OK=1
for site in $SITES; do
  if ! run python3 "apps/$APP/scripts/smoke_test.py" --base-url "https://$site"; then
    SMOKE_OK=0
    echo "SMOKE FAILED on $site. Roll back with scripts/rollback.sh (docs/runbooks/rollback.md)." >&2
  fi
done

# 6. manifest
NOW="$(date -u +%FT%TZ)"
printf '{"commit": "%s", "released_at": "%s", "sites": "%s", "smoke_passed": %s}\n' \
  "$TARGET" "$NOW" "$SITES" "$([ "$SMOKE_OK" = 1 ] && echo true || echo false)" > "$MANIFEST_DIR/release_manifest.json"
if [ "$SMOKE_OK" = 1 ]; then
  echo "$TARGET $NOW" >> "$STATE_DIR/known_good_commits"
  echo "Released $TARGET. Recorded as known good."
else
  fail "Released $TARGET but the smoke test failed. NOT recorded as known good."
fi
