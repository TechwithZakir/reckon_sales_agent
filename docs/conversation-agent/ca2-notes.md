# CA2 notes: inbox, settings and reports screens

Everything is written against `design.md` section 7 and the CA1 files present in the tree. Nothing has been run in a real browser yet.

## Screens
- **Inbox** (`sales-inbox`): rail, list, thread, details. Under 1100 px the rail and details become overlays; under 768 px one pane at a time.
- **Settings** (`conversation-settings`): Inboxes (with editor tabs), People, Teams, Labels, Quick replies, Macros, Rules, Working hours, Reply-time promises, Customer rating, Extra details, My alerts, Data. Links to Chat & channels and the assistant.
- **Reports** (`conversation-reports`): 7/30/90 days or custom, tiles, daily bars, by person/team/label/channel, assistant, CSV for managers.

## Keyboard
`j`/`k` next/previous, `r` reply, `n` note, `e` resolve, `z` snooze, `a` assign to me, `/` search, `[` `]` panes, `?` help, `Esc` close, `Ctrl/Cmd+Enter` send.

## Empty, loading and error states
Every list and pane has a plain sentence for empty, a skeleton while loading, and a retry line on error. Offline shows a bar and keeps polling.

## Screenshot checklist (for the lead, in a real browser)
1. Inbox light and dark, three panes. 2. Mobile list, thread, details. 3. A breached SLA card. 4. A private note and an assistant draft waiting for approval. 5. Composer with `/` picker and AI menu. 6. Each settings section and the inbox editor tabs. 7. Reports with data and empty. 8. Open a Conversation DocType list as a business role: it should land on the page.

## Folded menu bug (2026-12-15)

Owner report: after folding the left pane (menu, inboxes, channels) on a wide screen, it vanished and nothing brought it back.
Cause: `.cv.rail-folded .cv-rail { display: none }` hid the pane that held the only fold button.
Fix: from 1280px up a folded menu stays a 48px strip with one always-visible "Show the menu" button in the same top row
(`data-act="unfold-rail"`); keyboard focus moves to the toggle now showing. Below 1280px the menu is an overlay or icon rail, so a stale
folded value does nothing there. "Reset layout" is in the keyboard shortcuts dialog (`?`): it restores list, menu and details and
clears the stored choice. State is in localStorage per browser. Cache version `?v=20261215b`.
Tests: `test_folded_menu_can_always_be_opened_again`, `test_layout_can_be_reset_and_is_translated`. Not yet checked in a browser (needs a deploy).

## Font from the Desk theme (2026-12-15)
Headings, buttons and fields on the Conversations screens now use `font-family: inherit`, so the font comes from the Desk theme; the h2/h3/h4
sizes are set by us (the right pane's section titles were showing the larger Desk heading size). Cache version `?v=20261215c`.

## Reports and settings round (2026-12-16)
- Reports: two new views from real data, "Customer rating over time" (average per day) and "Busiest hours" (conversations started per hour, site local time). They come with the overview answer (`csat_trend`, `busiest_hours` in `conversations/reports.py`; counts only, no message text, Company-scoped as before). Both draw as plain-box charts with a spoken summary (`role="img"` + `aria-label`) and a plain-language empty text. The tables have a hidden caption.
- Fixed: the tiles and tables looked for different field names than the server sends (`first_response_minutes`, `total`, `median_first_response_minutes`, ...), so response times could show "–". Both spellings are read now.
- Settings: Edit and Delete buttons now name the item for screen readers ("Edit {name}"); the list has a name and the count is announced. Every section already had an empty state and a plain error with Try again.
- Cache version `?v=20261216b`. Tests: `HoursAndTrend` (python), the "reports:" check in the node harness. Not yet checked in a browser (needs a deploy).
