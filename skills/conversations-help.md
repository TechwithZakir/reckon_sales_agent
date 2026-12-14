# Skill guide: Help Center (conversations, CA4)

Where things are
- Pure logic: `conversations/helpcenter/{render,search,seo,portals,feedback,importer,strings}.py` (no Frappe import at top level).
- Frappe-bound: `articles.py`, `admin.py`; API `api_v1_conversations_help.py` (Desk, logged in) and `api_help_public.py` (guest, public reads).
- Public pages: `www/help/index.{py,html}`, `public/js/help.js`, `public/css/help.css`. Desk pages: `page/help_center`, `page/help_article`.
- DocTypes: Help Portal, Help Category, Help Article (+ Help Article Version, Help Feedback).

Recipes
- New public string: add to `strings.py` (en and bn together) and use it in `index.py`; never hard-code English in the template.
- New allowed HTML tag/attribute: edit the allowlist in `render.py` and add a case to `tests/test_conv_help_render.py` (including an attack case).
- New route: add to `portals.parse_route`, then `tests/test_conv_help_search.py` routes test. Path segments go through `_Segment`; keep `/`, `<`, `>` out.
- New search tuning: `search.py` (BM25-style lexical; stopwords, synonyms per portal). Embeddings are deliberately not used (decision D10); `set_reranker` is the hook.
- New API endpoint: Desk -> `api_v1_conversations_help.py` (call `_require_user(action)` then `_company(ctx)`; no company parameter; `get_/list_` are GET, others POST; rate limit). Guest -> `api_help_public.py` only, read published things only.

Lessons
- Tenant is resolved from the portal row on the server, never from a browser parameter. A guest request names a portal slug; the Company comes from that row.
- Do not put SQL function strings in `fields=` (`test_frappe_compat`); count in Python.
- Test XSS with real tags only; Markdown text is escaped, so check the produced tags.
- Composite unique indexes (portal+locale+slug etc.) are recommended patches (lead-owned); code enforces uniqueness meanwhile.
