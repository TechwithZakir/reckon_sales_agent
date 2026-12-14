# Skill: save a business by reference (Save to Reckon)

Use when a person wants to keep the business they are looking at (a Google Maps page or any website) as a lead, or asks
whether it is already in their list. API contract: `docs/lead-agent/leadcapture-api.md`.

1. Check the switch: the Company setting "Save to Reckon" is off until the owner turns it on, and needs the Company's own
   Google Places key for the "find the place" step. Typing a business in by hand always works.
2. Create a connection on the token page (Desk). The `rsl_...` token is shown once; later the page can only switch it off.
3. Before saving, call `lookup` (free, local): it says who saved the business already and whether it is on the
   do-not-contact list. Warn first, then let the person decide.
4. `resolve` sends only the page address and title; the server asks Google Places with the Company's own key and returns up to
   three candidates. Website and phone are fetched only after the person picks one (`capture` with `place_id`).
5. `capture` always needs an `Idempotency-Key`; reuse the same key for every retry. A new record costs one Discovery Result,
   waits in the review list as Pending, and a do-not-contact business is saved flagged and can never be contacted.

Pitfalls: never read the Google page itself (no panel reader, no scrolling, no paging: not built, on purpose); the Company comes
from the token, never from the request; session cookies are ignored on these endpoints (send `credentials: "omit"`); never log
or return the token, its hash or the Places key; Places-derived website and phone are kept 30 days only; limits answer 429
with `Retry-After` and a burst revokes the token. Pure rules live in `leadcapture/` (`tokens`, `limits`, `inputs`,
`idempotency`); only `store` and `service` touch the database.
