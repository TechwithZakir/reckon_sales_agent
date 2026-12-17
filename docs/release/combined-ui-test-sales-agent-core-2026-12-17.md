# Combined UI test: Sales Agent core (erpdev.reckon.tech, 2026-12-17)

Tester: S6 session, Claude in Chrome, signed in as Administrator, build 76ed82b. erpdev only; nothing sent; fake provider ($0.00).
Throwaway data made: audience "UI test audience (delete me)" (1 person), picture "UI test: a bright banner for a spring sale (delete me)" (approved, saved to the company's Drive by the existing connection). Cleanup: see the last section.

| Area | Page or flow | Result | Evidence | Defect |
|---|---|---|---|---|
| Sidebar | All 112 links under "Sales Agent" (pages and lists) opened in turn | PASS | Each route resolved to its own page, no error dialog, no JS error, none empty | - |
| Sidebar | Visual: Sales Analytics, Review new leads, Conversation reports have no icon | FAIL (cosmetic) | Screenshot of the sidebar | D-5 |
| Sidebar | Health check (operations-dashboard) is not in the sidebar | FAIL | Page loads by URL only | D-3 (lead registration) |
| Home | Agent Studio home (sales-agent) | PASS | Loads, cards and counts, plain text | - |
| Health check | operations-dashboard | PASS | Loads, "Everything looks fine", cards fill | - |
| Campaigns | Campaign Studio tabs, list, New campaign step 1 (setup) | PASS | 5 goal tiles, name, language, offer | - |
| Campaigns | Step 2 audience: empty state, New audience dialog, choose one person, save | PASS | "No audiences yet. Make one to continue." then audience listed | - |
| Campaigns | Step 3 content draft asking for approval | BLOCKED | "No approved templates yet." Needs a template built and approved first; not built to avoid creating real-looking content | - |
| Campaigns | Research and evidence review | BLOCKED | Needs a real lead search and AI keys (out of scope) | - |
| Approval Inbox | List of waiting pictures | FAIL | Two pictures show a broken thumbnail: the preview call answers 417 "This draft expired. Please create it again." yet the card says "Waiting for approval" with an Approve button | D-1 |
| Approval Inbox | Approve an expired draft | PASS | Plain message "This draft expired. Please create it again."; nothing changed | - |
| Approval Inbox | Refuse as a non-manager | BLOCKED | Only the Administrator session is available; no second user was signed in | - |
| Media Studio | Make something: check the cost, Make it (fake), confirm | PASS | "Expected cost $0.00", confirm dialog, job appears under In progress as "Ready for your review" | - |
| Media Studio | Review in Your pictures, Approve with a comment box | PASS | Toast "Approved."; card changes to Approved; image still shows (read back from Drive) | - |
| Media Studio | Drive retrieve | PASS | Approved picture renders after approval | - |
| Media Studio | Edit in Canva, Post it buttons | BLOCKED | Look only; not clicked | - |
| Video Studio | Page loads, step 1 form | PASS | Loads, in Bangla too | - |
| Video Studio | Generate a video with fake providers | BLOCKED | Not run: out of time in this session | - |
| Canva | Canva page | BLOCKED | There is no separate Canva page; Canva appears only as "Edit in Canva" on pictures | - |
| Publishing | Publishing queue and webhooks pages | BLOCKED | No Desk page exists for them (no sidebar link, no Page record); only the API | - |
| Agent Studio | Agent Runs list, run view | PASS (load) | Lists test runs; opens without error; no run created | - |
| Usage | Costs and Usage | PASS | "This month 2026-12", spent USD 0.00, left USD 5.00 | - |
| Settings | Sales Agent Settings, Platform Settings | PASS (load only) | Opened, nothing read or changed | - |
| Integrations | Integrations (sales-channels) | PASS (load) | Lists channels; company list shown to platform staff | - |
| Bangla | Video Studio, sidebar | PASS with gaps | Translated. Left in English: "Notification", "Meetings", "Social Content Agent", "Collapse", "Actions" | D-2 |
| Bangla | Health check page | FAIL | Entire page English: the 42 strings are not in bn.csv | D-4 |
| Bangla | Agent Studio home | FAIL | Card texts, "YOUR PIPELINE AT A GLANCE", "Needs you first" etc. in English | D-6 |
| Mobile 390 px | All pages | BLOCKED | The browser tool cannot emulate a 390 px viewport | - |
| Keyboard focus | Dialogs | BLOCKED | Not tested | - |
| Console | Pages visited | PASS | No console errors on the pages inspected | - |

Counts: PASS 16, FAIL 5 (D-1, D-3, D-4, D-5, D-6; D-2 is a gap inside a PASS), BLOCKED 9.

## Defects
- D-1 Approval Inbox lists expired drafts as approvable with broken thumbnails (`api_v1_media.approval_inbox` or `approval-inbox.js`; S2/S5 files). Fix: leave expired items out of the waiting list, or show "This draft expired" with only a Remove button.
- D-2 Untranslated sidebar labels in Bangla: Meetings, Social Content Agent (bn.csv, lead-owned).
- D-3 Health check page is not reachable from the sidebar. Lead edit: add it to the Sales Agent sidebar and to `constants.ALLOWED_PAGES` ("operations-dashboard").
- D-4 Health check page has no Bangla. Lead edit: merge `docs/release/health-check-bn-strings.csv` into `translations/bn.csv`.
- D-5 Three sidebar items without icons (sidebar data, lead-owned).
- D-6 Agent Studio home texts not in bn.csv (lead-owned).

## Migrate warning
"Tenant users holding platform roles. Administrator (Reckon Technologies Ltd., TUA-00002): System Manager" comes from `reckon_saas_platform/tenant_security.py` line 125, added in commit 2ebf292 on 2026-10-18 ("close P0 go-live blockers in the SaaS platform"). It is two months old and only warns; no user was changed. Harmless as long as the tenant user is the platform Administrator.

## Notes
- The Administrator's language was switched to Bangla by another tester during this run; I did not change it and did not restore it.
- Not run: any production page, any deploy or bench command.
