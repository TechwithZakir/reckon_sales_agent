# Combined UI test: Sales Agent core (erpdev.reckon.tech, 2026-12-17)

Tester: S6 session, Claude in Chrome, signed in as Administrator, build 76ed82b. erpdev only; nothing sent; fake provider ($0.00).
Throwaway data made (the audience was deleted afterwards; the pictures and the test video stay as test data): audience "UI test audience (delete me)" (1 person), picture "UI test: a bright banner for a spring sale (delete me)" (approved, saved to the company's Drive by the existing connection). Cleanup: see the last section.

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
| Approval Inbox | Refuse as a non-manager | BLOCKED | Signing in as a throwaway user would sign out the shared Administrator session that the other three testers use. Covered by `test_security_api_surface` (every approval endpoint checks the manager role) and `test_security_controls` | - |
| Media Studio | Make something: check the cost, Make it (fake), confirm | PASS | "Expected cost $0.00", confirm dialog, job appears under In progress as "Ready for your review" | - |
| Media Studio | Review in Your pictures, Approve with a comment box | PASS | Toast "Approved."; card changes to Approved; image still shows (read back from Drive) | - |
| Media Studio | Drive retrieve | PASS | Approved picture renders after approval | - |
| Media Studio | Edit in Canva, Post it buttons | BLOCKED | Look only; not clicked | - |
| Video Studio | Page loads, step 1 form | PASS | Loads, in Bangla too | - |
| Video Studio | Describe, write the plan, approve, make the video (fake providers) | PASS | Step 1 to 3 shown; plan of 3 scenes (15 s); scenes went Ready, Creating, Waiting; "Your video is ready" with a player and "Approve it under Your videos". Note: "Expected cost: not shown yet" on the plan step | - |
| Canva | Canva page | BLOCKED | There is no separate Canva page; Canva appears only as "Edit in Canva" on pictures | - |
| Publishing | Publishing queue and webhooks pages | BLOCKED | No Desk page exists for them (no sidebar link, no Page record); only the API | - |
| Agent Studio | Agent Runs list, run view | PASS (load) | Lists test runs; opens without error; no run created | - |
| Usage | Costs and Usage | PASS | "This month 2026-12", spent USD 0.00, left USD 5.00 | - |
| Settings | Sales Agent Settings, Platform Settings | PASS (load only) | Opened, nothing read or changed | - |
| Integrations | Integrations (sales-channels) | PASS (load) | Lists channels; company list shown to platform staff | - |
| Bangla | Video Studio, sidebar | PASS with gaps | Translated. Left in English: "Notification", "Meetings", "Social Content Agent", "Collapse", "Actions" | D-2 |
| Bangla | Health check page | FAIL | Entire page English: the 42 strings are not in bn.csv | D-4 |
| Bangla | Agent Studio home | FAIL | Card texts, "YOUR PIPELINE AT A GLANCE", "Needs you first" etc. in English | D-6 |
| Mobile 390 px | 10 pages (Agent Studio home, Campaigns, Media, Video, Approval Inbox, Agent Runs, Usage, Health check, Integrations, Drive) in a 390 px frame | PASS | No sideways scroll on any page (page width 382 of 386). Integrations has a hidden slide-in panel off to the right, not visible | - |
| Keyboard focus | Media Studio (Tab through the form), Approval Inbox, Video, Usage, Health check, Agent Runs | PASS | Every control shows a 2 to 3 px solid ring | - |
| Keyboard focus | Google Drive page | FAIL | "Reconnect Google Drive" and "Disconnect and remove" had no outline and no shadow | D-7 (fixed, not deployed) |
| Console | Pages visited | PASS | No console errors on the pages inspected | - |

Counts after the second pass: PASS 20, FAIL 6 (D-1 and D-7 fixed in code and waiting for the deploy; D-3, D-4, D-5, D-6 applied by the lead in `1ae36a8` and waiting for the deploy to verify; D-2 was a gap inside a PASS), BLOCKED 5 (campaign content draft, research, non-manager refusal, Canva page and buttons, publishing pages).

## Defects
- D-1 Approval Inbox lists expired drafts as approvable with broken thumbnails (`api_v1_media.approval_inbox` or `approval-inbox.js`; S2/S5 files). Fix: leave expired items out of the waiting list, or show "This draft expired" with only a Remove button.
- D-2 Untranslated sidebar labels in Bangla: Meetings, Social Content Agent (bn.csv, lead-owned).
- D-3 Health check page is not reachable from the sidebar. Lead edit: add it to the Sales Agent sidebar and to `constants.ALLOWED_PAGES` ("operations-dashboard").
- D-4 Health check page has no Bangla. Lead edit: merge `docs/release/health-check-bn-strings.csv` into `translations/bn.csv`.
- D-5 Three sidebar items without icons (sidebar data, lead-owned).
- D-6 Agent Studio home texts not in bn.csv (lead-owned).

- D-7 The Google Drive page's buttons showed no keyboard focus ring. Fixed in `35f8f25` (page CSS, with `tests/test_release_ui_focus.py`).

## Fixes waiting for the combined deploy
- Server: `d6a5676` Approval Inbox leaves out expired drafts (D-1); earlier `6774195`, `9b11d6b`, `c23c420`, `6de6d7a`, `529ffd6`, `d4ac9d0` are already deployed with 76ed82b or later only if the deploy was after them: check `release_manifest.json`.
- Front end: `35f8f25` Drive page focus ring (D-7); `1ae36a8` (lead) Health check sidebar item, three icons (`trending-up`, `list-checks`, `gauge`), 82 Bangla rows. After the deploy, re-check: the icon names exist, the Health check item opens, and Bangla shows on Health check and Agent Studio home.
- No migrate is needed for any of them.

## Migrate warning
"Tenant users holding platform roles. Administrator (Reckon Technologies Ltd., TUA-00002): System Manager" comes from `reckon_saas_platform/tenant_security.py` line 125, added in commit 2ebf292 on 2026-10-18 ("close P0 go-live blockers in the SaaS platform"). It is two months old and only warns; no user was changed. Harmless as long as the tenant user is the platform Administrator.

## Notes
- The Administrator's language was switched to Bangla by another tester during this run; I did not change it and did not restore it.
- Not run: any production page, any deploy or bench command.

## Re-test after 89486de (erpdev, Administrator, Claude in Chrome)

| Check | Result | Evidence |
|---|---|---|
| D-1 Approval Inbox no longer offers an expired draft | PASS | The two broken-thumbnail pictures are gone; only a valid test video (Download, Approve, Do not approve) is listed |
| D-7 Google Drive page focus rings | PASS | Reconnect, Disconnect and remove and the other buttons now show a 3 px solid outline |
| Sidebar: Health check item opens | PASS | Click goes to `operations-dashboard`, "Everything looks fine" |
| Sidebar: icons for Sales Analytics, Review new leads, Conversation reports | PASS | Each row has a 16x16 SVG icon (the Health check row too); drawn shape not checked by eye |
| Health check in Bangla | PASS | No English sentences left on the page |
| Sidebar in Bangla | PASS | No English labels left (Meetings, Social Content Agent fixed) |
| Agent Studio home in Bangla | FAIL (D-8) | Cards translated, but the agent lane titles and the Needs-you step titles are still English (they have no rows in `bn.csv`: staged in `agent-studio-lanes-bn-strings.csv`). Funnel labels (Researched, Contacted, ...) also stay English although `bn.csv` has rows for them: likely the translation cache on the server, check after a cache clear. The activity feed lines are English log text |
| Regression: Media Studio, Video Studio, Usage | PASS | Loaded in English with no error dialog; keyboard rings unchanged |

Language was switched to bn for the check and set back to en (verified). No tab left open.
