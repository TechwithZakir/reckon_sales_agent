#!/usr/bin/env bash
# Backup and restore drill: prove a database backup can be restored, on a THROWAWAY site (never a live one).
#
#   BENCH_DIR=... SOURCE_SITE=erpdev.reckon.tech DRILL_SITE=restore-drill.localhost \
#   DB_ROOT_PASSWORD=... ./scripts/restore_drill.sh
#
# Steps: take a fresh database-only backup of SOURCE_SITE, create DRILL_SITE, restore the backup into it, run migrate
# the app's import smoke and a stored-secret decrypt check there, compare row counts of key tables, then drop DRILL_SITE. It refuses to run if
# DRILL_SITE is a real customer site name. Run at least once a quarter and after any change to the backup scheme.
set -euo pipefail

BENCH_DIR="${BENCH_DIR:-$HOME/frappe-bench}"
SOURCE_SITE="${SOURCE_SITE:?set SOURCE_SITE}"
DRILL_SITE="${DRILL_SITE:-restore-drill.localhost}"
DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:?set DB_ROOT_PASSWORD (database root password; never put it in a file)}"
DRY_RUN="${DRY_RUN:-0}"
TABLES=("tabCompany" "tabCRM Lead" "tabSales Campaign" "tabSales Conversation" "tabSales Suppression Entry"
        "tabMedia Asset" "tabMedia Generation Job" "tabMedia Generation Usage" "tabAgent Execution" "tabSales Usage Ledger" "__Auth")

fail() { echo "DRILL STOPPED: $1" >&2; exit 1; }
run() {
  # Show the command without the database root or admin password.
  local shown="$*"
  shown="${shown//$DB_ROOT_PASSWORD/***}"
  shown="$(printf '%s' "$shown" | sed -E 's/(--admin-password )[^ ]+/\1***/')"
  echo "+ $shown"
  if [ "$DRY_RUN" = "1" ]; then return 0; fi
  "$@"
}

case "$DRILL_SITE" in
  *.localhost|*.test) ;;
  *) fail "DRILL_SITE must end in .localhost or .test so it can never be a customer site." ;;
esac
[ "$DRILL_SITE" != "$SOURCE_SITE" ] || fail "DRILL_SITE equals SOURCE_SITE."
cd "$BENCH_DIR" || fail "BENCH_DIR missing."

run bench --site "$SOURCE_SITE" backup --compress
BACKUP="$(ls -t "sites/$SOURCE_SITE/private/backups/"*-database.sql.gz 2>/dev/null | head -1 || true)"
[ "$DRY_RUN" = "1" ] || [ -n "$BACKUP" ] || fail "No backup file found for $SOURCE_SITE."

run bench new-site "$DRILL_SITE" --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$(head -c 24 /dev/urandom | base64 | tr -d '/+=')"
run bench --site "$DRILL_SITE" --force restore "$BACKUP" --db-root-password "$DB_ROOT_PASSWORD"
# The restored database holds secrets encrypted with the SOURCE site's key; give the drill site that key (value is never printed).
if [ "$DRY_RUN" = "1" ]; then
  echo "+ copy encryption_key from $SOURCE_SITE site_config into $DRILL_SITE (value not shown)"
else
  python3 - "$SOURCE_SITE" "$DRILL_SITE" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
key = json.load(open(f"sites/{src}/site_config.json"))["encryption_key"]
path = f"sites/{dst}/site_config.json"
cfg = json.load(open(path))
cfg["encryption_key"] = key
json.dump(cfg, open(path, "w"), indent=1)
PY
fi
run bench --site "$DRILL_SITE" migrate
run bench --site "$DRILL_SITE" execute reckon_sales_agent.observability.smoke.import_all
run bench --site "$DRILL_SITE" execute reckon_sales_agent.observability.smoke.auth_decrypt_report

for t in "${TABLES[@]}"; do
  a="$(bench --site "$SOURCE_SITE" mariadb -N -e "select count(*) from \`$t\`" 2>/dev/null || echo n/a)"
  b="$(bench --site "$DRILL_SITE" mariadb -N -e "select count(*) from \`$t\`" 2>/dev/null || echo n/a)"
  echo "$t source=$a restored=$b"
done

run bench drop-site "$DRILL_SITE" --db-root-password "$DB_ROOT_PASSWORD" --force
echo "Drill finished in ${SECONDS}s. Record the date, backup name, and any difference in docs/runbooks/backup-restore.md."
