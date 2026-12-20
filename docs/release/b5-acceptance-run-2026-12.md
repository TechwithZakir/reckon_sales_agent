# B5 manual acceptance run (blueprint 17.5), browser part

Run date: 2026-12-19. Site: sandbox `https://erpdev.reckon.tech` (never production). Company: Reckon Technologies Ltd.
Signed in as the System Manager in the owner's Chrome. Sending is switched off on this site, so nothing could be sent
or posted, and nothing was. Procedure: `docs/release/acceptance-17-5.md`.

## Result per step

| # | Step | Result | Date | Evidence (plain words) |
|---|------|--------|------|------------------------|
| 1 | User creates a campaign | **Pass** | 2026-12-19 | Campaign Studio wizard (Setup, Audience, Content, Schedule and review) created `B5-Acceptance campaign` (CAMP-01616). It shows "Pending Approval" with the message "Created and submitted. A manager approves it before anything is sent." The wizard needed an audience and an approved template first, so I made those too (see list). |
| 2 | Research Agent discovers and researches prospects | **Fail (blocked by site setup)** | 2026-12-19 | Find customers, Smart Sources, 5 leads (the slider minimum), job SDJ-001618 ended "Failed": "not_permitted: Every lead source failed. Last: No Brave Search API key is configured." 0 new leads, 0 searches done. CSV Import is not enabled on the site and turning it on is a settings change, so I did not. Needs the owner to put the Brave key on erpdev, then re-run. See bugs B5-BUG-1. |
| 3 | User reviews research evidence | **Pass (on an existing prospect)** | 2026-12-19 | Because step 2 produced no leads, I used an existing researched prospect, Aristopharma Ltd. "Where this came from" lists website, phone, email, name, city and industry with the source of each; the research report SRR-001458 lists 12+ facts with confidence. "How sure" shows "Not recorded" for every row (see B5-BUG-3). |
| 4 | Content Agent prepares campaign content | **Partial pass** | 2026-12-19 | The draft (template `B5-Test template`, TPL-01615) opens in the builder. It cannot be approved until it has a subject, and the campaign cannot send until a manager approves it. The AI drafting and the "Check content" claim check could not run: "The AI service did not accept the key." So the approval gate is confirmed, the AI-written draft is not. See B5-BUG-2. |
| 5 | Media Agent generates a creative | Not run, needs owner | - | Needs a provider key and a generation spend decision. |
| 6 | Output is uploaded to the customer's Drive | Not run, needs owner | - | Needs the connected Google Drive account. |
| 7 | Frappe stores the correct Drive reference | Not run, needs owner | - | Needs a Drive file to compare with. Note: all 5 "pending approval" Media Assets on this site have an empty Drive file id. |
| 8 | User approves the asset | **Not run** | 2026-12-19 | The Approval Inbox opens and says "Nothing is waiting for you" (0), so there was nothing to approve. A non-manager refusal was not tested: no test-user password is available to me (users such as `rai-demo-a-staff1@example.com` exist). Needs the owner, after steps 5 and 6. See B5-BUG-4 for an inconsistency. |
| 9 | Canva editing | Not run, needs owner | - | Needs a Canva development account. |
| 10 | Canva export stored as a new Drive revision | Not run, needs owner | - | Needs Canva and Drive. |
| 11 | Engagement and analytics available | **Partial pass** | 2026-12-19 | Sales Analytics loads (leads found 62, qualified 4, pipeline, sources, channels, segments) and lists `B5-Acceptance campaign` (Pending Approval, 0 members, 0 sent). No campaign has been sent on the sandbox (sending is off), so "shows the sent campaign" cannot be proven yet. |
| 12 | Tenant isolation | **Not run, needs owner** | 2026-12-19 | Needs a sign-in as a second company's user (for example `rai-demo-b-admin@example.com`) to open company A's asset, job or file by id. I do not have or enter passwords. The Administrator account sees all companies, so it proves nothing. CI tenant tests cover this in code. |
| 13 | Usage and cost recorded | **Partial pass** | 2026-12-19 | The failed discovery job (SDJ-001618) created 0 leads and the "Leads this month" counter stayed at 53 / 1,000, which matches. The failed content check wrote 1 "AI Call" row in the usage ledger for CAMP-01616 (period 2026-12), even though the AI service refused the call (B5-BUG-2). Comparison with the provider's dashboard needs the owner. |
| 14 | Temporary files cleaned | **Not run, needs owner** | 2026-12-19 | The scratch folder is a directory on the server (`rsa_scratch_root`, default under the system temp folder). It cannot be seen from the browser, and I did not log in to the shared server. The Health check page has no line for it. Needs a server check after step 5. |
| 15 | Failed jobs can be recovered | Not run, needs owner | - | Needs Drive revoke and reconnect. |

Summary: pass 1, 3 (existing data); partial 4, 11, 13; fail 2; not run 5-10, 12, 14, 15 (and 8 not exercised).

## Records created (all named B5-; delete later, I deleted nothing)

