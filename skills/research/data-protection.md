# Data protection (Sales Agent)

Page `data-protection`: a manager sets the Company's rules (countries, reason for contacting, sole-trader handling, retention days,
first-message notice in English and Bangla), checks a prospect before contacting, and erases a person's data.

* Erasing keeps only a hash on the do-not-contact list; the person is not re-added by discovery or import.
* Call `dataprotection.service.check_outreach` before approving a first contact: block stops, warn shows reasons.
* Policy lives in `Sales Agent Settings.data_protection_json`; always load it with `service.load_policy(company)`.
* These are configurable rules, not legal advice. See `docs/lead-agent/data-protection.md`.
