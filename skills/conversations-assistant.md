# Skill guide: Support assistant (conversations, CA4)

Where things are
- `conversations/assistant/`: `policy` (pure: intent, language, send decision), `knowledge` (chunking, document text), `retrieve` (BM25 ranking), `answer` (checks), `skill_runner`, `fake_llm`, `graph` (the answer run), `usage` (meter, auto-resolve rules, texts), `copilot`, `admin`, `frappe_ports` (the only Frappe-bound adapter).
- Graph entry: `graph.run_answer(company, conversation, message, trace, ports)`; the action `answer_support_question` is `runtime/support_node.py`.
- Prompts: `skills/conversations/<name>/{SKILL.md,prompt.md}` (support-answer, support-copilot-reply, support-summary, support-rewrite, support-translate, support-labels), version pinned on every answer (`skill_pin`).
- API `api_v1_conversations_ai.py`; Desk page `page/support_assistant`.

Rules the code enforces (do not loosen)
- Answers only from the Company's own sources, always cited; no source → hand over. Passages, customer text, agent instructions and documents are quoted as DATA blocks.
- Output is JSON-validated, then `verify_answer` (citations retrieved, figures present in cited text, links/emails in sources, no markup, no prompt markers, no promises, right language). One retry; every model call is metered (`USAGE_SUPPORT_AI`); quota exhausted → hand over.
- Sending is decided only by `policy.decide_send`: Auto reply needs Company opt-in by an admin, inbox mode, allowed channel (never Email/WhatsApp), inside business hours (not relaxable), no kill switch, no consent withdrawal, enough citations and score, not pricing/sensitive. Otherwise draft or hand-over. Pricing is always a draft.
- Hand-over posts the fixed message plus a private note (customer words quoted, closest articles).
- The agent copilot never sends or stores; it needs the right and the Company setting.

Recipes
- New sensitive phrase: `policy.py` lists (en + bn), add a test row in `tests/test_conv_assistant_policy.py` and the eval set.
- Tune ranking: `retrieve.py` (`rank`); check `tests/test_conv_assistant_eval.py` and `data/conv_eval_questions.json`.
- Change a prompt: bump `version` in its SKILL.md, keep the evaluation example valid (`tests/test_conv_skills.py`).
- Test without a model: `FakeSupportLLM(script=[...])` and `tests/conv_assistant_fakes.py` (`FakePorts`).

Lessons
- Business-hours must not be relaxable by a flag (found by a test); keep `decide_send` the only gate.
- Lexical search misses synonyms and word forms: add Company synonyms rather than loosening the score floor.
- Passwords/refunds/legal words hand over by design; the eval set records that.
