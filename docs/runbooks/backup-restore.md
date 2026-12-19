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

Drill log:

| Date | Source | Backup | Result |
|---|---|---|---|
| 2026-12-19 | erpdev.reckon.tech | `20261219_172509` database, 5.7 MiB, taken by the drill | Restore and migrate into `restore-drill.localhost` worked; 770 modules imported, 0 failed; all 11 compared tables (Company 16, CRM Lead 7, Sales Campaign 2, Sales Conversation 15, Suppression Entry 3, Media Asset 10, Media Generation Job 11, Media Generation Usage 46, Agent Execution 4, Sales Usage Ledger 225, `__Auth` 49) equal source and restored. Drill site dropped, its archive folder, uploaded files and key copy deleted; no leftover site; disk unchanged (36 GB free). |

Findings from the 2026-12-19 drill:
- The script stopped at the secrets check because the server still ran app commit `a0bd70b`, which predates `auth_decrypt_report`; it exited before the count step and the drop, so both were done by hand (counts by read-only query, drop with `drop_wrap`). Deploy `b8641b5` or later before the next drill.
- Stored secrets: 29 rows with `encrypted = 1`; 15 decrypt, 14 do not. The live erpdev site gives the same 15 and 14, so the restore is not the cause (the drill site key equals the source key). The 14 are probably old tokens saved under an earlier key; find and re-save or delete them (owner decision). Counts only were read; no value was shown.
- `bench new-site` and `bench restore` both ask `Enter mysql super user [root]:` even with `--db-root-password`; someone must press Enter at each, so run the drill in a terminal with a person present, or add the `--mariadb-root-username root` option to the script.
- Windows OpenSSH rejects the key file's permissions; use Git's `ssh.exe` or a copy with locked-down permissions.
- Timing: the drill needed about 14 minutes by the clock (backup 17:25, drop 17:39) including waits for human input, so a restore itself is well under the 60 minute RTO target.
