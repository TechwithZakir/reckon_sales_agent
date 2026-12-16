# CA6 notes: responsive QA and two findings (2026-12-14)

## What was checked, and how
The sandbox needs a sign-in the agent cannot do, so the layout was checked in the built-in browser on a **static page that loads the
real `conv.css`** with hand-written sample markup (Bangla names, long unbroken words, a long link) at 375, 768 and 1100 px
(`resize_window`). The real screens (live data, menus, composer pop-ups) are **not** yet checked on the sandbox.

Fixed from that check:
- The list header used `flex-wrap`; its full-width tabs squeezed onto the title line and overlapped it. Head parts now stack.
- Headers and the composer no longer shrink in a short pane.
- At 1100 px on screen the Desk sidebar leaves ~880 px, which crushed the thread to ~220 px. The icon-rail layout now applies up to
  1279 px; four panes start at 1280 px.
- Phone "me" button was 42 px high; now 44 px.
Phone checks at 375: no horizontal scroll in the list, thread, details and menu panes; all targets >= 44 px; Bangla wraps, not clipped.

## "Not permitted" popup (403 on list_conversations)
Not a bug in our call: the page already calls with `silent: true`, but Frappe's own 403 handler shows "Not permitted" whatever `silent`
says. A one-off 403 is what an expired or replaced session (Guest) or a not-yet-granted role returns. Our part: the live poll
(`listChanges` every 30 s) kept calling after sign-out and could raise the box repeatedly; it now stops when `frappe.session.user`
is Guest. If it still appears right after a fresh sign-in, check the user's role for the Conversations pages on that site (needs the bench; not checked here).

## "Syncing" status
`Syncing` is what the page shows when `frappe.realtime.socket.connected` is false (it then polls every 30 s, so nothing is lost).
Socket.io errors on port 9000 in nginx mean the site's socket.io process is not running or nginx does not proxy `/socket.io` to it.
That is bench/server configuration, not our code. Fix on the server: start `node socketio.js` (supervisor/`bench start`), and make sure
the nginx `location /socket.io` points at that port. Not touched (no deploy).

## Accessibility pass (2026-12-16)
- Conversation list is now a plain list of buttons; the open one carries `aria-current="true"`. The old `listbox`/`option` roles promised arrow-key behaviour that did not exist and put a button inside an option.
- Menu fold/unfold buttons carry `aria-expanded`, so the folded strip says what it does.
- Tabs (list, thread, details, settings, reports) move with Left/Right/Home/End (reversed in RTL), one handler in `conv_app.js`.
- Focus rings inside scrolling lists use a negative offset so they are not clipped; muted text fallback darkened to #5b6270 (about 5.5:1 on the grey panels).
- Already in place: `:focus-visible` ring, reduced motion, forced colours, RTL, 44px targets on phones.
- Bangla: line-height 1.5 to 1.55 and `overflow-wrap: anywhere` on names, previews, bubbles, details (checked at 375/768/1100 in the earlier mock QA).
- Needs a real phone or the owner: screen-reader pass (TalkBack/VoiceOver), live data with very long Bangla names, keyboard walk on the sandbox once signed in.
- JS version string is `?v=20261216a`.

## WhatsApp in the inbox (WA3, 2026-12-17)
- Outgoing messages show a tick plus the plain word (Sending, Sent, Delivered, Read, Failed). The tick is `role="img"` with an `aria-label`; a failed message shows the plain reason and a "Try again" button (`retry_delivery`).
- WhatsApp conversations ask `list_whatsapp_templates(id)` after opening. When `window_open` is false (or `send_reply` answers "More than 24 hours..."), the reply box is switched off, the reason is shown and "Send a template" opens an inline picker: radio list, one text field per `{{n}}`, live preview, then `send_whatsapp_template(id, template, params=JSON list)`. Private notes stay available. Escape closes the picker and returns focus to its button.
- Messages marked `sent_outside_inbox` / `outside_inbox` / sender type External or Outside show "Agent (sent outside the inbox)" and always show their header.
- WhatsApp already had an icon in the list and a Channel filter entry.
- Both endpoints are marked "soon" in `conv_api.js`: if the server lacks them the screen simply stays a normal composer. Waiting for CA1 to push them.
- Bangla rows: `translations/conv_ca6_bn.csv` (9 rows) to be merged into bn.csv by the lead.

## Orders in the customer panel (WA5, 2026-12-17)
- "Orders" section in the details pane: up to 10 recent sales orders from `get_contact_orders(conversation)`, each a link to `/desk/sales-order/<order>` (new tab) with date, status, delivery, delivered percent and total. No addresses are shown or requested.
- Loaded lazily: only when the details pane can be seen (wide screen, or the phone/tablet details pane opened), once per conversation, never blocking the thread. `empty`, `denied` and errors show the server's plain message or a plain fallback.
- Bangla rows in `conv_ca6_bn.csv`. Not yet seen with real orders or on a real phone.

## WhatsApp connection state (ES3-UI, 2026-12-17)
- `get_conversation` returns `whatsapp: {state, reconnect, own}`. When `reconnect` is true (or the template list says so) the composer shows "WhatsApp is disconnected. Reconnect it to send messages." with a "Reconnect WhatsApp" button that opens Conversations settings, WhatsApp card (`conversation-settings/whatsapp`), and the reply box and Send are disabled. Notes still work. A closed 24-hour window reason is shown under it; templates are not offered while disconnected.
- The template picker has a small "Refresh" link (`refresh_whatsapp_templates`).
