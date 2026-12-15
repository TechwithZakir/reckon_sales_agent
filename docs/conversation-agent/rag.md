# Knowledge base and RAG for the Support assistant (CA4)

Clean-room. Nothing here was read or ported from Chatwoot `enterprise/`. Design anchor: `design.md` sections 9 and 10.

## 1. What changed

| Area | Before | Now |
|---|---|---|
| Retrieval | BM25 only | BM25 **plus embeddings**, fused by reciprocal rank (RRF), optional rerank; same 0 to 1 score and floor |
| Chunking | one function in `knowledge.py` | `assistant/chunking.py`: heading-aware, 160 words, 20 words overlap, language tag (`en`, `bn`, `banglish`), dedupe |
| Documents | read in the worker | read by a **separate Python process** (`extract_isolated`): minimal environment, memory ceiling (where the OS has one), 40 s limit, 10 MB, 150 PDF pages, 400,000 characters |
| Web pages | safe fetcher | + robots.txt, same-host check on the final address, weekly refresh, stale marking |
| FAQ | one question and answer | one pair, or a pasted list written as `Q: ... A: ...` (also `Question:`/`Answer:`, `প্রশ্ন:`/`উত্তর:`) |
| Retrieved text | quoted as data | + instruction-like sentences are **removed** before a passage can reach a model, and an answer that repeats one fails verification |

## 2. Files

`assistant/chunking.py` (pure), `assistant/embeddings.py` (the background job), `assistant/rerank.py` (pure), `assistant/retrieve.py` (`hybrid_rank` pure, `search` Frappe), `assistant/knowledge.py` (sources, extraction, indexing, summary), `assistant/answer.py` (`scan_injection`, `defang`, `instruction_echo` check, `sources_line` for listed web hosts), `providers/embeddings.py` (interface, fake, OpenAI-compatible adapter).

## 3. Sources

Per source: kind, status (`Active`, `Paused`, `Processing`, `Failed`), `chunk_count`, `last_indexed_at`, plain-language `error`, and new `stale`, `stale_since`, `refresh_days`, `embedding_state`, `embedded_count`, `embedding_note`. Add, re-index, pause and delete already exist in `assistant/admin.py` (unchanged); deleting a source deletes its chunks and vectors; the original document stays in the Company's Drive (never in Frappe `File`).

* Help articles and approved Knowledge items: unchanged (on-publish re-index).
* Uploaded documents: PDF (needs `pypdf` on the bench; without it the error says so in plain words), DOCX, TXT, MD, HTML, CSV.
* Web pages: only hosts the Company listed in `web_allowed_domains`; public addresses only (`url_safety`); `robots.txt` must allow it (and be readable); a redirect that ends on another host is refused. `knowledge.refresh_web_sources` (daily) re-reads pages older than `refresh_days` (default 7).
* Pasted FAQs: see table above.

### Stale sources
A re-read that fails (page gone, document moved) keeps the last good chunks, sets `stale`, and writes "Showing the last saved copy. ..." in the source's error. Stale chunks score x0.85. After 45 days stale (`retrieve.STALE_DROP_DAYS`) they are not retrieved at all. A first read that fails is `Failed`. Unpublished articles and unapproved items are dropped at query time even before the index catches up (unchanged).

## 4. Retrieval

`retrieve.hybrid_rank(company, query, terms, chunks, k, language, query_vec, model, rerank)`:

