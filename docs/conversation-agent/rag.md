# Knowledge base and RAG for the Support assistant (CA4)

Clean-room. Nothing here was read or ported from Chatwoot `enterprise/`. Design anchor: `design.md` sections 9 and 10.

## 1. What changed

| Area | Before | Now |
|---|---|---|
| Retrieval | BM25 only | **Anthropic only: lexical BM25 plus an optional Claude step (search words, rerank). No vector search.** Same 0 to 1 score and floor |
| Chunking | one function in `knowledge.py` | `assistant/chunking.py`: heading-aware, 160 words, 20 words overlap, language tag (`en`, `bn`, `banglish`), dedupe |
| Documents | read in the worker | read by a **separate Python process** (`extract_isolated`): minimal environment, memory ceiling (where the OS has one), 40 s limit, 10 MB, 150 PDF pages, 400,000 characters |
| Web pages | safe fetcher | + robots.txt, same-host check on the final address, weekly refresh, stale marking |
| FAQ | one question and answer | one pair, or a pasted list written as `Q: ... A: ...` (also `Question:`/`Answer:`, `প্রশ্ন:`/`উত্তর:`) |
| Retrieved text | quoted as data | + instruction-like sentences are **removed** before a passage can reach a model, and an answer that repeats one fails verification |

## 2. Files

`assistant/chunking.py` (pure), `assistant/claude_search.py` (the optional Claude step), `assistant/rerank.py` (pure), `assistant/retrieve.py` (`rank_for_company` pure, `search` Frappe), `assistant/knowledge.py` (sources, extraction, indexing, summary), `assistant/answer.py` (`scan_injection`, `defang`, `instruction_echo` check, `sources_line` for listed web hosts).

## 3. Sources

Per source: kind, status (`Active`, `Paused`, `Processing`, `Failed`), `chunk_count`, `last_indexed_at`, plain-language `error`, and new `stale`, `stale_since`, `refresh_days`. Add, re-index, pause and delete already exist in `assistant/admin.py` (unchanged); deleting a source deletes its chunks; the original document stays in the Company's Drive (never in Frappe `File`).

* Help articles and approved Knowledge items: unchanged (on-publish re-index).
* Uploaded documents: PDF (needs `pypdf` on the bench; without it the error says so in plain words), DOCX, TXT, MD, HTML, CSV.
* Web pages: only hosts the Company listed in `web_allowed_domains`; public addresses only (`url_safety`); `robots.txt` must allow it (and be readable); a redirect that ends on another host is refused. `knowledge.refresh_web_sources` (daily) re-reads pages older than `refresh_days` (default 7).
* Pasted FAQs: see table above.

### Stale sources
A re-read that fails (page gone, document moved) keeps the last good chunks, sets `stale`, and writes "Showing the last saved copy. ..." in the source's error. Stale chunks score x0.85. After 45 days stale (`retrieve.STALE_DROP_DAYS`) they are not retrieved at all. A first read that fails is `Failed`. Unpublished articles and unapproved items are dropped at query time even before the index catches up (unchanged).

## 4. Retrieval: Anthropic only, lexical plus Claude rerank, no vector search

