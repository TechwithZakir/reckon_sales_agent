# advanced-2 bugs and notes

Site: erpdev.reckon.tech (sandbox). Tested as System Admin on 2026-12-20, Chrome, 1440 px and 390 px.
No JavaScript console errors appeared on any tested page. The only server errors were the expected 417 replies when a
save was refused on purpose.

| id | page | steps | expected | actual | severity | status |
|---|---|---|---|---|---|---|
| ADV2-01 | All Advanced lists except Lead scores | Open Background tasks, Facts, Social posts and so on | Page title equals the menu name (as "Lead scores" does) | Title shows the technical name ("Sales Discovery Job", "Sales Social Post"...) | low | not fixed (needs a list script per DocType, a wider UI change) |
| ADV2-02 | Scoring rules, save | Qualify 30, Review 50, Save | Plain-language message | "Thresholds must satisfy 0 <= review <= qualify <= 100." (formula, not plain; the Bangla file already uses plain wording) | low | **fixed** in `1ef4a87`: new English text "The Review Threshold cannot be higher than the Qualify Threshold, and both must be between 0 and 100." with its Bangla row in `bn.csv` |
| ADV2-03 | Background tasks, New form | Open New | No Cancel Job button on an unsaved task | "Cancel Job" showed (default status Queued) | low | **fixed** in `sales_discovery_job.js` (`!frm.is_new()`), test in `tests/test_manual_adv2_fixes.py` |
| ADV2-04 | Lead scores list at 390 px | Open the list on a phone | Prospect name visible on each card | Cards show ID, Result and Fit Score, the Prospect (the useful name) is missing | medium | not fixed (mobile list layout) |
| ADV2-05 | Lead source settings list | Open list | Unique names | "Demo data" and "Demo Data" (same fixture type) both exist | low | data, not code; owner to clean |
| ADV2-06 | Sales Agent Platform Settings | Open it | "Advanced" group item highlighted in the sidebar | The **Home** item is highlighted instead | low | not fixed (sidebar file is lead-owned) |
| ADV2-07 | Activity log, Usage and limits, Background tasks, Lead scores, forms | Open a record as System Manager | Audit and meter records not editable | All fields are editable and Save is shown (Admin, Manager and User are read only by permission) | low (security note) | not fixed; consider read-only fields for audit rows |
| ADV2-08 | System lists | Open Activity log, Usage, Provider usage, Background tasks | No "Add ..." button on records only the app writes | "Add Sales Usage Ledger" and similar buttons shown to platform staff | low | not fixed |
| ADV2-09 | Social account list | Open list | One status column | Both a status label (Enabled/Disabled) and an Enabled tick column show the same fact; the same on Lead sources | low | not fixed |
| ADV2-10 | Lead scores records | Open an older record | Profile and Profile Version filled | Profile empty and Profile Version 0 on older records | info | old data |
| ADV2-11 | Social post (Failed) | Open a Failed post | Retry path is clear | "Submit for Approval" and "Publish Now" both show on a Failed post; unclear which to use. Not pressed | low | not fixed, needs product decision |
| ADV2-12 | Scoring rules | Look at the Weights heading | Save enforces "total 100" | Heading says "Weights (total 100)" but save only requires a positive sum | low | not fixed |

Also noted: a floating "Conversations" button covers the bottom-left of every page and overlaps list rows and form
content on short screens (hidden in the screenshots only). Fixed 2026-12-23: the button is gone.
The spec's route `app/<doctype>` returns "Page app not found" on this site; the working path is `/desk/<doctype-slug>`.

## Test records created (do not delete other people's records; the owner cleans up)

- Sales Knowledge Item `8ak1nqaqar`: "MAN-advanced-2 test fact" (Draft)
- Sales Social Post `8cv2lqlc4t`: "MAN-advanced-2 test post" (Draft)
- Sales Source Connector `8fd2m4amge`: "MAN-advanced-2 test connector" (disabled, fixture)
- Added for the light-theme retake (all Draft, nothing sent or published):
  - Sales Knowledge Item `3bdttl5bme` "MAN-advanced-2 opening hours", `3do0ebscgm` "MAN-advanced-2 delivery promise", `3g3b0dqkuu` "MAN-advanced-2 support contact"
  - Sales Social Post `3ifp2rm7bp` "MAN-advanced-2 test post two", `3ksjfifn4j` "MAN-advanced-2 test post three"

Nothing else was saved. Refused saves (empty facts, empty social account, empty background task, bad thresholds) created nothing.

## Light theme retake
All 33 screenshots were retaken in the light theme. No new contrast problems found (the greyed-out "Enabled" tick boxes for disabled sources and accounts are faint but readable). The signed-in user and the floating Conversations and Ask AI buttons are hidden in every image.
