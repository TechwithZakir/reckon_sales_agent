# LA-ELIG: campaign member eligibility refresh

`campaigns/eligibility_refresh.py` re-checks a prospect's members in campaigns that are not completed. It never sends anything; it only sets the member's status and the plain-language `eligibility_reason`.

- Active or waiting member who stops qualifying (not approved, do-not-contact, suppressed, data-protection block, no reachable channel): becomes Ineligible, email and phone cleared, reason shown.
- Ineligible member who now qualifies: becomes Active again.
- Completed, Stopped, Converted and Holdout members are never touched.
- `decide()` and `plain_reason()` are pure. English reasons are translated with `_()`; Bangla is in `translations/leadelig_bn.csv` (new file, not `bn.csv`; the lead merges or loads it).

## Already wired (no lead file edited)
- `campaigns/suppression.suppress()` re-checks matching prospects after a new opt-out.
- `autopilot.auto_approve` re-checks after an automatic approval.

## Lead action: one hook line
Manual review, consent and contact edits go through `doc.save`, so add to `hooks.py` (after the other `doc_events` lines):

```python
doc_events["Sales Prospect"]["on_update"] = "reckon_sales_agent.campaigns.eligibility_refresh.on_prospect_update"
```
(If `doc_events["Sales Prospect"]` does not exist yet, use `doc_events["Sales Prospect"] = {"on_update": "..."}`.) The hook queues a short background job only when review status, do-not-contact, email, phone, website, SMS/WhatsApp consent or contactability changed. Writes made with `db_set` / `frappe.db.set_value` skip doc events; call `refresh_quietly(prospect_name)` from those paths if they must refresh too.

### Direct `do_not_contact` writes now refresh (done)
Each place that sets `do_not_contact` with a direct write calls `refresh_quietly(prospect)` right after it, so the member of an open campaign is made Ineligible at once instead of waiting for the next save:
- `api_public.person_unsubscribe` (public API unsubscribe),
- `providers/sms.receive` (the lead texts STOP),
- `api_conversations.block` (Block or unblock a lead in Conversations),
- `agents/compliance` daily fix (a lead found on the suppression list).
`tests/test_dnc_refresh_and_wording.py` checks the order (write, then refresh) and that no direct `do_not_contact` write is left without a refresh. `discovery/runner.py` sets the flag on a document before its first save and `dataprotection/erasure.py` rejects the prospect, so they are not direct-write paths.

## Security
Members are matched on the prospect's own Company; the campaign Company must match. Failures are logged and never block the caller. No provider call, no send, no new permission.