| Kind | Name | Id |
|------|------|----|
| Campaign | `B5-Acceptance campaign` (Pending Approval, 1 step, never sent) | CAMP-01616 |
| Audience | `B5-Test audience` (one existing record, "QA WhatsApp Tester") | shown in Campaign Studio, Audiences |
| Message template | `B5-Test template` (Approved) | TPL-01615 |
| Lead search profile | `B5-Test profile` | in Find customers, saved profiles |
| Discovery campaign | `B5-Discovery test` (failed, 0 leads) | job SDJ-001618 |
| Usage ledger | 1 "AI Call" row for CAMP-01616 | dated 2026-12-19 |

The audience points at an existing test record; no real customer data was added or changed.

## Bugs and findings

- **B5-BUG-1 (Find customers, high for release).** Steps: Find customers, Smart Sources shows green "Ready", pick a business type, Save, Review and launch, Start discovery. Saw: the job fails with the raw text "not_permitted: Every lead source failed. Last: No Brave Search API key is configured." Two things to fix: Smart Sources should not say "Ready" when no key exists, and the failure should be plain language ("No search key is set up. Ask your administrator."). Setting the key is the owner's job. Also the "Leads to find" slider cannot go below 5, which is fine, but a "small test" is not possible below that.
- **B5-BUG-2 (AI key, high for release).** Campaign Studio, open a campaign, "Check content". Saw: "AI claim check could not run: The AI service did not accept the key. Ask your administrator to check it in Integrations." Yet Find customers shows "AI assist on" and "Anthropic (Claude)". Either the Anthropic key on erpdev is wrong or expired, or "AI assist on" does not test the key. The failed call was still counted as 1 AI call in the usage ledger. Owner needs to check the key; a failed call should probably not be counted.
- **B5-BUG-3 (Where this came from, low).** The "How sure" column says "Not recorded" for every row, and the source reads "From brave llm context (limited keeping time)", with the raw source name.
- **B5-BUG-4 (Approval Inbox vs Analytics, medium).** Sales Analytics says "5 creatives are waiting for approval; the oldest has waited 122 hours", and 5 Media Assets are in `pending_approval` for Reckon Technologies Ltd., but the Approval Inbox shows 0 waiting. Likely because those assets have no Drive file id, so the inbox hides them while analytics counts them. Either show them with a "not saved to Drive yet" note or stop counting them.
- **B5-BUG-5 (Health check, low).** "Everything looks fine" is shown while "Background work: 19 failed" is listed.
- **B5-BUG-6 (page load, low).** Several pages (Message templates, Campaigns after navigation) show a blank panel for 2 to 4 seconds before content appears.
- **Note on typing.** While typing into a modal that had not taken focus, the keystrokes opened a "System Console" popup. I closed it; nothing was run.

## Fix status (2026-12-20, pushed to main; not yet deployed to erpdev)

| Bug | Status | What changed |
|-----|--------|--------------|
| B5-BUG-1 | **Fixed in code** | Smart Sources shows "Needs a search key" (not "Ready") when every switched-on source lacks a key, with the plain reason on the card. A failed job says "No search key is set up yet ... Ask your platform administrator ..." instead of the raw text. Keys are never shown or logged. The owner still has to enter the Brave key. |
| B5-BUG-2 | **Fixed in code** | The badge says "AI assist on" only when a key is set and the provider has not refused it; otherwise "AI key not accepted" or "AI needs a key". A call the AI account rejects (bad key, no credit) removes its "AI Call" ledger row. The badge cannot know a key is valid before a call, so a wrong key shows "on" until the first refusal, then flips for an hour. |
| B5-BUG-3 | **Fixed in code; cause of the 19 failed jobs not found** | The alert limit for failed background jobs was 20, so 19 stayed silent; it is now 0, and the page no longer says "Everything looks fine" when jobs failed or errors were logged. erpdev did not answer from this machine (timeout, likely VPN or IP limits), so the Error Log could not be read. Open `/app/error-log` and the RQ Failed Job list on erpdev to read the cause. |
| B5-BUG-4 | **Fixed in code** | Cause: Analytics counted every waiting version, the Approval Inbox hides versions with no Drive file and no draft file left (expired drafts cannot be previewed). Analytics now uses the inbox's own test, so both agree. The 5 stuck assets still need an owner decision (reject or regenerate). |
| B5-BUG-5 | **Explained, wording fixed** | Discovery never saves a confidence value for fields found by a lead source (only enrichment does), so "Not recorded" was true, not a display bug. The label is now "Not checked yet" and source names read plainly (for example "a web page found by search (Brave)"). Research or enrich a prospect to get percentages. |
| B5-BUG-6 | **Fixed in code** | Message templates, Sales Analytics, Channels, Setup, Health check and Review show a "Loading…" message with a pulsing placeholder (Aura variables, no hex, respects reduced motion). |

No migration needed. Bangla rows: `translations/b5_bn.csv` (staging; the lead merges into `bn.csv`).
