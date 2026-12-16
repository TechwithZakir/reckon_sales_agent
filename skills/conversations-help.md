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
- A Select field default must be one of its options, and a value the Desk saves (for example a colour picker's hex) must be allowed. Help Portal `colour` is a Data field (`#rrggbb`) for that reason; `tests/test_conv_help_doctypes.py` checks every Select default.
- Public URLs use the portal **slug**, never the record name (`frappe.db.get_value("Help Portal", name, "slug")`). Anything that builds a help link (assistant source chunks, sitemap) must look the slug up.
- Behind the proxy `get_url()` can return `http://`; links shown to customers go through `frappe_ports.https_url` (localhost stays http).
- Portals of a Company without an active Sales Agent subscription answer 404 on purpose (`_entitled`). When a sandbox help page 404s, check the subscription before suspecting routing.
- Help article chunks created before a link fix keep the old URL until the article is re-saved or reindexed.
- A missing article or category on a real portal renders the `notfound` kind (friendly page, status 404, noindex); only an unknown portal slug raises the plain `DoesNotExistError`, so nothing is revealed about portals that do not exist.

## Do not name a Desk page like a doctype
Frappe turns a route such as `help-article` into the *Help Article* doctype (List/Form), so a Page with that name never opens and users see the raw
form. Put the screen under a page whose name matches no doctype (the article editor is `#/help-center/article/<id>`, code in
`public/js/conv/help_article_editor.js`). Test any new Page name against the doctype list.

## WhatsApp automatic replies
Recipe for a stricter channel: keep `policy.decide_send` as the one decision, then add a channel overlay that can only tighten
(`assistant/whatsapp.py`, `apply_whatsapp_policy`). Read the channel facts fresh in the worker (`FrappePorts._whatsapp_facts`), keep the owner's
per-inbox switches off by default (test mode on), make "outside the reply window" a hand-over with a note (never a template), and write one audit entry
per reply with ids only. Apply the same overlay to fixed texts (hand-over, away) or they leak past test mode.
