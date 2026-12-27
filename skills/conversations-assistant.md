# Skill guide: Support assistant (conversations, CA4)

Where things are
- `conversations/assistant/`: `policy` (pure: intent, language, send decision), `knowledge` (sources, document text, indexing, summary), `chunking` (pure), `claude_search` (Claude search words, rerank, read-everything), `embeddings` (vector job, Vector mode only), `rerank`, `retrieve` (BM25, optional vectors, Company filter first, `search` picks the Company's `retrieval_mode`), `answer` (checks), `skill_runner`, `fake_llm`, `graph` (the answer run), `usage` (meter, auto-resolve rules, texts), `copilot`, `admin`, `frappe_ports` (the only Frappe-bound adapter).
- Graph entry: `graph.run_answer(company, conversation, message, trace, ports)`; the action `answer_support_question` is `runtime/support_node.py`.
- Prompts: `skills/conversations/<name>/{SKILL.md,prompt.md}` (support-answer, support-copilot-reply, support-summary, support-rewrite, support-translate, support-labels), version pinned on every answer (`skill_pin`).
- API `api_v1_conversations_ai.py`; Desk page `page/support_assistant`.

Rules the code enforces (do not loosen)
- Answers only from the Company's own sources, always cited. No source or a failed check → a fixed "tell me more, or ask for a person" text (`graph.keep_talking`), not a hand-over; a hand-over needs the customer to ask, a sensitive topic, a price or own-records question, a cap or an AI failure. Passages, customer text, agent instructions and documents are quoted as DATA blocks.
- Output is JSON-validated, then `verify_answer` (citations retrieved, figures present in cited text (the same value in another form counts as present: 18:00 = 6 PM = 6:00 pm, 09:30 = 9:30 AM, Bangla = English digits, 1,200 = 1200 = ৳1,200, 50.0% = 50%; a different time or number is still refused; `answer._numbers`/`_times`), links/emails in sources, no markup, no prompt markers, no promises, right language). One retry; every model call is metered (`USAGE_SUPPORT_AI`); quota exhausted → hand over.
- Sending is decided only by `policy.decide_send`: Auto reply needs Company opt-in by an admin, inbox mode, allowed channel (never Email/WhatsApp), inside business hours (not relaxable), no kill switch, no consent withdrawal, enough citations and score, not pricing/sensitive. Otherwise draft or hand-over. Pricing is always a draft.
- Hand-over posts the fixed message plus a private note (customer words quoted, closest articles).
- The agent copilot never sends or stores; it needs the right and the Company setting.

Recipes
- New sensitive phrase: `policy.py` lists (en + bn), add a test row in `tests/test_conv_assistant_policy.py` and the eval set.
- Tune ranking: `retrieve.py` (`rank`, `hybrid_rank`); check `tests/test_conv_assistant_eval.py` and `data/conv_eval_questions.json`.
- Change a prompt: bump `version` in its SKILL.md, keep the evaluation example valid (`tests/test_conv_skills.py`).
- Test without a model: `FakeSupportLLM(script=[...])` and `tests/conv_assistant_fakes.py` (`FakePorts`).
- New source kind or extraction rule: `knowledge.py` (`_rows_for`, `extract_text`; documents are read by `extract_isolated`, keep it that way); test in `tests/test_conv_rag_pipeline.py`.
- Retrieval modes (setting `retrieval_mode`): Keyword and Claude (default), All articles to Claude (token cap, falls back), Vector search (needs a separate embeddings provider, falls back silently). `claude_search.improve_with`/`read_all_with` take the model and budget check so tests need no site.
- Embeddings: `providers/embeddings.py` is the only vendor code; everything else takes an `EmbeddingProvider`. Test with `FakeEmbeddingProvider(concepts=...)`; no key means silently lexical, never an error. See `docs/conversation-agent/rag.md`.
- New injection pattern: `answer.INJECTION` (English and Bangla), add to `HOSTILE` in `tests/test_conv_rag_core.py`.
- Settings numbers for the page: `knowledge.knowledge_summary` (counts) and `knowledge.plain_summary` (plain sentences); API `get_knowledge_summary`.
- Unique indexes on help content: `patches/add_help_unique_indexes.py` reports duplicates, never deletes them.
- Source states for the page: `knowledge.source_state` (pure; template + args for translation; Bangla in `translations/conv_ca7_bn.csv`). Partial reads set `error` to `Partly read: ...` (`partial_note`).
- Live check of a sandbox: `scripts/conv_rag_eval_live.py` (https test hosts only, cookie from env, never production); the token cap boundary test is `TokenCapBoundary`.

Lessons
- Business-hours must not be relaxable by a flag (found by a test); keep `decide_send` the only gate.
- Lexical search misses synonyms and word forms: add Company synonyms rather than loosening the score floor.
- Passwords/refunds/legal words hand over by design; the eval set records that.
- Retrieved text is data: `defang` removes instruction-like sentences before a passage reaches a model; a chunk of another Company is dropped by `scope_to_company` before any scoring.
- A dense score is not a probability: confidence = max(lexical, calibrated cosine) so the Company's floor keeps its meaning; do not feed a raw cosine to the floor.
- The scripted model is extractive: Banglish is scored at retrieval level in the eval set.
- No sources, no answer: `tests/test_conv_rag_eval.py` `NoSources` fails if any question is answered or calls the model with nothing to cite.
- Website crawl: `knowledge.discover_pages` (start page links + sitemap, same host) then one `Web page` source per page; per-page reading keeps the robots and SSRF checks of `fetch_web`. `max_ai_turns_per_conversation` 0 = no limit (`graph.turn_cap`); plan quota and `daily_ai_cap` still apply.

- Search folds English plurals (salaries finds salary). A price question whose best passages state no amount searches again for passages that do (graph.with_prices).
