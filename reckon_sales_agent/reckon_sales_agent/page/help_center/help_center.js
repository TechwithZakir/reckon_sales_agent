// Help Center: help centers, topics (categories) and articles for the business's customers.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const API = "reckon_sales_agent.api_v1_conversations_help.";
	const e = frappe.utils.escape_html;
	const V = "?v=20261217j";
	const RSA_UI = "/assets/reckon_sales_agent/js/rsa_ui.js" + V + ".js";
	const PAGES_CSS = "/assets/reckon_sales_agent/css/conv_pages.css" + V + ".css";
	// A confirmation: a title that names the thing, a button that names the action, and a Cancel.
	const ask = (title, message, label, done, onCancel) => frappe.require(RSA_UI, () => window.rsa_ui.confirm(title, message, label, done, onCancel));
	window.rsa_ui_ask = ask;
	const EDITOR = "/assets/reckon_sales_agent/js/conv/help_article_editor.js" + V + ".js";

	// One call helper: the API answers {ok, data | error}; an error is shown as a plain message.
	function call(method, args, type) {
		return frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => {
			const body = r.message || {};
			if (!body.ok) {
				frappe.msgprint({ title: __("Could not do that"), message: e(body.error || __("Something went wrong.")), indicator: "red" });
				return Promise.reject(new Error(body.error || "error"));
			}
			return body.data;
		});
	}

	frappe.pages["help-center"].on_page_load = function (wrapper) {
		frappe.require(PAGES_CSS);
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Help Center"), single_column: true });
		wrapper.help_center = new HelpCenter(page);
	};
	frappe.pages["help-center"].on_page_show = function (wrapper) {
		const hc = wrapper.help_center;
		if (!hc) return;
		const route = frappe.get_route();
		const options = frappe.route_options || {};
		frappe.route_options = null;
		// #/help-center/article/<id> or /new is the writing screen; anything else is the list.
		if (route[1] === "article" && route[2]) hc.write(route[2], options.portal || null); else hc.load();
	};

	class HelpCenter {
		constructor(page) {
			this.page = page;
			this.portals = [];
			this.portal = null;
			this.filters = { status: "", locale: "", search: "" };
			page.set_primary_action(__("Add an article"), () => this.new_article(), "add");
			page.add_inner_button(__("Add a help center"), () => this.edit_portal(null));
			page.add_inner_button(__("Add a topic"), () => this.edit_category(null));
			this.$body = $('<div class="hc-desk rsa-u1"></div>').appendTo(page.main);
			this.$write = $('<div class="hc-write"></div>').hide().appendTo(page.main);
			this.editor = null;
		}

		// The writing screen for one article (or "new"), shown in place of the list.
		write(id, portal) {
			this.$body.hide();
			this.$write.show();
			this.page.clear_primary_action();
			this.page.clear_inner_toolbar();
			this.page.add_inner_button(__("Back to articles"), () => frappe.set_route("help-center"));
			const ready = this.portals.length ? Promise.resolve() : call("list_portals").then((d) => { this.portals = d.items || []; });
			return ready.then(() => new Promise((resolve) => frappe.require([EDITOR], resolve))).then(() => {
				if (!this.editor) {
					this.editor = new window.rsa_help_editor.Editor(this.page, this.$write, {
						locales: [],
						leave: () => frappe.set_route("help-center"),
						open: (to) => frappe.set_route("help-center", "article", to),
						current_id: () => (frappe.get_route() || [])[2],
					});
				}
				const wanted = portal || this.portal || (this.portals[0] && this.portals[0].id) || null;
				const known = this.portals.find((p) => p.id === wanted);
				this.editor.opts.locales = known && known.locales && known.locales.length ? known.locales : [(known && known.default_locale) || "en"];
				return this.editor.open(id, wanted);
			});
		}

		show_list() {
			this.$write.hide();
			this.$body.show();
			this.page.set_title(__("Help Center"));
			this.page.clear_inner_toolbar();
			this.page.set_primary_action(__("Add an article"), () => this.new_article(), "add");
			this.page.add_inner_button(__("Add a help center"), () => this.edit_portal(null));
			this.page.add_inner_button(__("Add a topic"), () => this.edit_category(null));
		}

		load() {
			this.show_list();
			return call("list_portals").then((d) => {
				this.portals = d.items || [];
				if (!this.portal || !this.portals.find((p) => p.id === this.portal)) {
					this.portal = this.portals.length ? this.portals[0].id : null;
				}
				return this.render();
			});
		}

		current() {
			return this.portals.find((p) => p.id === this.portal) || null;
		}

		render() {
			const p = this.current();
			if (!p) {
				this.$body.html(`<div class="text-muted rsa-u50">
					<p>${__("You do not have a help center yet. A help center is a public website where your customers find answers.")}</p>
					<button class="btn btn-primary btn-sm hc-first">${__("Create your help center")}</button></div>`);
				this.$body.find(".hc-first").on("click", () => this.edit_portal(null));
				return Promise.resolve();
			}
			const c = p.counts || {};
			const options = this.portals.map((x) => `<option value="${e(x.id)}" ${x.id === p.id ? "selected" : ""}>${e(x.title)}</option>`).join("");
			this.$body.html(`
				<div class="frappe-card rsa-u51">
					<div class="rsa-u52">
						<select class="form-control input-sm hc-portal rsa-u53">${options}</select>
						<span class="indicator-pill ${p.published ? "green" : "orange"}">${p.published ? __("Open to the public") : __("Not public yet")}</span>
						<span class="text-muted">${__("Address")}: <b>${e(p.path)}</b></span>
						<span class="text-muted">${__("Languages")}: ${e((p.locales || []).join(", "))}</span>
						<span class="rsa-u54"></span>
						<button class="btn btn-default btn-xs hc-edit">${__("Settings")}</button>
						<button class="btn btn-default btn-xs hc-toggle">${p.published ? __("Make private") : __("Open to the public")}</button>
						${p.published ? `<a class="btn btn-default btn-xs" target="_blank" rel="noopener" href="${e(p.path)}">${__("View website")}</a>` : ""}
					</div>
					<div class="text-muted small rsa-u45">${__("Published")}: ${c.Published || 0} · ${__("In review")}: ${c["In review"] || 0} · ${__("Drafts")}: ${c.Draft || 0} · ${__("Archived")}: ${c.Archived || 0}</div>
				</div>
				<div class="hc-topics frappe-card rsa-u51"></div>
				<div class="frappe-card rsa-u55">
					<div class="rsa-u56">
						<select class="form-control input-sm hc-f-status rsa-u57">
							<option value="">${__("Any status")}</option>
							${["Draft", "In review", "Published", "Archived"].map((s) => `<option value="${s}" ${this.filters.status === s ? "selected" : ""}>${__(s)}</option>`).join("")}
						</select>
						<select class="form-control input-sm hc-f-locale rsa-u58">
							<option value="">${__("Any language")}</option>
							${(p.locales || []).map((l) => `<option value="${e(l)}" ${this.filters.locale === l ? "selected" : ""}>${e(l === "bn" ? "বাংলা" : "English")}</option>`).join("")}
						</select>
						<input class="form-control input-sm hc-f-search rsa-u59" placeholder="${__("Search by title")}" value="${e(this.filters.search)}">
					</div>
					<div class="hc-articles"></div>
				</div>`);
			this.$body.find(".hc-portal").on("change", (ev) => { this.portal = ev.target.value; this.render(); });
			this.$body.find(".hc-edit").on("click", () => this.edit_portal(p));
			this.$body.find(".hc-toggle").on("click", () => this.toggle(p));
			this.$body.find(".hc-f-status").on("change", (ev) => { this.filters.status = ev.target.value; this.articles(); });
			this.$body.find(".hc-f-locale").on("change", (ev) => { this.filters.locale = ev.target.value; this.articles(); });
			let timer = null;
			this.$body.find(".hc-f-search").on("input", (ev) => {
				clearTimeout(timer);
				timer = setTimeout(() => { this.filters.search = ev.target.value; this.articles(); }, 300);
			});
			return Promise.all([this.topics(), this.articles()]);
		}

		toggle(p) {
			const go = () => call("set_portal_published", { id: p.id, published: p.published ? 0 : 1 }, "POST").then(() => this.load());
			if (p.published) {
				ask(__("Hide the help center?"), __("Your help center will no longer be visible to the public."), __("Hide"), go);
			} else {
				go();
			}
		}

		topics() {
			const $box = this.$body.find(".hc-topics");
			return call("list_categories", { portal: this.portal }).then((d) => {
				const rows = d.items || [];
				$box.html(`<div class="rsa-u60">
						<b>${__("Topics")}</b><button class="btn btn-default btn-xs hc-add-topic">${__("Add a topic")}</button></div>
					${rows.length ? `<table class="table table-sm rsa-u45"><tbody>${rows.map((r) => `<tr>
						<td>${e(r.title)} <span class="text-muted small">${e(r.locale)}</span></td>
						<td class="text-muted small">${r.articles} ${__("articles")}</td>
						<td class="rsa-u61"><a href="#" class="hc-topic-edit" data-id="${e(r.name)}">${__("Edit")}</a> ·
							<a href="#" class="hc-topic-del" data-id="${e(r.name)}">${__("Delete")}</a></td></tr>`).join("")}</tbody></table>`
						: `<p class="text-muted small rsa-u5">${__("Topics group your articles on the help center home page.")}</p>`}`);
				$box.find(".hc-add-topic").on("click", () => this.edit_category(null));
				$box.find(".hc-topic-edit").on("click", (ev) => { ev.preventDefault(); this.edit_category(rows.find((r) => r.name === ev.currentTarget.dataset.id)); });
				$box.find(".hc-topic-del").on("click", (ev) => {
					ev.preventDefault();
					const id = ev.currentTarget.dataset.id;
					ask(__("Delete this topic?"), __("This cannot be undone."), __("Delete"), () => call("delete_category", { id }, "POST").then(() => this.topics()));
				});
			});
		}

		articles() {
			const $box = this.$body.find(".hc-articles");
			return call("list_articles", { portal: this.portal, status: this.filters.status, locale: this.filters.locale, search: this.filters.search }).then((d) => {
				const rows = d.rows || [];
				if (!rows.length) {
					$box.html(`<p class="text-muted">${__("No articles yet. Click New article to write the first one.")}</p>`);
					return;
				}
				const colour = { Published: "green", Draft: "gray", "In review": "orange", Archived: "red" };
				$box.html(`<table class="table table-sm"><thead><tr><th>${__("Title")}</th><th>${__("Status")}</th><th>${__("Language")}</th>
					<th>${__("Views")}</th><th>${__("Helpful")}</th><th>${__("Changed")}</th></tr></thead><tbody>${rows.map((r) => `<tr>
					<td><a href="#" class="hc-open" data-id="${e(r.name)}">${e(r.title)}</a></td>
					<td><span class="indicator-pill ${colour[r.status] || "gray"}">${e(__(r.status))}</span></td>
					<td>${e(r.locale)}</td><td>${r.view_count || 0}</td>
					<td>${(r.helpful_yes || 0)} / ${(r.helpful_no || 0)}</td>
					<td class="text-muted small">${e(frappe.datetime.str_to_user((r.modified || "").slice(0, 10)))}</td></tr>`).join("")}</tbody></table>
					<div class="text-muted small">${__("Showing {0} of {1}", [rows.length, d.total])}</div>`);
				$box.find(".hc-open").on("click", (ev) => { ev.preventDefault(); frappe.set_route("help-center", "article", ev.currentTarget.dataset.id); });
			});
		}

		new_article() {
			if (!this.portal) {
				frappe.msgprint(__("Create a help center first."));
				return;
			}
			frappe.route_options = { portal: this.portal };
			frappe.set_route("help-center", "article", "new");
		}

		edit_portal(p) {
			const d = new frappe.ui.Dialog({
				title: p ? __("Help center settings") : __("Add a help center"),
				fields: [
					{ fieldname: "title", fieldtype: "Data", label: __("Name"), reqd: 1, default: p && p.title },
					{ fieldname: "slug", fieldtype: "Data", label: __("Web address"), reqd: 1, default: p && p.slug,
						description: __("Letters, numbers and dashes. Your help center will be at /help/<address>.") },
					{ fieldname: "default_locale", fieldtype: "Select", label: __("Main language"), options: "en\nbn", default: (p && p.default_locale) || "en" },
					{ fieldname: "also_bn", fieldtype: "Check", label: __("Also offer the other language"), default: p ? (p.locales || []).length > 1 : 0 },
					{ fieldname: "colour", fieldtype: "Data", label: __("Accent colour"), default: (p && p.colour) || "#2563eb", description: __("For example #2563eb") },
					{ fieldname: "contact_url", fieldtype: "Data", label: __("Contact link"), default: p && p.contact_url,
						description: __("Where visitors go when they cannot find an answer (https://… or mailto:…).") },
					{ fieldname: "image_domains", fieldtype: "Small Text", label: __("Websites your pictures come from"), default: p && p.image_domains,
						description: __("One website per line, for example images.mycompany.com. Pictures from other websites are not shown.") },
					{ fieldname: "custom_domain", fieldtype: "Data", label: __("Your own domain (optional)"), default: p && p.custom_domain },
					{ fieldname: "hide_from_search_engines", fieldtype: "Check", label: __("Hide from search engines such as Google"), default: p && p.hide_from_search_engines },
				],
				primary_action_label: __("Save"),
				primary_action: (v) => {
					const main = v.default_locale;
					const locales = v.also_bn ? [main, main === "en" ? "bn" : "en"] : [main];
					const data = { ...v, locales };
					delete data.also_bn;
					call("save_portal", { data: JSON.stringify(data), id: p ? p.id : null }, "POST").then((r) => {
						d.hide();
						this.portal = r.id;
						this.load();
					});
				},
			});
			d.set_secondary_action(() => d.hide()); d.set_secondary_action_label(__("Cancel"));
			d.show();
		}

		edit_category(c) {
			if (!this.portal) {
				frappe.msgprint(__("Create a help center first."));
				return;
			}
			const p = this.current();
			const d = new frappe.ui.Dialog({
				title: c ? __("Edit topic") : __("Add a topic"),
				fields: [
					{ fieldname: "title", fieldtype: "Data", label: __("Name"), default: c && c.title },
					{ fieldname: "description", fieldtype: "Small Text", label: __("Short description"), default: c && c.description },
					{ fieldname: "locale", fieldtype: "Select", label: __("Language"), options: (p.locales || ["en"]).join("\n"), default: (c && c.locale) || p.default_locale, read_only: c ? 1 : 0 },
					{ fieldname: "position", fieldtype: "Int", label: __("Order"), default: (c && c.position) || 0 },
				],
				primary_action_label: __("Save"),
				primary_action: (v) => {
					const problem = !String(v.title || "").trim() ? __("Please fill in “{0}”.", [__("Name")]) : Number(v.position) < 0 ? __("The order cannot be below 0.") : "";
					d.$wrapper.find(".rsa-dlg-err").remove();
					if (problem) { d.$wrapper.find(".modal-body").prepend($("<p class='rsa-dlg-err text-danger' role='alert'></p>").text(problem)); return; }
					if (d._saving) return;
					d._saving = true; d.get_primary_btn().prop("disabled", true);
					const data = { ...v, portal: this.portal };
					call("save_category", { data: JSON.stringify(data), id: c ? c.name : null }, "POST").then(() => { d.hide(); this.topics(); }, () => { d._saving = false; d.get_primary_btn().prop("disabled", false); });
				},
			});
			d.set_secondary_action(() => d.hide()); d.set_secondary_action_label(__("Cancel"));
			d.show();
		}
	}
})();
