# Proposed model-per-feature fields (lead-owned files: not edited here)

Status: **proposal for the lead**. The code side is already in `main`: `providers/ai_features.py` (pure `resolve`) and
`providers.factory.get_llm(company, feature=None)`. Every call site passes its feature key. Until the fields below exist the
code reads no rows and behaves exactly as before (platform `ai_model` and `ai_effort`), so merging the code first is safe.

## 1. Feature keys (one place: `providers/ai_features.FEATURES`)

| Key | Label in Settings | Used for | Recommended | Effort |
|---|---|---|---|---|
| `classify` | Classify and sort | reply classification, prospect triage, listing extraction | claude-haiku-5-5 | low |
| `summarize` | Short summaries | CRM summary, call summary, campaign insight, phone assistant | claude-haiku-5-5 | low |
| `qualify` | Lead qualification | AI assessment of fit | claude-sonnet-5-5 | medium |
| `outreach` | Writing and drafting | sequences, templates, social, replies, proposals, content studio | claude-sonnet-5-5 | medium |
| `research` | Research and planning | market research, competitors, discovery plan, onboarding, channel guide | claude-sonnet-5-5 | medium |
| `support_answer` | Support assistant answers | answers, suggested replies, summaries, data skills | claude-sonnet-5-5 | low |
| `support_search` | Support assistant search | widening and re-ranking help-article search | claude-haiku-5-5 | low |
| `media` | Media Studio planning | image prompts, carousel plans | claude-sonnet-5-5 | medium |
| `video` | Video storyboard | scene plan, voice-over | claude-sonnet-5-5 | medium |

The evidence behind the recommendations is in `results.md`.

## 2. New child DocType `Sales Agent AI Feature Model` (istable, module Reckon Sales Agent)

`reckon_sales_agent/reckon_sales_agent/doctype/sales_agent_ai_feature_model/sales_agent_ai_feature_model.json`

```json
{
 "doctype": "DocType",
 "name": "Sales Agent AI Feature Model",
 "module": "Reckon Sales Agent",
 "istable": 1,
 "editable_grid": 1,
 "engine": "InnoDB",
 "field_order": ["feature", "model", "effort"],
 "fields": [
  {"fieldname": "feature", "fieldtype": "Select", "label": "Feature", "in_list_view": 1, "reqd": 1,
   "options": "classify\nsummarize\nqualify\noutreach\nresearch\nsupport_answer\nsupport_search\nmedia\nvideo"},
  {"fieldname": "model", "fieldtype": "Data", "label": "Model", "in_list_view": 1,
   "description": "For example claude-haiku-5-5. Leave empty to use the default model."},
  {"fieldname": "effort", "fieldtype": "Select", "label": "Effort", "in_list_view": 1,
   "options": "\nlow\nmedium\nhigh", "description": "Empty uses the default effort."}
 ],
 "permissions": []
}
```

(The select labels can be made plain-language with a translation file; the values are the keys above.)

## 3. Two Table fields

**Sales Agent Platform Settings** (inside the Claude AI section, after `ai_effort`):

```json
{"fieldname": "ai_feature_models", "fieldtype": "Table", "label": "Model per feature",
 "options": "Sales Agent AI Feature Model",
 "description": "Pick a cheaper or stronger Claude model for one kind of work. A feature with no row uses AI Model and AI Effort above."}
```
Add `"ai_feature_models"` to `field_order` after `"ai_effort"`.

**Sales Agent Settings** (Company override, next to `ai_model_override`; only used when the vendor ticked
`allow_company_ai_override`):

```json
{"fieldname": "ai_feature_models", "fieldtype": "Table", "label": "Model per feature (this Company)",
 "options": "Sales Agent AI Feature Model", "depends_on": "eval:doc.__platform_allows_override",
 "description": "Only applies when your provider allows Company AI settings."}
```
(Drop `depends_on` if the existing override fields do not use one; follow the pattern of `ai_model_override`.)

Same field name on both, because `factory.get_llm` reads `ai_feature_models` from each settings dict
(`Document.as_dict()` turns the table into a list of dicts, which `ai_features.resolve` accepts).

## 4. Nothing else
* `hooks.py`: no change. `patches.txt`: no patch needed (a new child DocType and two new fields are created by `bench migrate`; an empty table means "use the default").
* `constants.py`: no change (`DEFAULT_AI_MODEL` stays the fallback). Optional: change it from `claude-opus-5-5` to `claude-sonnet-5-5` to match what erpdev runs; every feature test passed on sonnet and haiku (see `results.md`).
* Optional seeding of the platform table with the recommended rows (a one-off patch or a "Use recommended models" button calling `ai_features.RECOMMENDED`). Do not seed a site that already chose its own model.
* Security: the Company is resolved on the server (`get_llm(company)` callers pass the Company they already resolved); a Company row is only read when `allow_company_ai_override` is on; a Company that replaced the model (`ai_model_override`) keeps that one model for every feature; the model name is a plain string passed to the SDK and never logged with a key. A Company row cannot choose a provider, an endpoint or a key (those stay the existing override fields).