1. **Company filter first.** Every chunk must carry its Company; others, and chunks without one, are dropped before anything is scored.
2. Instruction-like sentences are removed (`answer.defang`); a chunk that is only an attack is dropped.
3. BM25 top 24; cosine top 24 (only chunks whose `embedding_model` equals the query vector's model and cosine above 0.25).
4. RRF (k=60) of the two ranks, x1.1 for the customer's reply language, x0.85 for stale sources.
5. Heuristic rerank of the top 12 (title and heading coverage, in-order run of the question's words; shifts about five places at most; scores never rise). `rerank.set_model_reranker` can plug in a model. Off with site config `rsa_rag_rerank: 0`.
6. **Confidence** (the number the Company's floor and the graph use) = larger of lexical score and calibrated cosine, plus 15% of the smaller, x stale factor, +0.02 for language. Still 0 to 1, so `retrieval_floor` (default 0.35) works as before. Below the floor the graph hands over.

No embeddings (no key, no budget, provider error, no vectors yet): steps 3 is skipped and the result is the old lexical one. Nothing is shown to the customer and nothing errors.

Citations carry the chunk's URL: a help path, or the web page address. The customer's "Sources" line shows help paths, and https addresses only when `answer.customer_text`/`sources_line` is given the Company's allowed hosts (see lead notes).

## 5. Embeddings

* **Storage**: on the chunk, `embedding` (Long Text, `q8:` + base64 of one signed byte per dimension, about 700 bytes at 512 dimensions) and `embedding_model`. No vector extension needed; portable to any database. Search compares in pure Python (cosine fallback is the only path). A different model's vectors are never compared and are re-computed.
* **Cap**: `embeddings.MAX_EMBEDDED_PER_COMPANY = 3000` vectors per Company (about 2 MB). Beyond it chunks stay lexical and the state says "Cap reached".
* **Job**: `embeddings.embed_pending(company, source=None)` queued after every index (`kb-embed:<company>`, deduplicated). 32 chunks per batch, at most 40 batches per run. Each batch is one metered call (`usage.reserve_ai`, the Support AI quota and daily cap) made before the provider is called. States: Not used, Pending, Done, Budget reached, Cap reached, Error. Query embedding at answer time is one metered call too; if it fails the search is lexical.
* **Provider**: `providers.embeddings.get_embedder(company)` reuses `providers.factory.get_llm` (Company override, billing pause, keys). OpenAI: model `text-embedding-3-small`, 512 dimensions. Local OpenAI-compatible server: needs `rsa_embedding_model` in site config. Anthropic has no embeddings: lexical. Site config: `rsa_embedding_model`, `rsa_embedding_dimensions`, `rsa_fake_embeddings` (offline fake for a sandbox).
* Nothing secret in logs: errors carry plain text only; keys and chunk text are never logged or put in an error.
* The public Help Center search stays lexical on purpose (open to anyone, unmetered).

## 6. Prompt-injection defence

Retrieved text (a page, a PDF, a pasted FAQ) is data. Layers: (1) at index time chunks with instruction-like wording get `flagged`; (2) at query time `defang` replaces those sentences with `[instruction-like text removed]` and the embedded text is defanged too; (3) `graph.passage_block` and the skill runner still fence passages as DATA and strip our own delimiters (unchanged); (4) `verify_answer` fails an answer that contains instruction-like text (`instruction_echo`) or prompt markers; (5) links outside the Company's hosts are removed (unchanged). The patterns are English and Bangla (`answer.INJECTION`); add a test row when you add a pattern.

## 7. Evaluation

`tests/data/conv_eval_questions.json` now also has `concepts` (what the offline fake embedder treats as the same meaning), `banglish` (12 questions, scored at retrieval level because the scripted model is extractive) and `leak` (10 cross-Company questions, whole chain). Run: `tests/test_conv_rag_eval.py`, which also checks that with **no sources** every question (about 100) is handed over with no text, no citation and no model call. Re-run with a real embedding model and a real answer model before turning Auto reply on for a Company.

## 8. For the lead (registrations)

* Scheduler: `reckon_sales_agent.conversations.assistant.knowledge.refresh_web_sources` (daily).
* Patch (add to `patches.txt`): `reckon_sales_agent.patches.add_help_unique_indexes`.
* DocType fields are in the two JSON files; run `bench migrate`. Optional `pypdf` for PDFs.
* There is no separate Conversation AI key. The assistant, suggest-reply, summaries, data skills and embeddings all use the common platform AI integration (`providers/factory.py`: the platform setting or the Company override). Embeddings need an embeddings model the common integration can serve; until then the assistant answers from the lexical search. If the platform provider cannot give embeddings, ask the lead before building anything special.

### Support assistant page
`api_v1_conversations_ai.get_knowledge_summary` (GET, rate limited, needs `manage_assistant`, no Company argument: it is resolved on the server) returns `knowledge.plain_summary(...)`: `headline`, `sources`, `passages`, `last_refresh`, `stale`, `failed`, `embedding_on`, `embedding_text`, `attention[{source,title,problem}]`. The Knowledge tab shows it as a card above the source list. The card is hidden for anyone refused (the page still works).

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
