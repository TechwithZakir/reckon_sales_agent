# Runbook: deployment

Shared bench over SSH (2 CPUs, two sites): `erpdev.reckon.tech` is the sandbox, `app.reckon.tech` is production.
The scripts are in `scripts/`. They are written, reviewed and tested for structure, but have **not been run**; do the
first run on the sandbox with `DRY_RUN=1`.

1. **CI is green for the commit.** Read GitHub CI for the exact commit (unit, secrets, dependencies, bench). A red or
   missing result stops the release. Never call a failure environment noise.
2. **Sandbox first.** On the server, as the bench user:
   `BENCH_DIR=... SITES="erpdev.reckon.tech" CI_CONFIRMED=yes ./apps/reckon_sales_agent/scripts/release.sh`
3. The script: preflight, database-only backup of each site with the app, records the current commit as the rollback
   target, `git pull --ff-only`, `bench migrate` only on sites that have the app, clear cache, restart supervisor, smoke
   test, write `release_manifest.json`, record the commit as known good only if the smoke passed.
4. Look at the Health check page (Operations Dashboard) on the sandbox. Wait at least one scheduler cycle.
5. **Production** only after the sandbox is healthy: same command with `SITES="app.reckon.tech"`.
6. Disk: check `df -h` before a release (backups grow the disk; see the production-server notes). Keep the last 3 backups.

Never: force-push, use production secrets from a laptop, release with local changes in `apps/reckon_sales_agent`.
