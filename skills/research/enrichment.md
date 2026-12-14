# Skill: field enrichment with confidence and provenance

Use when a prospect is missing a phone, email, address, category, social link or decision maker, or when two sources disagree.

1. Plan: `enrichment.planner.plan_steps(present, done, budget, has_website)` returns the cheapest steps that can fill what is missing
   (own site, JSON-LD, contact page, sitemap; paid adapters only if the Company allows it and budget remains).
2. Collect `FieldValue`s (value, source type, source URL, observed_at, method). Fetch only through `research/url_safety.fetch`.
3. Merge with `merge_all`. Say plainly why a value won: source, how recent, who agrees. Show the runner-up when `conflict` is true.
4. Email: run `check_email`; "risky" means a shared address (info@) or free mailbox, "undeliverable" means do not use. Nothing is sent.
5. Apply with `service.apply_merge(company, prospect, results)`; the Company comes from the server, never the browser.

Pitfalls: a source repeating itself is one vote; old values lose weight, so re-check before relying on a year-old phone;
never overwrite a person's entry with a weak value (the rival is stored for review); keep merge code pure.