Anthropic is the single AI provider (owner decision), reached only through `providers.factory.get_llm` (platform setting or the Company's override). There is no embeddings model, no vector store and no extra key.

`retrieve.rank_for_company(company, query, terms, chunks, k, language, rerank)` is pure and free:

1. **Company filter first.** Every chunk must carry its Company; others, and chunks without one, are dropped before anything is scored.
2. Instruction-like sentences are removed (`answer.defang`); a chunk that is only an attack is dropped.
3. **BM25** over Bangla and English tokens (`helpcenter.search.normalise`: NFC, Bengali digits, joiners, no stemming; a word of 3+ letters also matches by its start at half weight). Title and heading count double. The Company's **synonyms** (Conv Assistant Settings, `price, cost, fee` per line, Bangla words allowed) add words to the question before ranking.
4. x0.85 for stale sources; +0.02 and a tie-break for the customer's reply language.
5. Free heuristic rerank of the top 12 (coverage, in-order run; about five places at most; scores never rise). Off with site config `rsa_rag_rerank: 0`.
6. The score is still 0 to 1, so `retrieval_floor` (default 0.35) works as before; below it the graph hands over.

`assistant/claude_search.improve` then adds the **optional Claude step**, only when the lexical result is weak or ambiguous (so a clear answer costs no AI call):

* **Widen** (best score under 0.55 or nothing found): Claude turns the question (English, Bangla or Banglish) into up to 8 search words (`expand`). They only widen the lexical search; the question's own words that no passage contains are dropped from the score, and a score reached this way is multiplied by 0.9.
* **Rerank** (the two best scores within 0.12): Claude orders the top 10 to 15 candidates (`rerank_with_claude`). It can only reorder passages the lexical search already found; scores are never raised, so Claude cannot turn a weak match into a confident answer.
* Both calls: the question and passages are sent as data (the system text says so, passages are already defanged and belong to the asking Company only), the reply is JSON-validated (words cleaned, numbers checked against the candidate list), and **each call is metered first** with `usage.reserve_ai` (Support AI quota and daily cap).
* **Fallback**: no AI set up, budget spent, provider error, unusable reply, or site config `rsa_rag_claude: 0` all return the plain lexical result silently. Nothing is shown to the customer and nothing errors.

Citations carry the chunk's URL: a help path, or the web page address. The customer's "Sources" line shows help paths, and https addresses only when `answer.customer_text`/`sources_line` is given the Company's allowed hosts.

The public Help Center search stays lexical on purpose (open to anyone, unmetered).

## 5. Removed: embeddings

Earlier work added OpenAI-style embeddings, stored vectors and a "search by meaning" switch. All of it is gone: `providers/embeddings.py`, `assistant/embeddings.py`, the `embedding`, `embedding_model`, `embedding_state`, `embedded_count` and `embedding_note` DocType fields, the `rsa_embedding_*` and `rsa_fake_embeddings` site settings, and the page's "meaning" pill. Old columns stay in the database untouched until someone drops them; nothing reads them.

## 6. Prompt-injection defence

Retrieved text (a page, a PDF, a pasted FAQ) is data. Layers: (1) at index time chunks with instruction-like wording get `flagged`; (2) at query time `defang` replaces those sentences with `[instruction-like text removed]` and the embedded text is defanged too; (3) `graph.passage_block` and the skill runner still fence passages as DATA and strip our own delimiters (unchanged); (4) `verify_answer` fails an answer that contains instruction-like text (`instruction_echo`) or prompt markers; (5) links outside the Company's hosts are removed (unchanged). The patterns are English and Bangla (`answer.INJECTION`); add a test row when you add a pattern.

## 7. Evaluation

`tests/data/conv_eval_questions.json` has the English and Bangla sets (40 and 39 questions, unchanged), `concepts` (which words the scripted Claude treats as the same idea), `banglish` (12 questions, scored at retrieval level because the scripted model is extractive) and `leak` (10 cross-Company questions, whole chain). `tests/test_conv_rag_eval.py` runs them with a scripted Claude: plain lexical never answers from the wrong source; the Claude step finds what words miss; a failing or budget-less Claude changes nothing; no sources means every question (about 100) is handed over with no text, no citation and no model call. Run the real-Claude version before turning Auto reply on for a Company.

## 8. For the lead (registrations)

* Scheduler: `reckon_sales_agent.conversations.assistant.knowledge.refresh_web_sources` (daily).
* Patch (add to `patches.txt`): `reckon_sales_agent.patches.add_help_unique_indexes`.
* DocType fields are in the two JSON files; run `bench migrate`. Optional `pypdf` for PDFs.
* There is no separate Conversation AI key. The assistant, suggest-reply, summaries, data skills and the Claude search step all use the common platform AI integration (`providers/factory.py`: the platform setting or the Company override). Anthropic only.
* Migrate: the removed DocType fields need `bench migrate` (columns are left in place).

### Support assistant page
`api_v1_conversations_ai.get_knowledge_summary` (GET, rate limited, needs `manage_assistant`, no Company argument: it is resolved on the server) returns `knowledge.plain_summary(...)`: `headline`, `sources`, `passages`, `last_refresh`, `stale`, `failed`, `claude_on`, `claude_text`, `attention[{source,title,problem}]`. The Knowledge tab shows it as a card above the source list. The card is hidden for anyone refused (the page still works).

### Unique indexes
`patches/add_help_unique_indexes.py`: Help Article (portal, locale, slug), Help Category (portal, slug), Help Portal (slug) and (custom_domain), Conv Assistant Settings (company). Idempotent. If duplicates exist the index is not created and nothing is deleted: the duplicates go to the Error Log ("Unique index skipped") and the next migrate tries again. Empty custom domains become NULL first.

### Settings summary (UI)
`conversations.assistant.knowledge.knowledge_summary(company) -> dict`, Company-scoped and JSON-safe:

```
{"sources": {"total", "by_status": {...}, "by_kind": {...}},
 "chunks":  {"total", "flagged", "by_language": {"en","bn","banglish"}},
 "claude_step": bool,        # the optional Claude step can run (AI set up and not switched off)
 "last_indexed_at": "<datetime text>", "stale": <count>,
 "attention": [{"source", "title", "problem"}]}     # plain-language, at most 20
```
Wrap it in a whitelisted method that resolves the Company on the server (never from the browser) and requires the `manage_assistant` right, like `assistant/admin.py`.
