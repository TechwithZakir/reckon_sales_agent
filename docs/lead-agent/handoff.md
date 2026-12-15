# Hand-off from approved leads to campaigns (OH1)

The campaign engine already enrols every approved prospect that matches a campaign (`campaigns/engine.py::build_members`). Two things were added.

1. **Data-protection stop.** `engine.eligibility` now asks `dataprotection.service.check_outreach`. A "block" (do-not-contact, suppressed, or a policy
   that blocks sole traders or out-of-country contacts) makes the member Ineligible with the reason. A "warn" does not stop anyone. If the check
   cannot run, the prospect is held back and the error is logged.
2. **Hand-pick.** `campaigns/handoff.py` with `api_v1_handoff.get_handoff_preview` (GET, viewer) and `hand_off_prospects` (POST, manager):
   add chosen prospects to a campaign as members. Rules: the Company comes from the logged-in user; the prospect and the campaign must both belong to
   it; the same person is never added twice (idempotency key `campaign:prospect`); ineligible people are recorded as Ineligible with the reason;
   pilot campaigns refuse (they must use their own audience so limits and hold-out apply); if the campaign was already approved and now has more
   members than approved, it goes back to approval. Nothing is sent: drafting and sending still follow the campaign's approval and the policy.

For the lead: a "Add to campaign" bulk button in the review queue (`page/sales_review`) that calls these two methods; no migration needed.
