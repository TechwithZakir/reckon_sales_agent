# AI live test on erpdev: every AI feature with the real Anthropic API (21 Dec 2026)

Site `erpdev.reckon.tech`, Company **Reckon Technologies Ltd.** (the sandbox Company that already had AI on), test data only,
the key read only through the app's own `get_llm` (never printed). Platform setting left as the owner saved it: Anthropic,
`claude-sonnet-5-5`, effort `low`. Models were switched **in the test process only** (`force_model`); no setting was changed.
Prices used (USD per million tokens, input/output, from the Anthropic pricing page): fable-5-2 8/40, opus-5-5 4/20, sonnet-5-5 2/10,
haiku-5-5 0.10/0.50. Cost is computed from the real `usage` of each response.

**Totals: about 400 real API calls, 286,000 input and 75,000 output tokens, about USD 0.88.** All 51 battery runs passed; of 60 skill runs 54 passed first time and the 6 failures were one bug that is fixed (section 2), after which all
re-runs passed.

## 1. Where the app calls an LLM, and what model each used before

Every call goes through `providers.factory.get_llm(company)` and used the one model of the platform setting (`ai_model`, effort
`ai_effort`), or the Company's `ai_model_override`. There was **no per-feature model**. Now `get_llm(company, feature)` exists
(`providers/ai_features.py`); the fields that feed it are proposed in `proposed-model-fields.md` (lead-owned DocType JSON).

| Feature key | Call sites | Recommended model, effort |
|---|---|---|
| `classify` | `campaigns/engine.classify_and_follow_up`, `agents/triage`, `connectors/registry._ai_extractor` | haiku-5-5, low |
| `summarize` | `agents/crm_copilot`, `agents/voice`, `campaigns/analytics`, `providers/twilio` voice | haiku-5-5, low |
| `qualify` | `qualification/service._ai_assessment` | sonnet-5-5, medium |
| `outreach` | `agents/content_agent` (sequence, check), `campaigns/engine._personal_line`, `agents/templates`, `template_ai`, `social_agent`, `omni.draft_reply`, `engagement_agent`, `deals.draft_proposal`, `content_studio/ai` | sonnet-5-5, medium |
| `research` | `research/market`, `research/runner`, `agents/competitors`, `discovery/ai_planner`, `agents/onboarding`, `agents/setup`, `agents/channel_guide` | sonnet-5-5, medium |
| `support_answer` | Support assistant answer, suggest-reply, summaries, data skills (`conversations/assistant/*`, 8 skills) | sonnet-5-5, low |
| `support_search` | `claude_search` widen / rerank / read-all | haiku-5-5, low |
| `media` | `media/llm_skills` (12 skills) | sonnet-5-5, medium |
| `video` | `media/video/storyboard`, voice-over, subtitles, video checks | sonnet-5-5, medium |

Not Claude: `providers/embeddings` (OpenAI-compatible only; Anthropic has no embeddings, so keyword mode).

## 2. Bug found and fixed (the main finding)

