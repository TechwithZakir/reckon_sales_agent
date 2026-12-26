# Conversations UI (inbox, settings, reports)

How the support desk screens are built, so the next change keeps the same shape. Sprint CA2.

## Pages
| Page | Route | Loader |
|---|---|---|
| Inbox | `/desk/sales-agent/sales-inbox[/<conversation>]` | `page/sales_inbox/sales_inbox.js` |
| Settings | `/desk/conversation-settings[/<section>]` | `page/conversation_settings/conversation_settings.js` |
| Reports | `/desk/conversation-reports` | `page/conversation_reports/conversation_reports.js` |

Each loader holds one `V = "?v=YYYYMMDDx"`; bump it, `rc.V` in `conv_i18n.js` and the page JSON `modified` together (Desk caches page JS).

## Files (`public/js/conv/`, one IIFE each, attached to `window.rsa_conv`)
- `conv_i18n.js` words and pure helpers (escape, `formatText`, times, SLA chip, composer helpers, `rc.permissions()`).
- `conv_api.js` the only place that knows server function names. Reads are `GET`, writes `POST`; replies are `{ok, data|error}`.
  `soon` rows are not on the server yet and show a plain "not ready" message.
- `conv_live.js` realtime hint (`rsa_conv`) plus a 30 s poll when the socket is down.
- `conv_list.js`, `conv_thread.js`, `conv_contact.js` HTML builders (pure, testable under Node).
- `conv_composer.js` reply/note, `/` quick replies, `@` mentions, macros, AI menu.
- `conv_app.js` the three-pane page controller. `conv_settings.js`, `conv_reports.js` the other two pages.
- `conv_routes.js` sends Desk list/form routes of the Conversation DocTypes to these pages (business roles only).

## Rules that must hold
1. Never put a server string into HTML without `rc.e()` or `rc.formatText()` (escape first, then safe marks).
2. Never send a Company; the server works it out.
3. Attachments show a name and size only. No drive id, no link, no signed URL reaches the page.
4. Colours come from `--aura-*` tokens; the dark look is token overrides only (`[data-theme="dark"]`).
5. Every label is `__("...")` in plain language, with a Bangla row in `translations/bn.csv` or `conv_ca2_bn.csv`.
6. AI help is optional: `conv:copilot:suggest` in, `conv:copilot:use` out; a failure never blocks writing.

## Tests
`tests/test_ui_conv_static.py` (syntax, function table vs the server's whitelist and methods, labels, loaders) and
`tests/test_ui_conv_node.py` + `tests/conv_ui_harness.js` (XSS corpus, helpers, GET/POST, live fallback with a fake server).

## Lessons
- A state-change guard that compares the new state with itself never fires: keep "what was shown" separate from "what is true"
  (found in `conv_live.js`: offline was never reported).
- Close menus with a capture-phase document click, or the click that opens one also closes it.

## Layout and responsive rules (CA2 follow-up)
- Desktop >= 1280px: rail | list | thread | details. Tablet 768-1279px (the Desk sidebar takes ~220px, so 1100 on screen is only ~880 for the page): a 56px icon rail (text hidden by CSS), list, thread;
  the details panel slides over. Phone <= 767px: one pane at a time (`data-pane` = rail | list | thread | details), a bottom
  bar (`.cv-bottombar`: menu, conversations, customer details) except while a thread is open, Back buttons in each pane.
- Phone details: 44px touch targets (48px bottom bar), 16px input text (no zoom jump), `env(safe-area-inset-*)`,
  `100dvh` plus `--cv-vvh` from `visualViewport` so the composer stays above the keyboard, no horizontal scroll.
- Bangla needs taller lines: keep `line-height` >= 1.45 on names, previews and headings; never use fixed heights on text.
- Widget frame (`rsa_widget.css`): under 520px the panel is a full-screen sheet (`100dvh`). Help Center: dark mode via
  `prefers-color-scheme`, 44px links in the top bar, 16px search text.
- Not viewable without a signed-in site: these rules are checked by `tests/test_ui_conv_responsive.py` (media queries, target
  sizes, no fixed wide widths) and by reading, not yet by eye on a phone. Check at 360, 390, 768, 1024, 1440 on the sandbox.
- Bump `V` in the three page loaders and `rc.V` in `conv_i18n.js` together when CSS or JS changes, or the old files stay cached.

## Rule: a hidden pane must keep a way back
Never `display: none` a pane that holds the only control that shows it. Fold to a slim strip with its own button, move focus to
that button, and give users a reset (Reset layout in the `?` dialog). Scope fold rules to the widths where the pane is a column.

## Accessibility rules (CA6)
- Lists of conversations are `ul > li > button` with `aria-current="true"` on the open one. Never use `role="listbox"` unless arrow-key navigation is built.
- Every tablist gets the shared Left/Right/Home/End handler in `conv_app.js`; do not add per-tab key code.
- Fold/unfold and group headers carry `aria-expanded`.
- Focus rings in scrolling panes use `outline-offset: -2px`.

## Rule: field names in two places
The reports screen reads the server's answer; read both the server's names and the older ones, and test with a real-shaped payload (see the "reports:" check in `tests/conv_ui_harness.js`). A chart needs a spoken summary and an empty-state sentence.

## WhatsApp window and templates (WA3)
- Composer state lives in `app.wa` ({window_open, reason, items}); `composer.applyWindow()` locks the text box and shows the template picker. Never send a free reply when `window_open === false`.
- Delivery shows a word and a tick, never only a colour. Failed shows the plain reason and "Try again".
- A handed-over chat (`ai_mode` "Human only") shows `.cv-handback` under the header with `data-act="hand-back"`; without it the chat stays silent for good.
