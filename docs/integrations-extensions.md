# Extending the Integrations page

The Integrations page (`/desk/sales-agent/sales-channels`) is a tile gallery with a slide-in panel. Another installed Frappe
app can add its own categories, tiles and panels to it (for example the Commerce Agent's Stores and Couriers). With no
extension installed the page behaves exactly as before.

An extension has two parts: a **script** (tiles, panel body, panel wiring) and an optional **server hook** (data).

## 1. The script registry

Load your script with the Frappe `page_js` hook. Create the registry with the same guard the page uses, so load order does
not matter (whoever runs first creates it):

```js
frappe.rsa_integrations = frappe.rsa_integrations || { extensions: [], register(ext) { this.extensions.push(ext); } };
frappe.rsa_integrations.register({ ... });
```

The page reads `frappe.rsa_integrations.extensions` every time it renders. If you register after the page is shown, the
tiles re-render at once.

An extension object:

| Field | Meaning |
|---|---|
| `key` | Your extension's name, e.g. `"commerce"`. |
| `categories` | `[[key, label], ...]`. Appended to the category chips. A key that already exists is ignored. |
| `tiles` | Same shape as the built-in tiles: `{ key, cat, name, desc, glyph \| mark, color, state }`. Tile keys must be unique across the page. |
| `body(hub, key, d)` | Returns the panel's HTML string for the tile `key`. Used instead of the built-in body. |
| `bind(hub, panel, key, d)` | Wires the panel after the built-in generic wiring (Save buttons, copy buttons, account switches). `panel` is a jQuery object. |

`state(d)` returns `[state, text]` where state is `"on"` (Connected), `"warn"` (Needs attention), `"off"` (Not connected) or
`"na"` (Unavailable). Extension tiles count in the totals, search, status filters and the Set up / Manage buttons.
`glyph` is a built-in icon name (`mail`, `send`, `chat`, `phone`, `cpu`, `form`, `shield`, `search`, `spark`, ...); use
`mark` for a letter mark instead.

`d` is the page's data (`overview()`); your data is `d.ext.<key>`.

### Helpers on `hub` (kept stable)

`hub.call(method, args)` calls a method in this app's `api_channels` (Company added for vendors); for your own server methods
use `frappe.xcall`. `hub.section(title, html)`, `hub.fields(list, source, scope)`, `hub.steps(list)`,
`hub.copy_row(label, url)`, `hub.refresh(d, message)` (re-render with new data), `hub.close()`, `hub.data` (the last
`overview()` result).

### Failures never break the page

An exception in `state` shows the tile as **Unavailable**; in `body` the panel shows a short "not available" message; in
`bind` the error is logged to the console. Other tiles are unaffected.

## 2. Server data: `sales_agent_integration_data`

In your app's `hooks.py` (not this app's):

```python
sales_agent_integration_data = ["my_app.integrations.data"]
```

Each path is a function `fn(company) -> dict`. `company` is resolved on the server from the session; nothing comes from
the browser. `overview()` merges the returned dicts by top-level key into `ext`. A function that raises or returns a
non-dict is logged (`frappe.log_error`) and skipped.

Return only what the panel needs. Never return tokens, API keys or signed URLs: send "is set" booleans, as the built-in
tiles do.

## 3. Minimal example

```python
# my_app/integrations.py
def data(company):
    return {"shop": {"stores": frappe.db.count("My Store", {"company": company})}}
```

```js
// my_app/public/js/sales_integrations.js  (page_js = {"sales-channels": "public/js/sales_integrations.js"})
frappe.rsa_integrations = frappe.rsa_integrations || { extensions: [], register(ext) { this.extensions.push(ext); } };
frappe.rsa_integrations.register({
	key: "shop",
	categories: [["shop", __("Online shop")]],
	tiles: [{ key: "shopify", cat: "shop", name: "Shopify", desc: __("Sync products and orders"), mark: "S", color: "#5e8e3e",
		state: (d) => d.ext.shop.stores ? ["on", __("{0} stores", [d.ext.shop.stores])] : ["off", ""] }],
	body: (hub, key, d) => hub.section(__("Shopify"), hub.fields([{ f: "shop_url", label: __("Store address") }], {}, "shop")),
	bind: (hub, panel, key, d) => panel.find(".sch-save").on("click", () => frappe.xcall("my_app.api.save", { /* ... */ })),
});
```

Tests: `tests/test_integration_extensions.py` (hook merge, and a Node harness for the registry).