**Claude rejects any output schema whose objects lack `"additionalProperties": false` (HTTP 400).** On erpdev every Support
assistant answer handed over ("The AI service could not be used just now") with no useful error. Sending all 66 schemas the app
uses (`sweep.py`): **30 failed, 36 passed**. Fix in `providers/llm.py`: `strict_schema()` closes every object, turns `oneOf` into
`anyOf` and drops the limits Claude does not accept; the dropped limits are written into the field description so the model still
sees them (without that, 6 skill runs overshot a `maxLength` and failed the app's own check; with it they pass). The reply is still
validated against the original schema. After the fix: **66 of 66 schemas accepted**. Tests: `tests/test_ai_providers.py::StrictSchema`.
(Section 8: the fix is now deployed and re-tested without the harness stand-in.)

## 3. Support assistant (CA7 evaluation)

Seeded: 9 published test articles (the Acme fixtures from `tests/data`, slug prefix `ait-`) in portal `qa-help`, Conv Assistant Settings
row for the Company (enabled, auto reply off), 9 indexed chunks. Retrieval mode "Keyword and Claude". Questions went through the real
`playground` path (retrieve, optional Claude search, answer, verification, policy).

| Run | Model | Questions | Result | Calls | Tokens in/out | Avg latency | Cost |
|---|---|---|---|---|---|---|---|
| English | sonnet-5-5 | 40 | **40 correct**: 25 answers citing the right article (pricing ones wait for approval), 15 correct hand-overs, 0 wrong source, 0 missed hand-over | 32 | 28,623 / 2,530 | 1.3 s | $0.083 |
| Bangla | sonnet-5-5 | 39 | **39 correct**: 22 answers, 17 correct hand-overs | 32 | 28,304 / 3,772 | 1.5 s | $0.094 |
| English | haiku-5-5 | 40 | identical to sonnet (25 + 15) | 32 | 28,633 / 2,279 | 1.0 s | **$0.004** |
| Bangla | haiku-5-5 | 39 | identical to sonnet (22 + 17) | 32 | 28,229 / 3,189 | 1.0 s | **$0.004** |
| English first 10 | opus-5-5 | 10 | 10 of 10 hits | 11 | 10,854 / 900 | 1.7 s | $0.061 |
| Bangla first 10 | fable-5-2 | 10 | 10 of 10 hits | 11 | 11,395 / 1,042 | 1.8 s | $0.133 |

Banglish (12, scored at retrieval level, sonnet for the Claude search step): 9 of 12 handled correctly. The 3 off-topic questions
(bitcoin, weather, office address) were handed over as required. 3 on-topic questions were handed over because the score was just under
the 0.35 floor (`dokan kokhon khola thake` 0.34, `starter package er dam koto`, `taka ferot pete koto din lage` 0.21): safe, but a
missed answer; consider lowering the floor for Banglish or adding synonyms (`ferot`, `package`).
Fallback: a wrong model name gives a plain hand-over ("The AI service could not be used just now"), zero text, no crash.
Answers were extractive and correct (e.g. "Delivery inside Dhaka takes 2 days. ..."); the Bangla answers were in Bangla.
Not run: the 10 cross-Company leak questions (need a second Company with its own articles; covered by the offline test).
**Recommendation: `support_answer` sonnet (low effort) for customer-facing wording, `support_search` haiku. Haiku gave the same
accuracy on 79 questions at 5 percent of the price; use it for answers too if the owner accepts a less polished tone (re-run with a
real tone and longer articles before deciding).**

## 4. Other features (feature battery, `batt.py`, `skills_run.py`)

Each row: the app's real SYSTEM prompt and output schema, realistic fictional input (Dhaka FMCG distributor "AIT Demo Foods"),
output validated against the schema. These call the model through `ClaudeProvider.complete_json` like the app does; they do **not**
run the surrounding DB workflow (records, approvals), which the offline tests cover. Pass = valid JSON for the schema.

| Feature | Test input | Models (pass/runs) | Tokens in/out (per run) | Cost per run | Quality notes |
|---|---|---|---|---|---|
| classify: reply classification | 5 replies (English and Bangla: interested, not now, meeting, objection, wrong person) | haiku 5/5, sonnet 5/5 | ~540 / ~105 | haiku $0.0001, sonnet $0.0022 | identical class on all 5; summaries equal |
| classify: lead triage | approve, reject (bank), unsure | haiku 3/3, sonnet 3/3 | ~870 / ~105 | $0.00014 / $0.0028 | identical verdicts; haiku confidence slightly lower |
| summarize: CRM summary | deal snapshot | haiku 1/1, sonnet 1/1 | 507 / 240 to 269 | $0.0002 / $0.0037 | both named the passed close date |
| summarize: call summary | Banglish transcript | haiku 1/1, sonnet 1/1 | 647 / ~210 | $0.00017 / $0.0036 | both correct; sonnet read "chal/tel" as rice/oil, haiku missed that |
| summarize: campaign insight | metrics JSON | haiku 1/1, sonnet 1/1 | 491 / 743 to 1093 | $0.0004 / $0.0119 | both said sample is small |
| qualify: AI assessment | supermarket with 3 facts | haiku, sonnet, opus, fable 4/4 | 805 / 330 to 424 | $0.0003 / $0.0049 / $0.0117 / $0.0211 | fit 80, 78, 82, 85; same reasoning; no gain beyond sonnet |
| outreach: 3-step email sequence | seller + approved knowledge | sonnet 1/1, haiku 1/1 | 1230 / ~780 | $0.0100 / $0.0005 | both grounded |
| outreach: personal line, WhatsApp template (Bangla), social post, lead reply, prospect Q&A | | sonnet 5/5, haiku 5/5 | 400 to 990 / 43 to 1030 | sonnet $0.001 to $0.009; haiku $0.00007 to $0.0006 | haiku Bangla template inserted a `{{personal_line}}` placeholder not in the allowed list and, for a WhatsApp chat, wrote "can't offer a discount over the phone": sonnet is cleaner for customer-facing text |
| research: onboarding profile, knowledge facts, discovery plan, channel guide, competitor facts | | sonnet 5/5, haiku 5/5 | 570 to 900 / 210 to 600 | sonnet $0.003 to $0.007; haiku $0.0002 to $0.0004 | both valid; keep sonnet (facts accuracy) |
| research: market plan (hardest) | | sonnet, opus, fable 3/3 | 1272 / 1435 to 1860 | $0.020 / $0.034 / $0.085 | longer plans from opus/fable; not needed for a first plan |
| support skills (8, with generic sample values) | support-answer, copilot-reply, data-answer, data-pick, labels, rewrite, summary, translate | sonnet 8/8, haiku 8/8 | ~1100 / ~120 | $0.0035 / $0.0002 | correct, grounded |
| media skills (11) and video skills (storyboard, voiceover, subtitles, video check) | generic sample values | sonnet 15/15, haiku 15/15 after the fix (6 runs of 4 skills failed before it: length limits) | 600 to 900 / 100 to 450 | $0.002 to $0.006 / $0.0002 to $0.0003 | inputs were generic, so some answers were "no data given" |
| content skills (7) | generic sample values | sonnet 7/7, haiku 7/7 | not itemised | | all valid |

Not live-run (schema checked only, section 2): `connectors` listing extraction, `providers/twilio` phone assistant, `content_studio/ai`
text, `deals.draft_proposal`, `agents/content_agent.check_campaign`, `template_ai` edits.

## 5. Recommended model per feature (also `ai_features.RECOMMENDED`)

| Feature | Model | Effort | Why |
|---|---|---|---|
| classify, summarize, support_search | haiku-5-5 | low | same answers as sonnet in every test at about 1/20 the cost; short and structured |
| qualify, research, outreach, media, video | sonnet-5-5 | medium | writing and judgement; opus and fable did not change the result enough to pay 2 to 10 times more |
| support_answer | sonnet-5-5 | low | customer-facing wording; haiku equal on accuracy |
| Hardest reasoning | opus-5-5 only if the owner sees a gap | high | no test needed it; fable cost 10 times sonnet for no visible gain |

Also advise changing `DEFAULT_AI_MODEL` (constants.py, lead-owned) from `claude-opus-5-5` to `claude-sonnet-5-5` for new sites.

## 6. Issues and follow-ups
1. ~~Deploy needed for the `strict_schema` fix~~ deployed (638a9af); re-test in section 8.
2. Lead-owned: the two Table fields and child DocType in `proposed-model-fields.md`.
3. Banglish floor and synonyms (section 3).
4. `ClaudeProvider` does not record token usage; the harness measured it by wrapping the SDK. Recording `response.usage` in the usage ledger would give real cost per feature (suggested for the usage module).
5. Not covered: cross-Company leak questions, content_studio text, twilio voice, connector extraction (section 4).

## 7. Test records created on erpdev (for owner clean-up; nothing deleted)
* Conv Assistant Settings `sjqob2nft6` (Reckon Technologies Ltd., enabled, auto reply off).
* Help Articles (portal `qa-help`, slug prefix `ait-`, published): `sjrd1uupij sjsr9jf7hp sjsfrk2994 sjspbpsbnl sjs3kaj39s sjt4jlin02 sjt1cmqc62 sjtroedtpr sjt21r4jra`.
* Conv Knowledge Source `9n0aoj6q9m` ("Help center articles") with 9 chunks (removed with the source).
Deleting the articles unpublishes and removes their chunks. No messages, emails, posts or settings changes were made; the key was never shown.

## 8. Re-run on the deployed code (22 Dec 2026, erpdev at 638a9af, no harness workaround)

Probe first: one cheap call through `get_llm(company, "support_answer")` returned `{"ok": true}` (209 in / 9 out, 1.9 s); no usage-limit
error, so the Console limit removal works. The deployed code has `strict_schema` and the **Model per feature** table (empty before the test).

| Run | Model | Questions | Result | Calls | Tokens in/out | Avg latency | Cost |
|---|---|---|---|---|---|---|---|
| English | sonnet-5-5 (platform default) | 40 | **39 of 40**: 24 answers, 15 correct hand-overs, 1 answerable question handed over, 0 wrong source, 0 missed hand-over | 32 | 29,523 / 2,603 | 1.7 s | $0.085 |
| Bangla | sonnet-5-5 | 39 | **39 of 39**: 22 answers, 17 correct hand-overs | 32 | 29,134 / 3,919 | 1.5 s | $0.098 |
| English | haiku-5-5 (rows set, see below) | 40 | **40 of 40** (25 + 15) | 32 | 29,428 / 2,462 | 1.0 s | $0.004 |
| Bangla | haiku-5-5 | 39 | **39 of 39** (22 + 17) | 32 | 29,021 / 3,413 | 1.1 s | $0.005 |

Earlier (section 3, with the harness fix): 40/40 and 39/39 on both models. Now one English miss on sonnet: "What are the opening hours, when do
you close?" Three repeats gave hand-over, answer, hand-over. The cause is the safety check `figure:6`: the model writes "6 PM" for
the article's "18:00", and `answer.verify_answer` rejects a number that is not in the cited text. It is safe (a person answers) but it is a
false alarm for 12-hour versions of 24-hour times. Not fixed here (a loosened figure check is a safety decision): suggest allowing the
12-hour form of a 24-hour time that is in the cited text, or telling the answer skill to copy times as written.

**Fixed afterwards (no model call needed to verify).** `answer._numbers` now reads the same value written two ways as one figure (18:00 = 6 PM = 6:00 pm = 6pm; 09:30 = 9:30 AM; Bangla and English digits; 1,200 = 1200 = ৳1,200; 50.0% = 50%), and `support-answer` 1.1.0 tells the model to copy times and numbers exactly as written. A different time (7 PM vs 18:00, 6 AM vs 18:00) or a number not in the article is still refused. Re-run the opening-hours question on erpdev after the next deploy to confirm.

**What I changed on erpdev and restored.** Added two child rows to Sales Agent Platform Settings > Model per feature
(`7aj60aqtgr` = support_answer, `7aj0hdudoo` = support_search; both `claude-haiku-5-5`, effort low), checked that `get_llm` resolved
them (support_answer and support_search to haiku, outreach still sonnet), ran the haiku evals, then removed both rows (the table is empty
again, as before; the platform model and effort are still sonnet-5-5 / low, key still set, nothing else touched). No production.

**Real cost of this re-run:** about 121,000 input and 12,500 output tokens, about USD 0.20 (cap was 1.5); about 135 calls.

### Usage panel and ledger
* A call that reserves first (as the agents do: `usage.reserve` then `complete_json`) is now recorded in **Sales Usage Ledger** with
  `feature`, `model`, `input_tokens`, `output_tokens`, `cache_tokens`, `cost_usd`. Test: one call for feature `summarize` wrote
  `summarize / claude-sonnet-5-5 / 207 in / 9 out / $0.000756`. This ledger row was created by my test (an AI Call, one unit of the
  Company's 500 monthly quota).
* The Support playground (and so my 158 eval calls) writes **no ledger row, no Conv AI Answer and does not move the Support AI Call
  meter** (still 34 of 300): the test console is unmetered by design (`PlaygroundPorts.record` stores nothing). So the evals do not show in
  the usage panel; their cost is only in the Anthropic Console. A real conversation answer is recorded in Conv AI Answer; the rows I saw
  (14 Dec) hold token counts but `cost_estimate` 0.0, so cost per answer is not visible there yet.
* **Bug fixed:** the built-in price table (`providers/ai_pricing.py`) had old prices. The ledger showed $0.000756 for 207/9 tokens on sonnet, 1.5 times the real
  $0.000504. Corrected to the Anthropic price page: haiku-5-5 $0.10 / $0.50, sonnet-5-5 $2 / $10, opus-5-5 $4 / $20, fable-5-2 $8 / $40
  per million (cache rates added); tests updated. A site can still override through `rsa_ai_prices`. Rows already in the ledger keep
  their old figures. Haiku 5.5 is dearer for prompts over 100,000 tokens (not modelled; the app is far below).
* Record the Support playground in the ledger (feature `support_answer`) if the owner wants eval spend visible in the panel.

### Problems left
1. English opening-hours false alarm (above).
2. Playground and the eval are not metered or logged.
3. Conv AI Answer cost estimate is 0.
4. Banglish floor (section 3) unchanged.
