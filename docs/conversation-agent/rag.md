# Knowledge base and RAG for the Support assistant (CA4)

Clean-room. Nothing here was read or ported from Chatwoot `enterprise/`. Design anchor: `design.md` sections 9 and 10.

## 1. What changed

| Area | Before | Now |
|---|---|---|
| Retrieval | BM25 only | **Three modes per Company** (Settings > Search): keyword plus Claude (default), all articles to Claude (small help centres), optional vector search. Same 0 to 1 score and floor |
| Chunking | one function in `knowledge.py` | `assistant/chunking.py`: heading-aware, 160 words, 20 words overlap, language tag (`en`, `bn`, `banglish`), dedupe |
| Documents | read in the worker | read by a **separate Python process** (`extract_isolated`): minimal environment, memory ceiling (where the OS has one), 40 s limit, 10 MB, 150 PDF pages, 400,000 characters |
| Web pages | safe fetcher | + robots.txt, same-host check on the final address, weekly refresh, stale marking |
| FAQ | one question and answer | one pair, or a pasted list written as `Q: ... A: ...` (also `Question:`/`Answer:`, `প্রশ্ন:`/`উত্তর:`) |
| Retrieved text | quoted as data | + instruction-like sentences are **removed** before a passage can reach a model, and an answer that repeats one fails verification |

## 2. Files

`assistant/chunking.py` (pure), `assistant/claude_search.py` (Claude search words, rerank and read-everything), `assistant/embeddings.py` (the vector background job, only in Vector mode), `assistant/rerank.py` (pure), `assistant/retrieve.py` (`hybrid_rank` pure, `search` Frappe), `assistant/knowledge.py` (sources, extraction, indexing, summary), `assistant/answer.py` (`scan_injection`, `defang`, `instruction_echo` check, `sources_line` for listed web hosts), `providers/embeddings.py` (interface, fake, OpenAI-compatible adapter).

## 3. Sources

Per source: kind, status (`Active`, `Paused`, `Processing`, `Failed`), `chunk_count`, `last_indexed_at`, plain-language `error`, and new `stale`, `stale_since`, `refresh_days`, `embedding_state`, `embedded_count`, `embedding_note`. Add, re-index, pause and delete already exist in `assistant/admin.py` (unchanged); deleting a source deletes its chunks and vectors; the original document stays in the Company's Drive (never in Frappe `File`).

* Help articles and approved Knowledge items: unchanged (on-publish re-index).
* Uploaded documents: PDF (needs `pypdf` on the bench; without it the error says so in plain words), DOCX, TXT, MD, HTML, CSV.
* Web pages: only hosts the Company listed in `web_allowed_domains`; public addresses only (`url_safety`); `robots.txt` must allow it (and be readable); a redirect that ends on another host is refused. `knowledge.refresh_web_sources` (daily) re-reads pages older than `refresh_days` (default 7).
* Pasted FAQs: see table above.

### Stale sources
A re-read that fails (page gone, document moved) keeps the last good chunks, sets `stale`, and writes "Showing the last saved copy. ..." in the source's error. Stale chunks score x0.85. After 45 days stale (`retrieve.STALE_DROP_DAYS`) they are not retrieved at all. A first read that fails is `Failed`. Unpublished articles and unapproved items are dropped at query time even before the index catches up (unchanged).

## 4. Retrieval: three modes, chosen per Company

