# Skill guide: Support assistant data skills (read-only lookups of the customer's own records)

Where: `reckon_sales_agent/conversations/assistant/{data_registry,data_guard,data_skills,data_admin}.py`, API
`api_v1_conversations_data.py`, screen = tab "Customer records" of the `support-assistant` page. Full rules:
`docs/conversation-agent/data-skills.md`.

Recipes
- New lookup: add a `DataSkill` to `BUILTIN_SKILLS` (allowlisted fields, owner key, Company field, forced filters, closed args),
  add the plain titles/labels to `translations/bn.csv`, and add tests in `tests/test_conv_dataskills_*.py`.
- Change what the screen offers: `data_admin.py` (rights, checks) then the `pane_records` method in `support_assistant.js`.
- The model supplies only a skill name and whitelisted arguments; Company, contact key and filters come from the server.

Lessons
- A Company can only narrow a lookup's fields; every detail ticked is stored as "no narrowing" so later registry additions are not silently shown or hidden.
- Money or order lookups are drafts for approval; "send without approval" is admin-only with a typed phrase and dies with the lookup's switch.
- The test box never reads a record without a conversation the person may see, and uses its own audit event so it cannot use up a customer's allowance.
- New DocTypes must be in `constants` before they ship, or `test_services` fails: stage them under `docs/` until the lead registers them.
- The audit view reads `Conv Audit Event` rows named `data_skill*` through the ORM, Company-filtered, and shows only codes and counts: never add an argument or record value to the audit detail, the screen would then show it.
- Add any new lookup to the matrix test automatically: `tests/test_conv_dataskills_matrix.py` loops over the whole registry, so a lookup without a Company field, contact key or neutralised rendering fails there.
- Matching a contact to an ERP customer is by `pick_customer`: never take "the first match". Ambiguity is a hand-over, not a guess; phone matching compares the last 10 digits in Python after a loose `like` on the last four digits.
- A panel for people (`get_contact_orders`) uses the same `build_query` and allowlist as the assistant: never write a second query for the same data.
