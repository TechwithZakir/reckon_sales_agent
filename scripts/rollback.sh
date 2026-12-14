#!/usr/bin/env bash
# Roll the app back to the commit recorded before the last release (or a known-good commit you name).
#
#   BENCH_DIR=... SITES="erpdev.reckon.tech" [TARGET_COMMIT=<sha>] ./scripts/rollback.sh
#
# Code only. The pre-release database backup is NOT restored automatically: a restore throws away everything written
# since, so it is a separate, deliberate step (docs/runbooks/rollback.md, "When the data must go back too").
# Migrations are written to be additive, so older code runs on the newer schema; if a release changed data in a way
# older code cannot read, restore the backup by hand.
set -euo pipefail

BENCH_DIR="${BENCH_DIR:-$HOME/frappe-bench}"
APP="reckon_sales_agent"
SITES="${SITES:-erpdev.reckon.tech}"
STATE_DIR="${STATE_DIR:-$BENCH_DIR/release-state}"
SUPERVISOR_GROUPS="${SUPERVISOR_GROUPS:-all}"
DRY_RUN="${DRY_RUN:-0}"

fail() { echo "ROLLBACK STOPPED: $1" >&2; exit 1; }
run() { echo "+ $*"; if [ "$DRY_RUN" = "1" ]; then return 0; fi; "$@"; }

cd "$BENCH_DIR" || fail "BENCH_DIR $BENCH_DIR does not exist."
TARGET="${TARGET_COMMIT:-}"
if [ -z "$TARGET" ]; then
  [ -f "$STATE_DIR/previous_commit" ] || fail "No recorded previous commit. Pass TARGET_COMMIT=<known good sha> (see $STATE_DIR/known_good_commits)."
  TARGET="$(cat "$STATE_DIR/previous_commit")"
fi
echo "$TARGET" | grep -Eq '^[0-9a-f]{7,40}$' || fail "TARGET_COMMIT is not a commit sha."
git -C "apps/$APP" cat-file -e "$TARGET^{commit}" || fail "Commit $TARGET is not in apps/$APP."
[ -z "$(git -C "apps/$APP" status --porcelain)" ] || fail "apps/$APP has local changes."

FROM="$(git -C "apps/$APP" rev-parse HEAD)"
echo "Rolling back $FROM -> $TARGET"
run git -C "apps/$APP" checkout --detach "$TARGET"
for site in $SITES; do
  run bench --site "$site" migrate         # runs the older code's patches; additive schema stays in place
  run bench --site "$site" clear-cache
done
run sudo supervisorctl restart $SUPERVISOR_GROUPS
sleep "${RESTART_WAIT:-10}"
for site in $SITES; do
  run python3 "apps/$APP/scripts/smoke_test.py" --base-url "https://$site" || fail "Smoke test failed on $site after rollback."
done
printf '{"commit": "%s", "released_at": "%s", "sites": "%s", "smoke_passed": true, "rolled_back_from": "%s"}\n' \
  "$TARGET" "$(date -u +%FT%TZ)" "$SITES" "$FROM" > "$BENCH_DIR/apps/$APP/$APP/release_manifest.json"
echo "Rolled back to $TARGET. apps/$APP is on a detached HEAD: fix forward on main, then run release.sh (it fast-forwards from main)."
