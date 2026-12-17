# Release readiness: December 2026

Written 2026-12-17 by the lead session. Target: release this month. Status is taken from the CHECKLIST, the test
reports in `docs/` and what was deployed and checked on erpdev (sandbox) and production. Update this file after the
combined browser test and after each deploy.

Legend: DONE (built, tested, deployed and seen working), BUILT (code and tests done, not proven with a real outside
account), BLOCKED (waits for the owner, a key or Meta), OPEN (work not finished).

## 1. Summary

| Area | State | Note |
|---|---|---|
| Platform (Company tenancy, permissions, approvals, budgets) | DONE | Tenant matrix and security suites in CI; 5,061 tests, CI green |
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
| B2 | Combined browser test of every module after the deploy | Queued after the deploy |
| B3 | Phase 5: Canva OAuth, export as a new Drive revision, publishing integration tests | Needs O7 for the real part |
| B4 | Phase 6: load, migration, backup and restore rehearsal; failure injection on real services | Runbooks exist; the real rehearsal is not yet run |
| B5 | Blueprint 17.5 sandbox acceptance run (15 steps, `docs/release/acceptance-17-5.md`) | Auto parts pass in CI; manual steps not yet ticked and dated |
| B6 | CI hardening: secret, dependency and licence scans | Not yet added |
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

- [ ] Security fixes deployed with backups (F-3 to F-10 closed)
- [ ] Combined browser test passed on erpdev after the deploy
- [ ] B4 backup and restore rehearsal run
- [ ] B5 manual acceptance steps ticked
- [ ] B6 scans added and green
- [ ] Owner decisions O8 and the contracts approval O11
- [ ] Production deploy with backups, smoke checks, rollback path confirmed
