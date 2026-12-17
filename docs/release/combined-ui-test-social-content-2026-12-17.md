# Combined UI test: Social Content (erpdev.reckon.tech only), 2026-12-17

Tester: Social Content session, Claude in Chrome as Administrator, after the deploy of 76ed82b. Nothing real went out:
the only scheduled post was Instagram (by hand, no provider call) and it was cancelled. No Facebook post, no setting changed
(user language set to bn and back to en, verified).

| Area | Page or flow | Result | Evidence | Defect |
|---|---|---|---|---|
| Hub | Loads, tiles, best post, channel list | PASS | No console error; counts match the API (1 going out this week after scheduling) | |
| Hub | Channel state for Facebook | FAIL (minor) | Hub says "Connected" for Reckon CoPilot, Integrations says "Needs attention: Reconnect needed". The hub counts an enabled account, not token health (`content_studio/plan.py` line 148) | D-SC-1, not fixed |
| Composer | Create a draft, edit, copy, cancel | PASS | Draft made, edit raised the revision, copy and cancel worked | |
| Composer | Approval flow with exact revision | PASS | Wrong revision refused with "changed after you opened it"; approving revision 3 gave Approved; an edit gave revision 4, approval cleared, back to Draft | |
| Composer | Refusal before an account is chosen | PASS | "Choose where to post (which connected page or account)" on submit and approve | |
| Composer | Schedule: unapproved, past time, valid | PASS | "Approve this post first", "Choose a date and time in the future", then Scheduled (manual) | |
| Composer | Edit after scheduling warns | PASS | Banner explains approval is cleared | |
| Composer | AI caption, hashtags, ideas, repurpose | BLOCKED | Integrations shows "AI is paused: invalid x-api-key"; no scripted fake model is reachable from the browser. Writing and ideas answer "AI writing is not switched on"; hashtags answer "The AI did not give a usable answer" | |
| Composer | Plain failure messages when AI is off | PASS | All AI buttons give plain-language text, no stack or code | |
| Composer | Tone check without AI | PASS | "Checked by rules only" note | |
| Calendar | Month, week, list, channel filter | PASS | Scheduled item on the right day; filter shows only the chosen channel | |
| Calendar | Keyboard move (Alt+arrow) | PASS | Post moved one day | |
| Calendar | Mouse drag | BLOCKED | The browser tool's drag does not start HTML5 drag and drop; a synthetic drag event moved the post (PASS in that form) | |
| Library | Save caption and hashtags from a post, search, kind filter, Use, Copy, Delete | PASS | Entries listed, picture and video filters work, delete asked first and removed the entry | |
| Ideas | Plain message with AI off, add by hand, make a post from an idea | PASS | Hand idea lands under Saved; "Make a post" opens the composer with the title | |
| Performance | Empty state, sample CSV import, bad CSV, best times, channel filter | PASS | Bad file listed row errors and imported nothing; good file imported 3 rows; TikTok filter shows the empty state | |
| Performance | CSV needs Content Variant ids | FAIL (design gap) | No screen shows a variant id, so a user cannot write the file | D-SC-2, not fixed |
| Channel pages | Integrations, Social accounts list, Approval Inbox (look only) | PASS | Load with no console error; plain text | |
| Permissions | Refusal for a non-manager | BLOCKED | No non-manager test user; creating users was out of scope | |
| Bangla | All six pages, switch to bn and back | PASS | Labels are Bangla; only user data stays English; language restored to en | D-SC-3 (cosmetic): calendar month title and best-time day names stay English |
| Layout | 390 px width | PASS | Each page measured in a 390 px frame: no horizontal overflow (the browser window itself cannot be made that narrow) | |
| Keyboard | Focus | PASS (partial) | Calendar posts take focus and Alt+arrow works; heading takes focus after a move; full tab-order walk not done | |
| Console | All six pages | PASS | No console errors | |

## Defects found and fixed in this round of work (earlier today, already pushed)
Calendar showed an empty month (f8e0bb1); saving a template or ideas failed on the activity-log link (896e3b9); Performance read the wrong
fields and library picture/video filters returned nothing (329e6f6); new Bangla strings were not in bn.csv (c1e3553, 881fe8b).
These need the deploy that includes them, which erpdev already has.

## Left over on erpdev
Cancelled Content Items (5 QA posts and the CT posts) cannot be deleted: the append-only activity log points at them. Library entries,
ideas, metrics and variants were deleted.

## Re-test after 89486de (erpdev, Administrator)

| Area | Page or flow | Result | Evidence |
|---|---|---|---|
| D-SC-1 | Hub, only Facebook account has an error | PASS | State `needs_reconnect`; the row reads "Reconnect needed" |
| D-SC-1 | Throwaway working account added | PASS | State `connected`, both accounts listed |
| D-SC-1 | Throwaway account with an ended token, other account has an error | PASS | Back to `needs_reconnect`. The throwaway account (fake id and placeholder secret) was deleted; the four original accounts are unchanged |
| D-SC-2 | Composer after saving | PASS | "Code for a results file: <id>" shown under the channel's pictures |
| D-SC-2 | Import dialog | PASS | Second paragraph explains that the variant column is that code |
| D-SC-3 | Calendar in Bangla | PASS | Month title "ডিসেম্বর ২০২৬", weekday heads in Bangla |
| Bangla | Hub in Bangla | PASS | Channel row reads "আবার সংযোগ করতে হবে" |
| Regression | All six pages, English | PASS | Hub, calendar, composer, library, ideas, performance load, show the expected text, no console errors |

Note: the Administrator language is shared with the other testers and was switched under me twice during the run. I set it to bn only for the Bangla checks and left it at en afterwards. The retest post was cancelled (cannot be deleted, the activity log links it).
