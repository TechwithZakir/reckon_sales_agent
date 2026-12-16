# Coverage map (sprint MAP1)

Page `prospect-map` ("Coverage Map") shows how many prospects the Company has per **city** and **business type**, so a manager sees
where the territory is covered and where it is thin.

* **No map tiles.** Google's terms limit storing and displaying coordinates, so the view is a table with a heat colour and a number in
  every cell (one blue hue, light to dark, readable by colour-blind people). The table is the accessible form: each number is a button.
* Click a number: opens `sales-review` filtered by that city, business type and status (`frappe.route_options` with `city`, `industry`,
  `review_status`; the review page now reads them once on load).
* **Cities you search with few prospects**: the places named in the Company's campaigns (`Sales Discovery Campaign.locations`) with fewer than 5 prospects.
* **CSV export** of the counts; cells that start with `=`, `+`, `-` or `@` are prefixed with `'` so a spreadsheet does not run them.
* Caps: 40 cities, 15 business types (the rest grouped as "Other"), 20,000 prospects counted. The page says when something is hidden or capped.
* Merged prospects are not counted. The Company comes from the logged-in user; reading needs a Sales Agent role.
* There is no "area" field on Sales Prospect, so the grid is city by industry. An area view needs a field (a lead request).

Files: `prospectmap/aggregate.py` (pure), `api_v1_prospectmap.py` (`get_coverage`, `get_coverage_csv`), `page/prospect_map`.
For the lead: add a workspace shortcut to `prospect-map` in `workspace_sidebar/sales_agent.json`.

## Polish (LA-MAP)
* Empty states: no prospects (button "Find customers" opens `lead-finder`), a filter with no match (button "Show all prospects"), and no
  named cities (button "Choose cities"). There are no stored coordinates and no map tiles, so there is no "no coordinates" state.
* Loading text, and a plain error with "Try again" (the server's error is never shown). CSV failure shows a short alert.
* Phone width (390px): the filter row wraps, the table scrolls sideways inside its own focusable region, buttons are at least 40px,
  visible keyboard focus. Bangla strings are in `translations/leadmap_bn.csv`.
* The territory picker lives inside `page/lead_finder` (not changed here).
