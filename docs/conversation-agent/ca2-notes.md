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
