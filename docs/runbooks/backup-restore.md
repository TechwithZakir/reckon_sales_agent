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

## Pre-flight, 2026-12-18 (read-only, over SSH; nothing changed)

| Check | Result |
|---|---|
| Disk | 61 GB, 26 GB used, 36 GB free (42 %); memory 7.9 GB, 6.4 GB available. Enough: a restore needs about 3 times the backup size (about 18 MiB) |
| Backup schedule | bench auto backup every 6 hours for all sites (`0 */6 * * *`, log `logs/backup.log`), plus one before every deploy. So the worst-case data loss for a database fault is about 6 hours (RPO), better than the 24 hours proposed |
| erpdev backups | 10 database backups kept, newest `20261218_002118` (5.7 MiB), folder 57 MB |
| distribution (production) backups | 3 database backups kept, newest `20261218_002122` (5.2 MiB), folder 16 MB. Only 3 are kept, so the weekly offsite copy matters |
| Site config backups | each backup has a `site_config_backup.json` beside it (about 1 KB). It holds the site's `encryption_key`, so treat that folder as secret and never copy it into the repo, chat or Drive |
| Leftover drill sites | none |
| Bench | 5.31.0 |

Not yet decided: where the weekly offsite copy goes (owner).

Drill log: _the restore drill itself has not been run yet._
