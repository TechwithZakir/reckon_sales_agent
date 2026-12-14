# Runbook: rollback

When: the smoke test fails after a release, or the Health check page shows a new failure within minutes.

1. Decide quickly: fix-forward is better only when the fix is one small, tested commit.
2. `BENCH_DIR=... SITES="<site>" ./apps/reckon_sales_agent/scripts/rollback.sh` returns the code to the commit recorded
   before the release (`release-state/previous_commit`). Or name one: `TARGET_COMMIT=<sha>` from
   `release-state/known_good_commits`. It migrates, restarts and smoke tests.
3. Migrations are additive, so older code runs on the newer schema. If a patch changed or removed data older code
   needs, the code rollback is not enough: see below.
4. **When the data must go back too.** Restoring the pre-release backup discards everything written since. Get the
   owner's approval, put the site in maintenance mode, `bench --site <site> restore <backup>`, then run rollback.sh.
   Customer media is on Google Drive and is not affected by a database restore; asset rows created since are lost, so
   list them first from Drive (`rsa_tenant` app property) if the window is long.
5. After a rollback the app checkout is on a detached HEAD. Fix forward on main; `release.sh` fast-forwards from main.
6. Record what happened in the incident log (`incident-response.md`).
