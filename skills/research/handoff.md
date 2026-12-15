# Hand-off to campaigns (Sales Agent)

Approved prospect -> campaign member through `campaigns/handoff.py`. Eligibility (approved, not suppressed, reachable, data-protection not "block")
is the single rule in `campaigns/engine.py::eligibility`. Hand-pick is idempotent, Company-scoped, refuses pilot campaigns, and sends nothing.