Anthropic is the provider for every AI step, reached only through `providers.factory.get_llm` (platform setting or the Company's own override). The mode is the Company's setting `retrieval_mode` (Support assistant > Settings > "How the assistant finds articles"). `retrieve.search` reads it and falls back to mode 1 whenever a mode cannot run.

| Mode (setting value) | Label shown | What happens |
|---|---|---|
| **Keyword and Claude** (default) | Keyword search, with Claude's help | BM25 plus synonyms, then the optional Claude step below |
| **All articles to Claude** | Small help centre: Claude reads everything | If the Company's cleaned, published passages fit `claude_search.ALL_TOKEN_CAP` (12,000 tokens, estimated at 3 characters each) they are all sent to Claude with the question in one call (one metered Support AI call) and it names the passages that answer ("full" 0.85 or "partial" 0.5 as the score, so the floor still works). Too big, no AI, budget spent or any error: mode 1, silently. Claude finding nothing is an answer (hand-over), not a fallback |
| **Vector search** | Advanced: needs a separate embeddings provider | Section 5. Works only when someone adds a separate embeddings provider; none configured means mode 1, silently. No key is ever asked of the owner |

Bangla strings for the labels and notes are in `translations/bn.csv`.

### Mode 1 in detail
`retrieve.hybrid_rank(company, query, terms, chunks, k, language, query_vec, model, rerank)` (no vector unless Vector mode gives one):

1. **Company filter first.** Every chunk must carry its Company; others, and chunks without one, are dropped before anything is scored.
2. Instruction-like sentences are removed (`answer.defang`); a chunk that is only an attack is dropped.
3. BM25 over Bangla and English tokens (`helpcenter.search.normalise`; title and heading count double; a word of 3+ letters also matches by its start at half weight). The Company's synonyms (`price, cost, fee` per line, Bangla words allowed) add words before ranking.
4. RRF of the rankers present, x1.1 for the customer's reply language, x0.85 for stale sources.
5. Free heuristic rerank of the top 12 (never raises a score). Off with site config `rsa_rag_rerank: 0`.
6. **Confidence** (what the Company's floor and the graph use) is still 0 to 1; `retrieval_floor` default 0.35; below it the graph hands over.

**The optional Claude step** (`claude_search.improve`) only runs when the keyword result is weak or ambiguous, so a clear answer costs no AI call:

* **Widen** (best score under 0.55 or nothing): Claude turns the question (English, Bangla, Banglish) into up to 8 search words. They only widen the keyword search; question words no passage contains are dropped from the score, and a score reached this way is x0.9.
* **Rerank** (top two scores within 0.12): Claude orders the top 10 to 15 candidates. Only reorders; scores never rise.
* Every call is metered first with `usage.reserve_ai` (Support AI quota and daily cap). The question and passages are sent as data (cleaned, the asking Company's only), replies are JSON-validated. Budget spent, no AI, provider error, bad reply, or site config `rsa_rag_claude: 0` all return the plain keyword result silently.

Citations carry the chunk's URL (a help path, or the web page address). The public Help Center search stays lexical (open to anyone, unmetered).

## 5. Vector search (optional, off by default)

Only in Vector mode: nothing is embedded, no query is embedded and no AI is charged for it in the other modes.

* **Storage**: on the chunk, `embedding` (Long Text, `q8:` + base64 of one signed byte per dimension, about 700 bytes at 512 dimensions) and `embedding_model`. No vector extension needed; portable to any database. Search compares in pure Python (cosine fallback is the only path). A different model's vectors are never compared and are re-computed.
* **Cap**: `embeddings.MAX_EMBEDDED_PER_COMPANY = 3000` vectors per Company (about 2 MB). Beyond it chunks stay lexical and the state says "Cap reached".
* **Job**: `embeddings.embed_pending(company, source=None)` queued after every index (`kb-embed:<company>`, deduplicated). 32 chunks per batch, at most 40 batches per run. Each batch is one metered call (`usage.reserve_ai`, the Support AI quota and daily cap) made before the provider is called. States: Not used, Pending, Done, Budget reached, Cap reached, Error. Query embedding at answer time is one metered call too; if it fails the search is lexical.
* **Provider**: `providers.embeddings.get_embedder(company)` reuses `providers.factory.get_llm` (Company override, billing pause, keys). OpenAI: model `text-embedding-3-small`, 512 dimensions. Local OpenAI-compatible server: needs `rsa_embedding_model` in site config. Anthropic has no embeddings endpoint: lexical (mode 1). The adapter is extensible: add a provider class beside `OpenAIEmbeddingProvider` and return it from `choose_embedder`; nothing else changes. Site config: `rsa_embedding_model`, `rsa_embedding_dimensions`, `rsa_fake_embeddings` (offline fake for a sandbox).
* Nothing secret in logs: errors carry plain text only; keys and chunk text are never logged or put in an error.
* The public Help Center search stays lexical on purpose (open to anyone, unmetered).

## 6. Prompt-injection defence

Retrieved text (a page, a PDF, a pasted FAQ) is data. Layers: (1) at index time chunks with instruction-like wording get `flagged`; (2) at query time `defang` replaces those sentences with `[instruction-like text removed]` and the embedded text is defanged too; (3) `graph.passage_block` and the skill runner still fence passages as DATA and strip our own delimiters (unchanged); (4) `verify_answer` fails an answer that contains instruction-like text (`instruction_echo`) or prompt markers; (5) links outside the Company's hosts are removed (unchanged). The patterns are English and Bangla (`answer.INJECTION`); add a test row when you add a pattern.

## 7. Evaluation

`tests/data/conv_eval_questions.json` (English 40, Bangla 39, unchanged) now also has `concepts` (what the offline fake embedder treats as the same meaning), `banglish` (12 questions, scored at retrieval level because the scripted model is extractive) and `leak` (10 cross-Company questions, whole chain). Run: `tests/test_conv_rag_eval.py`, which also checks that with **no sources** every question (about 100) is handed over with no text, no citation and no model call. Re-run with a real embedding model and a real answer model before turning Auto reply on for a Company.

## 8. For the lead (registrations)

* Scheduler: `reckon_sales_agent.conversations.assistant.knowledge.refresh_web_sources` (daily).
* Patch (add to `patches.txt`): `reckon_sales_agent.patches.add_help_unique_indexes`.
* DocType fields are in the JSON files, including the new **Conv Assistant Settings `retrieval_mode`** (a shared-looking DocType: please review the one added Select field); run `bench migrate`. Optional `pypdf` for PDFs.
* There is no separate Conversation AI key. The assistant, suggest-reply, summaries, data skills and embeddings all use the common platform AI integration (`providers/factory.py`: the platform setting or the Company override). Vector search needs a separate embeddings provider that someone adds; until then the Company is in keyword mode. Never ask the owner for an embeddings key.

### Support assistant page
`api_v1_conversations_ai.get_knowledge_summary` (GET, rate limited, needs `manage_assistant`, no Company argument: it is resolved on the server) returns `knowledge.plain_summary(...)`: `headline`, `sources`, `passages`, `last_refresh`, `stale`, `failed`, `mode`, `mode_label`, `mode_text`, `mode_notes`, `claude_on`, `embedding_on`, `embedding_text`, `attention[{source,title,problem}]`. The Knowledge tab shows it as a card above the source list. The card is hidden for anyone refused (the page still works).

### Unique indexes
`patches/add_help_unique_indexes.py`: Help Article (portal, locale, slug), Help Category (portal, slug), Help Portal (slug) and (custom_domain), Conv Assistant Settings (company). Idempotent. If duplicates exist the index is not created and nothing is deleted: the duplicates go to the Error Log ("Unique index skipped") and the next migrate tries again. Empty custom domains become NULL first.

### Settings summary (UI)
`conversations.assistant.knowledge.knowledge_summary(company) -> dict`, Company-scoped and JSON-safe:

```
{"sources": {"total", "by_status": {...}, "by_kind": {...}},
 "chunks":  {"total", "embedded", "flagged", "by_language": {"en","bn","banglish"}},
 "embeddings": {"available": bool, "state": "Not used|Pending|Done|Budget reached|Cap reached|Error", "capacity": 3000},
 "last_indexed_at": "<datetime text>", "stale": <count>,
 "attention": [{"source", "title", "problem"}]}     # plain-language, at most 20
```
Wrap it in a whitelisted method that resolves the Company on the server (never from the browser) and requires the `manage_assistant` right, like `assistant/admin.py`.


## 9. Sources in plain language, limits and the live check

* **State sentences.** `knowledge.source_state(row, now)` (pure) gives each source a label (Ready, Reading, Paused, Could not be read, Out of date, Partly read), a tone and a sentence with its placeholders (`template` + `args`, so the page translates it with `__()`; Bangla in `translations/conv_ca7_bn.csv`, to be merged into `bn.csv` by the lead). Out of date says how many days the old copy is still used (`STALE_DROP_DAYS`, 45); a web page says how often it refreshes; Failed says what to do ("press Refresh"). `list_sources` returns them as `state`, `state_tone`, `state_text`, `state_template`, `state_args`.
* **Size limits, with numbers.** A file over 10 MB: "That file is 12.0 MB and the limit is 10 MB". Beyond the limits below a source is *used in part and says so* ("Partly read: only the first 400 passages are used. Split the source..."): 150 PDF pages, 400,000 characters, 400 passages per source.
* **Web pages are re-checked on every read, not only when added.** `web_sections` re-reads the Company's allowed websites each time (removed from the list: the old copy goes out of date with the settings hint), and `fetch_web` runs the address safety check, robots.txt and the same-host redirect check again. A page that now resolves to a private address keeps its old copy, marked out of date, with "That address cannot be used...".
* **Token cap for "Claude reads everything".** `claude_search.fits` counts `estimate_tokens(passages) + PROMPT_OVERHEAD_TOKENS (600)` against `ALL_TOKEN_CAP` (12,000); exactly at the cap fits, one token over does not and then neither the model nor the budget is touched. Tests: `TokenCapBoundary` in `tests/test_conv_rag_core.py`.
* **Live evaluation.** `scripts/conv_rag_eval_live.py <https url>` runs the English and Bangla questions (40 + 39) through the `playground` API of a sandbox site and prints a table (hit, wrong source, hand-over, correct and missed hand-overs) and an AI-call estimate. It refuses a non-HTTPS URL and a host that does not look like a test site (dev, staging, test, qa, sandbox, preview) unless `--allow-host`; the session cookie comes from `RSA_EVAL_COOKIE` (optional `RSA_EVAL_CSRF`) and is never printed. Use `--limit 5` first; each answered question uses the Company's Support AI budget. Never run it against production.
