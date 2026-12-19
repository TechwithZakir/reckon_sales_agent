# Release readiness: December 2026

Written 2026-12-17 by the lead session. Target: release this month. Status is taken from the CHECKLIST, the test
reports in `docs/` and what was deployed and checked on erpdev (sandbox) and production. Update this file after the
combined browser test and after each deploy.

Legend: DONE (built, tested, deployed and seen working), BUILT (code and tests done, not proven with a real outside
account), BLOCKED (waits for the owner, a key or Meta), OPEN (work not finished).

## 1. Summary

| Area | State | Note |
|---|---|---|
| Platform (Company tenancy, permissions, approvals, budgets) | DONE | Tenant matrix and security suites in CI; 5,204 tests, CI green (#545) |
| LangGraph runtime | DONE | Runs, pauses, resumes, recovers on erpdev |
| Google Drive media storage | DONE (Testing mode app) | Real consent and upload verified; the Google app is still in Testing, see 3 |
| Media Studio (images) | BUILT | Verified with the fake image provider; no real image key yet |
| Video and voice | BUILT | Verified with fake providers and real FFmpeg; no video vendor key (Google Veo adapter off until a key is set) |
| Canva | OPEN / BLOCKED | Adapter built on fakes; real use waits on the Canva gate answer (see canva-gate.md item 6.1) |
| Publishing through approval | BUILT | Real channels need keys and app reviews |
| Lead Agent and Save to Reckon extension | BUILT | Deployed; extension needs loading and a test in the owner's Chrome |
| Conversations (inbox, rules, hours, rating, privacy, Bangla, phone width) | DONE | Browser tested on erpdev, defects fixed and re-tested |
| Help Center and Support assistant | BUILT | Works with the scripted model; the live Claude check waits for a valid Anthropic key |
| WhatsApp (our own account) | DONE | Real send and receive tested on production; auto-reply off by choice |
| WhatsApp per customer (Embedded Signup) | BUILT | Deployed 2026-12-16; real Meta flow not tested; needs the Meta items in 3 |
| Social Content Agent | BUILT | Six pages and AI skills deployed; real posting needs platform credentials; two Facebook test posts exist |
| Security hardening | MOSTLY DONE | F-4, F-5, F-8, F-9 fixed (CI #467); F-3, F-6, F-7 being fixed; webhook signature hook waits for the Meta app secret |
| CI | DONE | Green on every recent commit; pre-push check guards main |

## 2. Done

- Phases 0 to 4 of the blueprint: audit, ADRs, contracts, runtime, Drive storage, Media Studio, video and voice.
- Conversations: web chat widget, inbox, labels, teams, macros, rules, working hours, answer-time policies, customer
  rating, data export and delete, Help Center with a plain editor, Bangla, keyboard use, 390 px and 768 px widths.
- WhatsApp inside the Conversations inbox for our own account: one inbox, delivery states, templates, 24-hour rule,
  assistant auto-reply per inbox (off by default, dry run on).
- Per-customer WhatsApp package (connect, reconnect, per-Company token, webhook routing, per-Company sending): code on
  production behind a migrate; our shared account behaves as before.
- Lead capture analysis, bulk import, entity resolution, review queue, Bangladesh data-protection workflow, prospect map,
  territory (see `docs/lead-agent/`).
- Social Content: calendar, composer, library, ideas, performance, AI skills, channel adapters (fake-tested).
- Backups before every deploy, with the paths recorded; rollback runbook; pre-push check; CI health doc.

## 3. Pending, needs the owner (cannot be finished by the agents)

These decide whether the real-account features can go live. Everything else can ship without them.

| # | Item | Why it matters |
|---|---|---|
| O1 | Meta app secret saved in Platform Settings, then the lead wires the webhook signature check | Last open security item for WhatsApp webhooks |
| O2 | Meta App Review for `whatsapp_business_management` (pack ready), Tech Provider status, a reviewer test account, screen recording | Per-customer WhatsApp for outside customers cannot go live without it |
| O3 | Anthropic key valid on erpdev | Needed for the live Support assistant check, the 79-question eval and WhatsApp auto-reply |
| O4 | OpenAI key (images) and Google AI key (video) | Real image and video generation; otherwise these screens stay on fakes |
| O5 | Platform credentials: Telegram, LinkedIn, X, TikTok, YouTube (Meta already there) | Real posting and channels |
| O6 | Google OAuth app moved out of Testing (Google verification) | Today only test users can connect Drive; see `docs/google-app-verification.md` |
| O7 | Canva gate answer (item 6.1) | Canva stays off until answered |
| O8 | Four WhatsApp defaults, and whether auto-reply goes on | Behaviour choices for our own number |
| O9 | Wildcard DNS for Help Center sites | Without it each help center needs its own DNS record |
| O10 | Native Bangla speaker reads the new wording | Wording quality |
| O11 | Contracts approval (Phase 0 gate) and the production release approval | Formal sign-off |
| O12 | Load the extension in Chrome and test; Chrome Web Store listing (if wanted) | Extension release |
| O13 | Delete the two Facebook test posts and the old failed WhatsApp test record | Housekeeping |

## 4. Pending, build and test work

| # | Item | State |
|---|---|---|
| B1 | F-3 (key shapes in Drive error text), F-7 (provider secrets readable by role), F-6 (company in unique keys) | Sprint 6 session working |
| B2 | Combined browser test of every module after the deploy | Done 2026-12-17; page-by-page UI program done 2026-12-18 (section 8) |
| B3 | Phase 5: Canva OAuth, export as a new Drive revision, publishing integration tests | Needs O7 for the real part |
| B4 | Phase 6: load, migration, backup and restore rehearsal; failure injection on real services | Restore drill run 2026-12-19 on erpdev (counts equal, 770 modules import); rollback check, offsite copy and the 14 unreadable secrets still open |
| B5 | Blueprint 17.5 sandbox acceptance run (15 steps, `docs/release/acceptance-17-5.md`) | Auto parts pass in CI; manual steps not yet ticked and dated |
| B6 | CI hardening: secret, dependency and licence scans | Done 2026-12-18 (`docs/release/ci-scans.md`) |
| B7 | Publishing dynamic security tests | Not written |
| B8 | Real-channel checks (email, Telegram, Facebook, Instagram) | Need O5 |

## 5. What a release this month can honestly include

Can ship if B1 to B2 pass and the owner approves (O11):
Conversations desk and Help Center, WhatsApp on our own number, lead capture, Social Content with fakes and approval
rules, Media Studio and video on fakes or with the keys from O4, the per-customer WhatsApp code switched off for outside
customers.

Should not be switched on before its blocker clears: per-customer WhatsApp for outside customers (O1, O2), the live
Support assistant and WhatsApp auto-reply (O3), real posting to any platform (O5, O6), Canva (O7).

## 6. Release gates (tick when done, with date)

- [x] Security fixes deployed with backups (F-3 to F-10 closed; F-7 hardening is a decision, see 7) - 2026-12-17, 76ed82b
- [x] Combined browser test run on erpdev and re-tested after the fix deploy 89486de - 2026-12-17 (one open item, D-8; see 7)
- [x] Page-by-page UI test (navigation, events, layout, labels, Aura theme), fixed and re-tested over 5 rounds, deployed as `a0bd70b` - 2026-12-18 (section 8)
- [ ] B4 backup and restore rehearsal run
- [ ] B5 manual acceptance steps ticked
- [x] B6 scans added and green - 2026-12-18, e58856c (CI #551, Security scans #4); no real secrets or vulnerable Python packages; `e2e` Playwright 1.48.2 dev-tool advisory left as a CI warning until the pin is raised to 1.55.1 (see `ci-scans.md`)
- [ ] Owner decisions O8 and the contracts approval O11
- [ ] Production deploy with backups, smoke checks, rollback path confirmed

## 7. Combined browser test, 2026-12-17 (erpdev, Administrator, Chrome)

Four testers, one results file each in `docs/release/combined-ui-test-*-2026-12-17.md`. Defects found were fixed at once
and deployed as `89486de` (backups first, migrate clean, 8 of 8 services running), then re-tested.

| Area | First pass | Re-test after 89486de |
|---|---|---|
| Conversations and WhatsApp | 18 pass, 2 fail, 3 blocked | all 5 re-checked items pass |
| Lead Agent | 20 pass, 3 fail, 2 blocked | pass (focus rings, Bangla, 390 px overflow, merge dialog) |
| Social Content | 3 defects found | all fixed and pass (Hub reconnect state, results-file code, Bangla dates) |
| Sales Agent core | video, 390 px, keyboard focus pass | 7 of 8 pass; D-8 Agent Studio home only partly in Bangla (16 rows merged in `de36009`, funnel labels being traced) |

Real defects fixed: Help Center showed a traceback for a private or missing portal; Hub showed a dead Facebook connection as
Connected; Approval Inbox offered expired drafts; five pages and the Drive page had no keyboard focus ring; Bangla refusals
and advice lines stayed English; Review queue overflowed at 390 px; the WhatsApp templates refusal sent people to the wrong
screen; sidebar icons and a Health check item were missing.

Not tested, and why: the Chrome extension (cannot be loaded here); a non-manager login (the browser session is shared);
other Connect WhatsApp states (they change routing); the widget on a real customer site; campaign research and content
steps (need an approved template and an AI key); Canva and publishing (no desk page); live Anthropic, Google Places, Meta.

Open decisions for the owner: F-7 (moving provider secrets to a higher permission level would stop a Company manager from
entering their own keys on the settings forms; Frappe already masks them and a test shows no endpoint returns one in
clear text); the chat, rating and widget frame pages still raise bare errors for a bad key or token (CA3 lane, needs an
asset-version bump).

## 8. Page-by-page UI test program, 2026-12-17 to 2026-12-18 (erpdev, Administrator, English)

Ordered by the owner: test every page for navigation, submission, events, UI response, layout, fields, labels and the
shared Aura theme classes; list bugs; fix all; re-test; repeat until none are left. Five areas, one bug list each in
`docs/release/ui-bug-list-*-2026-12-17.md`. 130 bugs found in round 1, fixed over rounds 2 to 5, deployed in three
steps (`9b91493`, `f75fab1`, `a0bd70b`), each with backups of erpdev and production first and a clean migrate.

| Area | Found | State after round 5 |
|---|---|---|
| Conversations | 27 (+CV-028) | 25 fixed, CV-018 partly (tab not in the address), CV-014 unchanged by design |
| Social Content | 28 (+SC-029 to SC-032) | all fixed or answered; SC-014 decided, SC-015 handled by plain description, SC-017 Aura rule outside this repo, SC-022 caching not adopted (owner decision) |
| Lead Agent | 24 (+LA-025, LA-026) | all pass |
| Campaigns and lists | 26 | 21 fixed, CL-021 partly (font sizes in px), CL-012 not a bug, CL-008/013/018 lead-owned or Frappe defaults |
| Sales core | 25 | SA-001 to 008, 011, 015 to 018, 020 to 022, 025 pass; SA-009/010/012/019/023 not code bugs or not reproduced; Meetings "Book" time prompt and Frappe list icon buttons still use Frappe defaults |

Real problems found beyond wording: inbox panel collapse hid the whole panel with no way back (CV-019, SA-020/021);
HTML injection in the Library delete confirm (SC-004); a stale script tag on four pages kept old scripts in browsers, so
earlier fixes did not show (fixed by a version bump); Block and Delete acted with no confirmation; blank records could
be saved; several pages used their own colours or inline styles instead of the Aura variables.

Naming changes live now (new records only): Sales Suppression Entry `DNC-#####`, Sales Message Template `TPL-#####`.

Not tested, needs the owner or real records: data export download, "Try it", Merge, non-manager login, Bangla Home lines
stored in old summaries. Four QA4- test records on erpdev (two Media Studio jobs, two extension connections) wait for the
owner's own yes in the Sprint 6 session.
