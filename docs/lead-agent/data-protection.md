# Lead data protection (sprint DP1)

Primary country: **Bangladesh**. Other countries are added by listing them in a Company's policy.
This is configurable policy with plain-language labels, **not legal advice or a statement of law**.

## What was built
| Part | Where |
|---|---|
| Policy per Company (countries, reason for contacting, how to treat sole traders, retention days by status, first-message notice in English and Bangla) | `dataprotection/policy.py`; stored as JSON in the hidden field `data_protection_json` of Sales Agent Settings |
| Classification (company or sole trader, country from stated country, phone code or address, reasons) | `dataprotection/classify.py` |
| Outreach gate (allow, warn, block) | `dataprotection/gate.py`, `service.check_outreach` |
| Erasure with hash-only suppression and an audit comment | `dataprotection/erasure.py`, `service.erase_prospect` |
| Retention sweep (daily, from `jobs.purge_expired_source_data`) | `service.retention_sweep` |
| API | `api_v1_dataprotection.py` (`get_policy`, `save_policy`, `get_classification`, `get_outreach_check`, `erase_prospect`, `get_erasure_log`) |
| Page | `page/data_protection` ("Data Protection", Bangla included) |

## Rules the code follows
* The Company comes from the logged-in user. Reading needs a Sales Agent role; saving the policy and erasing need admin or manager.
* Erasure removes name, email, phone, social profiles, notes and stored provenance; sets do-not-contact and Rejected; clears consent flags.
  "Full" also removes business name, website, address and source URL (use when the business is a person).
* The erased values go on the existing do-not-contact list (`Sales Suppression Entry`) as **hashes**: the stored value is blanked, only the
  hash and a masked display remain, so discovery and import still skip the person. The log lists the masked value and the reason.
* The retention sweep erases contact details of prospects untouched longer than the policy keeps them. Prospects already in the CRM are left to the CRM.
* Sole-trader detection is a heuristic (personal mail domain, name equals a person's name). The policy decides allow, warn or block.

## For the lead (not done here: shared files)
1. **Gate call site.** Call `reckon_sales_agent.dataprotection.service.check_outreach(company, prospect, notice_ready=...)` before a first
   contact is approved (`agents/policy.py` or the campaign approval step). `action == "block"` must stop the send; `"warn"` should show the reasons.
2. **Workspace shortcut** to the page `data-protection` (`workspace_sidebar/sales_agent.json`).
3. The data-protection policy lives in a new hidden field on Sales Agent Settings (added in this sprint); it needs `bench migrate`.

## Ask counsel to confirm (unverified; I could not check current Bangladeshi law here)
* Whether a Personal Data Protection Act or Ordinance is in force in Bangladesh, what it requires for business-to-business prospecting,
  and whether sole traders count as individuals.
* How the Cyber Security law, BTRC rules and anti-spam practice apply to cold email, SMS and WhatsApp.
* The default retention days (Pending and Deferred 180, Rejected 30, Approved 730, Merged 30) and the wording of the default first-contact notice.
* Cross-border rules if prospects in India, the UK or the EU are added (the policy lists countries, but each needs its own review).
