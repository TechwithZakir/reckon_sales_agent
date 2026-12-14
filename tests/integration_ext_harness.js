/* Node harness for the Integrations page extension contract (run by tests/test_integration_extensions.py).
 * Loads sales_channels.js against a tiny fake of Desk and jQuery and prints one JSON object {name: "ok" | message}. */
"use strict";
const fs = require("fs");
const path = require("path");
const file = path.resolve(__dirname, "..", "reckon_sales_agent", "reckon_sales_agent", "page", "sales_channels", "sales_channels.js");

const results = {};
const must = (c, m) => { if (!c) throw new Error(m || "assertion failed"); };

function fakeNode(store, sel) {
	const node = new Proxy(function () {}, {
		get(_, prop) {
			if (prop === "html") return (v) => { if (v === undefined) return store[sel] || ""; store[sel] = String(v); return node; };
			if (prop === "find") return (s) => fakeNode(store, s);
			if (prop === "data") return () => undefined;
			if (prop === "is") return () => false;
			if (prop === "val") return () => "";
			if (prop === "length") return 0;
			return () => node;
		},
	});
	return node;
}

function boot(raw, preRegistry) {
	const store = {};
	const g = globalThis;
	g.window = g;
	g.window.location = { search: "", origin: "https://x.test", pathname: "/" };
	g.window.history = { replaceState() {} };
	g.document = {};
	g.__ = (s, a) => String(s).replace(/\{(\d+)\}/g, (m, i) => (a && a[i] != null ? a[i] : m));
	g.$ = (x) => (typeof x === "string" && x.startsWith("<") ? Object.assign(fakeNode(store, "root"), {}) : fakeNode(store, "doc"));
	g.$.getScript = () => {};
	g.URLSearchParams = URLSearchParams;
	g.frappe = {
		pages: { "sales-channels": {} },
		utils: { escape_html: (v) => String(v).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`), copy_to_clipboard() {} },
		xcall: () => Promise.resolve({}), show_alert() {}, msgprint() {}, datetime: {},
		ui: { make_app_page: () => ({ add_inner_button() {}, main: {} }) },
	};
	if (preRegistry) g.frappe.rsa_integrations = preRegistry;
	// The root node must keep a single store of rendered html per selector.
	g.$ = (x) => (typeof x === "string" && x.startsWith("<") ? fakeNode(store, "root") : fakeNode(store, "doc"));
	new Function(raw)();
	return { store, page: g.frappe.pages["sales-channels"], reg: g.frappe.rsa_integrations };
}

const DATA = () => ({ fast: {}, ai: {}, webchat: {}, whatsapp: {}, twilio: {}, sms: {}, phone: {}, email: {}, counts: {}, values: {},
	accounts: [], companies: [], ext: { shop: { stores: 2 } }, can_manage: true, outbound_enabled: true });

(async () => {
	const raw = fs.readFileSync(file, "utf8");
	const t = async (name, fn) => { try { await fn(); results[name] = "ok"; } catch (e) { results[name] = String((e && e.stack) || e); } };

	await t("registry is created and works without any extension", () => {
		const { reg } = boot(raw);
		must(reg && Array.isArray(reg.extensions) && typeof reg.register === "function", "registry shape");
		must(reg.extensions.length === 0, "starts empty");
	});
	await t("registry made first by an extension is reused", () => {
		const pre = { extensions: [{ key: "early" }], register(ext) { this.extensions.push(ext); } };
		const { reg } = boot(raw, pre);
		must(reg === pre, "same object");
		reg.register({ key: "late" });
		must(reg.extensions.length === 2, "register still pushes");
	});
	await t("hub renders extension tiles, categories and counts", () => {
		const { page, store, reg } = boot(raw, undefined);
		reg.register({ key: "commerce", categories: [["shop", "Online shop"]],
			tiles: [{ key: "woo", cat: "shop", name: "WooCommerce", desc: "d", glyph: "spark", color: "#111", state: (d) => ["on", d.ext.shop.stores + " stores"] }] });
		const wrapper = {}; page.on_page_load(wrapper);
		wrapper.hub.render(DATA());
		const root = store.root || "";
		must(root.includes('data-cat="shop"') && root.includes("Online shop"), "category chip");
		must(store[".sch-tiles"].includes('data-key="woo"') && store[".sch-tiles"].includes("2 stores"), "tile " + store[".sch-tiles"]);
		must(store[".sch-status"].includes("Connected"), "status counts");
	});
	await t("late registration re-renders the tiles", () => {
		const { page, store, reg } = boot(raw);
		const wrapper = {}; page.on_page_load(wrapper);
		wrapper.hub.render(DATA());
		must(!store[".sch-tiles"].includes('data-key="late"'), "not yet");
		reg.register({ key: "x", tiles: [{ key: "late", cat: "all", name: "Late", state: () => ["off", ""] }] });
		must(store[".sch-tiles"].includes('data-key="late"'), "appears after register");
	});
	await t("a throwing state shows an Unavailable tile and the page survives", () => {
		const { page, store, reg } = boot(raw);
		reg.register({ key: "bad", tiles: [{ key: "boom", cat: "all", name: "Boom", state: () => { throw new Error("x"); } }] });
		const wrapper = {}; page.on_page_load(wrapper);
		wrapper.hub.render(DATA());
		must(store[".sch-tiles"].includes('data-key="boom"') && store[".sch-tiles"].includes("Unavailable"), store[".sch-tiles"]);
	});
	await t("open uses the extension body and bind; a throwing body is a short message", () => {
		const { page, store, reg } = boot(raw);
		let bound = 0, seen = null;
		reg.register({ key: "ok", tiles: [{ key: "t1", cat: "all", name: "T1", state: () => ["off", ""] }],
			body: (hub, key, d) => { seen = typeof hub.section + typeof hub.fields + typeof hub.call + typeof hub.copy_row + typeof hub.steps + typeof hub.refresh + typeof hub.close; return `<p>BODY ${key}</p>`; },
			bind: () => { bound += 1; } });
		reg.register({ key: "bad", tiles: [{ key: "t2", cat: "all", name: "T2", state: () => ["off", ""] }],
			body: () => { throw new Error("nope"); }, bind: () => { throw new Error("nope"); } });
		const wrapper = {}; page.on_page_load(wrapper);
		wrapper.hub.render(DATA());
		wrapper.hub.open("t1");
		must(store[".sch-panel"].includes("BODY t1") && bound === 1, "ext body and bind");
		must(seen === "functionfunctionfunctionfunctionfunctionfunctionfunction", "helpers available: " + seen);
		wrapper.hub.open("t2");
		must(store[".sch-panel"].includes("not available"), "short message");
	});
	console.log(JSON.stringify(results));
})();
