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
