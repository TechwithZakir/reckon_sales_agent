// Save to Reckon (Chrome extension): the company switch, connections (tokens), and usage, in plain words.
// Every server string is put on the page with textContent (no HTML strings).
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["lead-capture-tokens"].on_page_load = function (wrapper) {
		// Keyboard users must see where they are: every field, link and button gets a clear focus ring.
		if (!document.getElementById("rsa-focus-lead-capture-tokens")) {
			const style = document.createElement("style");
			style.id = "rsa-focus-lead-capture-tokens";
			style.textContent = '.page-container[data-page-route="lead-capture-tokens"] :is(button, input, select, textarea, a, th[tabindex]):focus-visible { outline: 3px solid var(--aura-accent, var(--primary)); outline-offset: 2px; }';
			document.head.appendChild(style);
		}
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Save to Reckon (Chrome extension)"), single_column: true });
		page.add_inner_button(__("Review prospects"), () => frappe.set_route("sales-review"));
		wrapper.lct = new TokenPage(page);
	};
	frappe.pages["lead-capture-tokens"].on_page_show = (wrapper) => wrapper.lct && wrapper.lct.load();

	const API = "reckon_sales_agent.api_v1_leadcapture.";
	const ADMIN = "reckon_sales_agent.api_v1_leadcapture_admin.";
	const SCOPE_TEXT = { "capture:write": __("Save businesses"), "lookup:read": __("Look up businesses") };

	// A tiny DOM builder: text always goes in as a text node.
	function h(tag, attrs, ...kids) {
		const el = document.createElement(tag);
		for (const [k, v] of Object.entries(attrs || {})) {
			if (k === "class") el.className = v;
			else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
			else if (v === true) el.setAttribute(k, "");
			else if (v !== false && v != null) el.setAttribute(k, String(v));
		}
		for (const kid of kids.flat()) {
			if (kid == null || kid === false) continue;
			el.appendChild(kid instanceof Node ? kid : document.createTextNode(String(kid)));
		}
		return el;
	}
	const when = (v) => (v ? frappe.datetime.str_to_user(String(v).slice(0, 16)) : __("Never"));

	class TokenPage {
		constructor(page) {
			this.page = page;
			this.root = h("div", { class: "lct" });
			page.main.append(this.root);
			this.status = null;
			this.tokens = [];
			this.usage = null;
			this.everyone = false;
			this.fresh = null; // the token just issued; kept in memory only, never stored
		}

		call(method, fn, args) {
			const reads = ["status", "list_tokens", "get_usage"];
			return frappe.call({ method: method + fn, type: reads.includes(fn) ? "GET" : "POST", args: args || {} });
		}

		async load() {
			try {
				this.status = (await this.call(API, "status")).message;
				const all = this.status.can_manage && this.everyone ? 1 : 0;
				this.tokens = (await this.call(API, "list_tokens", { all_users: all })).message.tokens || [];
				this.usage = this.status.can_manage && this.status.enabled ? (await this.call(ADMIN, "get_usage")).message : null;
			} catch (err) {
				this.status = null;
			}
			this.render();
		}

		render() {
			const s = this.status;
			this.root.replaceChildren();
			if (!s) {
				this.root.append(h("div", { class: "lct-card" }, __("This page could not be loaded. Ask a Sales Agent admin to check your access and your plan.")));
				return;
			}
			this.root.append(this.switchCard(s), this.connectCard(s), this.tokensCard(s));
			if (this.usage) this.root.append(this.usageCard());
			this.root.append(this.stepsCard());
		}

		switchCard(s) {
			const box = h("input", { type: "checkbox", id: "lct-enabled", disabled: !s.can_manage });
			box.checked = !!s.enabled;
			box.addEventListener("change", () => this.setEnabled(box.checked, box));
			return h("div", { class: "lct-card" },
				h("label", { class: "lct-switch", for: "lct-enabled" }, box, __("Allow the Chrome extension for this company")),
				h("p", { class: "lct-muted" }, __("When this is on, people in your team can save a business they are looking at in Chrome straight into your review list. A person on your team still approves every business before anything is sent to it. Every business saved this way counts as one result in your plan’s monthly discovery allowance.")),
				s.can_manage ? null : h("p", { class: "lct-muted" }, __("Only a Sales Agent admin or manager can change this.")),
				s.enabled ? null : h("p", { class: "lct-muted" }, __("It is off now, so nobody can create a connection and the extension does nothing.")),
				h("div", { class: "lct-note" }, __("Not final yet: our lawyers have not finished checking Google’s terms of use for this feature, and a few other legal questions are still open. Until they have, use it only for businesses your team would look up by hand anyway, and do not use it for bulk copying.")));
		}

		async setEnabled(on, box) {
			try {
				await this.call(ADMIN, "set_enabled", { enabled: on ? 1 : 0 });
				frappe.show_alert({ message: on ? __("The extension is now allowed.") : __("The extension is now switched off."), indicator: "green" });
			} catch (err) {
				box.checked = !on;
			}
			this.load();
		}

		connectCard(s) {
			const card = h("div", { class: "lct-card" }, h("h3", null, __("Connect the extension")));
			if (!s.enabled) {
				card.append(h("p", { class: "lct-muted" }, __("Ask a Sales Agent admin or manager to allow the extension first (the switch above).")));
				return card;
			}
			const label = h("input", { type: "text", class: "form-control", maxlength: 60, "aria-label": __("Name for this computer"), placeholder: __("A name for this computer, for example: Rahim’s laptop") });
			const btn = h("button", { class: "btn btn-primary btn-sm", onclick: () => this.issue(label, btn) }, __("Create connection"));
			card.append(
				h("p", { class: "lct-muted" }, __("Create one connection for each computer. It lets the extension save businesses to your company as you, and it stops working after {0} days or when you switch it off below.", [s.token_days])),
				h("div", { class: "lct-row" }, label, btn));
			if (this.fresh) card.append(this.freshBox(this.fresh));
			return card;
		}

		freshBox(t) {
			const secret = h("input", { type: "text", class: "form-control lct-secret", readonly: true, value: t.token, "aria-label": __("Your secret code") });
			const site = h("input", { type: "text", class: "form-control lct-secret", readonly: true, value: window.location.origin, "aria-label": __("Your site address") });
			const copy = (input) => () => {
				input.select();
				frappe.utils.copy_to_clipboard(input.value);
			};
			return h("div", { class: "lct-note" },
				h("b", null, __("Copy this secret code now. It is shown only once and cannot be shown again.")),
				h("div", { class: "lct-row" }, secret, h("button", { class: "btn btn-default btn-sm", onclick: copy(secret) }, __("Copy the code"))),
				h("p", { class: "lct-muted" }, __("Paste it into the extension, together with your site address:")),
				h("div", { class: "lct-row" }, site, h("button", { class: "btn btn-default btn-sm", onclick: copy(site) }, __("Copy the address"))),
				h("div", { class: "lct-row" }, h("button", { class: "btn btn-default btn-sm", onclick: () => { this.fresh = null; this.render(); } }, __("I have copied it, hide it"))));
		}

		fieldError(input, message) {
			const row = input.closest(".lct-row") || input.parentElement;
			const old = row.parentElement.querySelector(".lct-fielderr");
			if (old) old.remove();
			input.setAttribute("aria-invalid", message ? "true" : "false");
			if (!message) return false;
			row.after(h("div", { class: "lct-fielderr", role: "alert" }, message));
			input.focus();
			return true;
		}

		async issue(input, btn) {
			if (this.issuing) return; // a second click while the first is still running does nothing
			const name = (input.value || "").trim();
			if (!name) return this.fieldError(input, __("Give this connection a name first."));
			if (/[<>]/.test(name)) return this.fieldError(input, __("Use letters and numbers for the name. The signs < and > are not allowed."));
			this.fieldError(input, "");
			this.issuing = true;
			if (btn) btn.disabled = true;
			try {
				this.fresh = (await this.call(API, "issue_token", { label: name })).message;
				input.value = "";
			} catch (err) {
				return;
			} finally {
				this.issuing = false;
				if (btn) btn.disabled = false;
			}
			this.load();
		}

		tokensCard(s) {
			const card = h("div", { class: "lct-card" }, h("h3", null, this.everyone ? __("Everyone’s connections") : __("Your connections")));
			if (s.can_manage) {
				const toggle = h("input", { type: "checkbox", id: "lct-all" });
				toggle.checked = this.everyone;
				toggle.addEventListener("change", () => { this.everyone = toggle.checked; this.load(); });
				card.append(h("label", { for: "lct-all", class: "lct-muted" }, toggle, " ", __("Show everyone’s in this company")));
			}
			if (!this.tokens.length) {
				card.append(h("p", { class: "lct-muted" }, __("No connections yet.")));
				return card;
			}
			const head = [__("Name"), __("Owner"), __("Created"), __("Last used"), __("Ends on"), __("What it can do"), __("Status"), ""];
			const rows = this.tokens.map((t) => h("tr", null,
				h("td", null, t.label),
				h("td", null, t.full_name || t.user),
				h("td", null, when(t.created_on)),
				h("td", null, when(t.last_used_on)),
				h("td", null, when(t.expires_on)),
				h("td", null, (t.scopes || []).map((x) => SCOPE_TEXT[x] || x).join(", ")),
				h("td", null, h("span", { class: "lct-pill" + (t.status === "Active" ? "" : " off") }, t.status === "Active" ? __("Active") : (t.status === "Revoked" ? __("Switched off") : __("Ended")))),
				h("td", null, t.status === "Active" ? h("button", { class: "btn btn-default btn-xs", onclick: () => this.revoke(t) }, __("Switch off")) : null)));
			card.append(h("div", { class: "lct-wrap" }, h("table", { class: "lct-table" }, h("thead", null, h("tr", null, head.map((x) => h("th", null, x)))), h("tbody", null, rows))));
			const active = this.tokens.filter((t) => t.status === "Active");
			if (active.length) {
				card.append(h("div", { class: "lct-row" }, h("button", { class: "btn btn-danger btn-sm", onclick: () => this.revokeAll(active) }, this.everyone ? __("Switch off everyone’s connections") : __("Switch off all my connections"))));
			}
			return card;
		}

		revoke(t) {
			frappe.confirm(__("Switch off “{0}”? The extension on that computer stops working until you connect it again.", [t.label]), async () => {
				try { await this.call(API, "revoke_token", { token_id: t.token_id }); } catch (err) { /* the server's sentence is already shown */ }
				this.load();
			});
		}

		revokeAll(active) {
			frappe.confirm(__("Switch off {0} connection(s)? Every extension using them stops working until it is connected again.", [active.length]), async () => {
				try {
					const users = this.everyone ? [...new Set(active.map((t) => t.user))] : [""];
					for (const u of users) await this.call(API, "revoke_all", u ? { user: u } : {});
				} catch (err) { /* shown by Desk */ }
				this.load();
			});
		}

		usageCard() {
			const u = this.usage;
			const names = { capture: __("Businesses saved"), resolve: __("Place look-ups"), request: __("All extension calls") };
			const card = h("div", { class: "lct-card" }, h("h3", null, __("Use today, against the limits")));
			card.append(h("p", { class: "lct-muted" }, __("Limits protect your company from mistakes and misuse. Counts restart every hour and every day (UTC).")));
			const bar = (text, used, limit) => h("div", null, h("div", null, text + ": " + used + " / " + limit),
				h("div", { class: "lct-bar" }, h("span", { style: "width:" + Math.min(100, Math.round((100 * used) / Math.max(limit, 1))) + "%" })));
			for (const k of ["capture", "resolve", "request"]) {
				const r = u.limits[k];
				card.append(bar(names[k] + " · " + __("this hour"), r.hour_used, r.hour_limit), bar(names[k] + " · " + __("today"), r.day_used, r.day_limit));
			}
			if (u.quota) card.append(bar(__("Monthly discovery allowance used by your plan"), u.quota.used, u.quota.limit));
			return card;
		}

		stepsCard() {
			return h("div", { class: "lct-card" }, h("h3", null, __("How to install and connect")),
				h("ol", { class: "lct-steps" },
					h("li", null, __("Ask your system provider for the “Save to Reckon” extension link. It is shared privately and is not in public search.")),
					h("li", null, __("Open the link in Chrome and choose “Add to Chrome”. The installation steps are in extension/README.md.")),
					h("li", null, __("Come back here, create a connection, and copy the secret code and the site address.")),
					h("li", null, __("Open the extension, paste both, and press Connect.")),
					h("li", null, __("On a business page, press Save. The business appears in your review list, waiting for a person to approve it."))),
				h("p", { class: "lct-muted" }, __("The extension only reads the address and title of the tab you press Save on, and what you type. Read the privacy statement at /lead-capture-privacy.")));
		}
	}
})();
