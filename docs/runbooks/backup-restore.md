# Runbook: backup and restore drill

Backups are **database only**: customer media lives on each customer's Google Drive, never on the bench.

- Before every release `release.sh` runs `bench backup --compress` per site. Nightly backups are the bench's own.
- Keep the last 3 on the server; copy one weekly off the server. Never store a backup in the repository or on Drive.
- **Drill** (quarterly and after any change to the scheme): `scripts/restore_drill.sh` restores the newest backup into a
  throwaway `*.localhost` site, migrates, imports every module, compares row counts and drops the site. It refuses any
  other site name. Record: date, backup file, row counts, problems, time taken.
- Restore for real: see `rollback.md`, "When the data must go back too".
- A restored database still points at each company's Drive connection; the stored tokens are encrypted with the site's
  `encryption_key`. Back up `site_config.json` separately and securely, otherwise tokens cannot be decrypted.

Drill log: _no drill has been run yet._
