# B4 plan: backup and restore rehearsal

Written 2026-12-18 by the lead. Gate B4 in `release-readiness-2026-12.md`. Nothing here has been run yet.

## What we are proving
1. A database backup of a real site can be restored into an empty site and the app comes up (migrate clean, every module
   imports, key tables have the same row counts).
2. We know how long it takes (the target time the runbook must name) and who approves a real restore.
3. Stored tokens still decrypt after a restore (needs the source site's `encryption_key`).
4. The rollback path in `docs/runbooks/rollback.md` ("When the data must go back too") is real, not only written.

## Rules for this rehearsal
- Source is **erpdev** (sandbox) only. The project rule is: no production customer data outside production. A restore of
  a production backup is not rehearsed on another site; production is proven by confirming that its nightly and
  pre-deploy backups exist, are non-empty and are listed (file name, size, age), nothing more.
- Target is a throwaway `restore-drill.localhost` site, which the script refuses to name anything else. It never touches
  erpdev or production data.
- Same VM and same bench as production, so: check `df -h` first (the disk was 96 % full in November; a restore needs
  about 3 times the backup size), run in a quiet window, and tell the other sessions the bench is in use.
- The database root password is typed by the owner in their own shell. I never see or enter it.

## Steps
| # | Step | Who | Done when |
|---|---|---|---|
| 1 | Check the script before use: table names in `restore_drill.sh` (`tabMedia Asset`, `tabMedia Job`, `tabMedia Usage`, `tabAgent Execution`) match real DocType names; add Sales Lead, Conversation, Sales Campaign and Sales Suppression Entry counts; copy the source `encryption_key` into the drill site config before the restore | lead session (script edit, tested with `DRY_RUN=1` locally) | dry run prints the intended commands |
| 2 | DONE 2026-12-18 (result in `backup-restore.md`). Pre-flight on the server: `df -h`, backup list for erpdev and distribution (name, size, age), scheduler backing up nightly | devops session over SSH, read-only | list recorded in the drill log |
| 3 | **DONE 2026-12-19** Run `restore_drill.sh` for erpdev with a stopwatch | owner starts it with the DB root password in their shell, or runs the script's paste-ready command | script ends with "Drill finished"; time recorded |
| 4 | **DONE 2026-12-19 (counts equal; 14 of 29 stored secrets already unreadable on the live site)** Compare counts, open the drill site once (Administrator login not needed: run the import smoke and a `frappe.get_all` count) and confirm one encrypted field (Drive or Meta token on a test Company) decrypts | devops session | counts equal, token reads |
| 5 | **DONE 2026-12-19** Drop the drill site (the script does this); confirm the site folder and database are gone and disk is back | devops session | `bench list-sites` clean |
| 6 | Rollback proof, paper only: read `rollback.md` against the real deploy we just did (`a0bd70b`): backup paths, commit to return to, which sites need a restore, who approves | lead | runbook edited with the real paths and the named approver |
| 7 | Offsite copy: copy one backup off the server (owner chooses where) and restore its checksum; never into the repo or Drive | owner | location and date written down |
| 8 | Write the result in `backup-restore.md` drill log and tick B4 in the readiness doc | lead | pushed to main, CI green |

## Targets to confirm with the owner
- Time to restore (RTO): proposal under 60 minutes for a database of about 6 MiB today; record the measured time first.
- Backup age at worst (RPO): nightly, plus one before every deploy; proposal 24 hours.
- Approver for a real production restore: the owner.

## Risks and how they are handled
- Disk fills during restore: pre-flight check, stop if less than 3 times the backup size is free.
- Restore script drops the wrong site: it only accepts `*.localhost` or `*.test`, and refuses when it equals the source.
- Backups hold personal data: the drill site is dropped at the end; no backup file is copied into the repo, chat or Drive.
- Production restart or migrate side effects: the drill never runs migrate on a live site, only on the drill site.

## Needs from the owner
1. A yes to run step 3 on the shared bench (about 15 minutes, in a quiet moment).
2. The DB root password typed in their own shell for step 3 (never given to an agent).
3. Where the offsite copy should go (step 7) and the RTO/RPO targets above.
