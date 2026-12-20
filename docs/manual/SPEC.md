# User manual program: how each module chapter is made

Goal: a complete, module-by-module user manual of the Sales Agent app. Every page and every DocType (record type) gets a
chapter with real screenshots. The same pass is a full UI test (navigation, forms, buttons, events, responses), so every bug
found is recorded (and small ones fixed). The owner reads the manual, so write for a business user, not a developer.

## Where things are
- Chapter file: `docs/manual/<chapter-id>.md`. Screenshots: `docs/manual/images/<chapter-id>/NN-short-name.png`
  (PNG, 1440 wide, keep each under about 400 KB; use `--full` only when the page really is long).
- Bugs found: `docs/manual/<chapter-id>-bugs.md` (page, steps, what you saw, fixed or not).
- Site under test: the sandbox `https://erpdev.reckon.tech` ONLY. Never production (`distribution.reckon.tech`, `app.reckon.tech`).
- Chapter ids and owners (each session edits only its own files): `core`, `find-customers`, `campaigns`, `conversations`,
  `social-content`, `media-and-approval`, `connect-and-settings`, `advanced-1`, `advanced-2`.

## How to take screenshots (the owner signs in; you never type a password)
- Helper folder: `C:\Users\User\AppData\Local\Temp\claude\s\624570917071\scratchpad\shots` (has `playwright` installed).
- `state.json` in that folder is the owner's signed-in session. It appears after the owner signs in; if it is missing, wait
  and check again every minute (up to 30 minutes) and do the writing parts meanwhile. Never print, copy, commit or share it.
- One page: `node shot.js <route> <out.png> [--full] [--wait=ms]` run from that folder. A route is the Desk path, for example
  `sales-analytics` or `app/sales-prospect`. For clicks, forms and states, write your own small Playwright script in your own
  temp folder that loads `state.json` the same way (`chromium.launch({channel:'chrome'})`, `newContext({storageState})`).
  Each script uses its own browser context, so parallel sessions do not disturb each other.
- Look at every screenshot with the Read tool before you keep it. Retake it if it is blank, cut off, shows a spinner or an
  error, or shows personal data (real people's names, phones, emails, tokens, keys, signed URLs). Use test data; if a list
  has real-looking data, crop or choose another view, or blur nothing by hand: simply do not capture it.
- Language: keep the site in English. Do not change the user's language, settings, or anything that other sessions share.

## What to write for each PAGE
1. **What it is for** (two sentences) and **who uses it** (role).
2. **How to open it** (menu path as the user sees it).
3. **Screen tour**: a screenshot, then a numbered list explaining every area, button, filter, column and field in plain words.
4. **Step-by-step tasks** (the 2 to 6 things people really do here), each with the click path and a screenshot of the result.
5. **What happens next** (what the app does after the click; where the result shows up; any approval needed).
6. **Common problems** (messages the user may see and what to do).
7. **Good to know** (limits, permissions, costs, what is sent or published and what needs approval).
Use the exact labels shown on screen. Plain language (see `docs/plain-language-ui.md`). Mark anything you could not test
as "not tested" with the reason. Never invent behaviour: if you did not see it, do not claim it.

## What to write for each DOCTYPE (record type)
Open the list view and one record (or the New form). Document: purpose, how records get created (by a person or by the
app), a **fields table** (label, what to enter or what it shows, required or not, example), statuses and what each means,
buttons and actions on the form, who can see or change it, related records, and a screenshot of the list and of the form.
Skip hidden technical fields; mention them only if a user can see them.

## UI test rules (the same pass is the test)
- Test navigation, every visible button, tabs, filters, search, sorting, forms (valid and invalid input), saving, cancel,
  back, reload, empty states, error states, phone width (390 px) for the main page of the chapter, and keyboard basics.
- Record every error, broken layout, wrong label, dead button, console error, or slow or blank panel in
  `docs/manual/<chapter-id>-bugs.md` (id, page, steps, expected, actual, severity, fixed or not).
- Small, safe page-level bugs inside your own chapter's files: fix them (tests, ruff, full unit suite OK, rebase, push,
  read CI). Anything in a lead-owned file, or large, or in another chapter's pages: record it, do not fix it.
- Lead-owned files, edited only by the lead: `hooks.py`, `constants.py`, `patches.txt`, `pyproject.toml`, `install.py`,
  shared DocType JSON, `workspace_sidebar/sales_agent.json`, `translations/bn.csv`, `docs/architecture/CHECKLIST.md`,
  `docs/architecture/contracts.md`.

## Safety rules (all sessions)
- Test data only. Name every record you create with the prefix `MAN-` plus your chapter id, for example
  `MAN-campaigns Spring test`, and list them at the end of your chapter's bug file. Delete nothing that you did not create,
  and do not delete even your own records; the owner cleans up.
- Never send a real message, email, WhatsApp, post or publish anything. Never press Send, Publish, Approve-and-send,
  Connect, Revoke, Delete (other than clearly your own draft in an unsaved form), or anything that spends money or changes
  a shared setting. If a button would do that, describe it from its label and tooltip and mark it "not pressed".
- Never enter passwords, API keys, tokens or secrets anywhere. Never create accounts or keys. Never print or log secrets.
- Do not deploy, migrate or restart anything, and do not touch production.
- Other sessions test other chapters at the same time on the same site; stay inside your chapter's pages.

## Finish
Commit only your own files (`docs/manual/<chapter-id>*.md`, `docs/manual/images/<chapter-id>/`, and any fixes), rebase
(`git pull --rebase --autostash -q origin main`), push straight to main (no PRs, never force-push), read CI with
`python scripts/ci_status.py --wait` (GitHub's shared limit may delay it; try later). Commit messages end with
`Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Report: pages and DocTypes documented, screenshots count,
bugs found and fixed, what was not tested and why.
