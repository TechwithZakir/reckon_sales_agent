# Social Content screens: how they are styled

Six pages (hub, calendar, composer, library, ideas, performance) share `public/css/content.css` and `public/js/content/*`.

## Rules that must hold
1. Colours come from the Aura theme's `--aura-*` tokens, read once into `--ct-*` at the top of `.rsa-ct` (accent, solid, hover, line,
   text, muted, ok-fg, warn-fg, bad-fg). Dark mode is the token overrides; this file has no dark rules and no hex colours outside
   those fallback lines. Tinted backgrounds use `color-mix(in srgb, var(--ct-ok) 14%, var(--ct-bg))`.
2. Today's border, the "+" buttons and the selected tab use `--ct-accent`, so they follow the chosen accent colour.
3. Font sizes use the Desk scale (`var(--text-sm, 12px)`), never a bare pixel size.
4. No `style=` in page scripts (the meter width is the one dynamic value). Use the classes `rsa-ct-h0`, `rsa-ct-top0`, `rsa-ct-mt`,
   `rsa-ct-nomargin`, `rsa-ct-pre`, `rsa-ct-sr`, `rsa-ct-warnline`.
5. A channel chip is a label around a hidden checkbox: the focus ring is `.rsa-ct-tab:has(input:focus-visible)`.
6. Every server string in HTML goes through `e()`. A string that goes into `frappe.confirm` is HTML too: escape it (SC-004).
7. A required box in a dialog is checked with `rsa_content.needText(dialog, field, value, message)`: the message sits under the box.
   Never use `reqd: 1` on a name box (it opens the stock "Missing Values" window).
8. Every page sets its tab title on each visit (`on_page_show` calls `page.set_title`). Names are the sidebar names:
   Content Hub, Content Calendar, Post Composer, Content Library, Content Ideas, Performance.
9. A button that saves or sends is locked while it runs (`savingLib`, `d.disable_primary_action()`), so a double click makes one record.
10. Bump `V` in the six page files together with any change to the shared files, or the old files stay cached.
