// Help article: write in Markdown with a live preview, then send for review or publish.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const API = "reckon_sales_agent.api_v1_conversations_help.";
	const e = frappe.utils.escape_html;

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

	frappe.pages["help-article"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Help article"), single_column: true });
		wrapper.help_article = new HelpArticle(page);
	};
	frappe.pages["help-article"].on_page_show = function (wrapper) {
		const route = frappe.get_route();
		const options = frappe.route_options || {};
		frappe.route_options = null;
		wrapper.help_article.open(route[1] || null, options.portal || null);
	};

	class HelpArticle {
		constructor(page) {
			this.page = page;
			this.id = null;
			this.article = null;
			this.categories = [];
			this.portal = null;
			this.dirty = false;
			this.$body = $('<div class="ha-desk" style="padding: 12px 0"></div>').appendTo(page.main);
			page.set_primary_action(__("Save"), () => this.save(), "save");
			page.add_inner_button(__("Back to articles"), () => frappe.set_route("help-center"));
		}

		open(id, portal) {
			this.id = id;
			if (!id) {
				this.portal = portal;
				if (!portal) { frappe.set_route("help-center"); return; }
				this.article = { portal, locale: "en", title: "", slug: "", summary: "", body_markdown: "", status: "Draft", is_faq: 0, noindex: 0, seo_title: "", translations: [] };
				return this.load_categories().then(() => this.render());
			}
			return call("get_article", { id }).then((a) => {
				this.article = a;
				this.portal = a.portal;
				return this.load_categories().then(() => this.render());
			});
		}

		load_categories() {
			return call("list_categories", { portal: this.portal }).then((d) => { this.categories = d.items || []; });
		}

		render() {
			const a = this.article;
			const colour = { Published: "green", Draft: "gray", "In review": "orange", Archived: "red" };
			this.page.set_title(a.title || __("New article"));
			const cats = this.categories.filter((c) => c.locale === a.locale);
			this.$body.html(`
				<div style="display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-bottom: 12px">
					<span class="indicator-pill ${colour[a.status] || "gray"}">${e(__(a.status))}</span>
					${a.used_by_assistant ? `<span class="text-muted small">${__("Used by the Support assistant ({0} passages)", [a.assistant_passages])}</span>` : ""}
					${this.id ? `<span class="text-muted small">${__("Views")}: ${a.views} · ${__("Helpful")}: ${a.helpful_yes} / ${a.helpful_no}</span>` : ""}
					<span style="margin-left: auto"></span>
					<span class="ha-actions"></span>
				</div>
				<div class="row">
					<div class="col-md-6">
						<div class="form-group"><label>${__("Title")}</label><input class="form-control ha-title" maxlength="140" value="${e(a.title)}"></div>
						<div class="form-group"><label>${__("Short summary")}</label><textarea class="form-control ha-summary" rows="2" maxlength="300">${e(a.summary)}</textarea></div>
						<div class="row">
							<div class="col-sm-6 form-group"><label>${__("Language")}</label>
								<select class="form-control ha-locale" ${this.id ? "disabled" : ""}><option value="en" ${a.locale === "en" ? "selected" : ""}>English</option><option value="bn" ${a.locale === "bn" ? "selected" : ""}>বাংলা</option></select></div>
							<div class="col-sm-6 form-group"><label>${__("Topic")}</label>
								<select class="form-control ha-category"><option value="">${__("None")}</option>${cats.map((c) => `<option value="${e(c.name)}" ${c.name === a.category ? "selected" : ""}>${e(c.title)}</option>`).join("")}</select></div>
						</div>
						<div class="form-group"><label>${__("Web address (leave empty to make one from the title)")}</label><input class="form-control ha-slug" value="${e(a.slug)}"></div>
						<div class="checkbox"><label><input type="checkbox" class="ha-faq" ${a.is_faq ? "checked" : ""}> ${__("This article is a single question and answer")}</label></div>
						<div class="checkbox"><label><input type="checkbox" class="ha-noindex" ${a.noindex ? "checked" : ""}> ${__("Hide this article from search engines")}</label></div>
						<div class="form-group"><label>${__("Title for search engines (optional)")}</label><input class="form-control ha-seo" maxlength="70" value="${e(a.seo_title)}"></div>
						<div class="form-group"><label>${__("Text")} <span class="text-muted small">${__("Write with Markdown: # heading, **bold**, - list, [link](https://…)")}</span></label>
							<textarea class="form-control ha-body" rows="18" style="font-family: monospace">${e(a.body_markdown)}</textarea></div>
					</div>
					<div class="col-md-6"><label>${__("Preview")}</label>
						<div class="ha-preview frappe-card" style="padding: 16px; min-height: 300px; overflow-wrap: anywhere"></div>
						<div class="ha-extra" style="margin-top: 16px"></div></div>
				</div>`);
			const $a = this.$body.find(".ha-actions");
			const add = (label, fn, cls) => $(`<button class="btn btn-xs ${cls || "btn-default"}" style="margin-left: 6px"></button>`).text(label).on("click", fn).appendTo($a);
			add(__("Import from a web page or text"), () => this.import_dialog());
			if (this.id) {
				add(__("History"), () => this.history());
				add(__("Write a translation"), () => this.translate());
				if (["Draft"].includes(a.status)) add(__("Send for review"), () => this.act("submit"));
				if (["Draft", "In review", "Archived"].includes(a.status)) add(__("Publish"), () => this.act("publish"), "btn-primary");
				if (a.status === "Published") add(__("Back to draft"), () => this.act("unpublish"));
				if (a.status !== "Archived") add(__("Archive"), () => this.act("archive"));
			}
			this.$body.find("input, textarea, select").on("input change", () => { this.dirty = true; });
			let timer = null;
			const preview = () => call("article_preview", { portal: this.portal, markdown: this.$body.find(".ha-body").val() }, "POST")
				.then((d) => this.$body.find(".ha-preview").html(d.html));
			this.$body.find(".ha-body").on("input", () => { clearTimeout(timer); timer = setTimeout(preview, 400); });
			this.$body.find(".ha-locale").on("change", (ev) => { a.locale = ev.target.value; this.collect(); this.render(); });
			preview();
			if ((a.translations || []).length) {
				this.$body.find(".ha-extra").html(`<b>${__("Translations")}</b><ul>${a.translations.map((t) => `<li><a href="#" class="ha-tr" data-id="${e(t.name)}">${e(t.title)}</a> (${e(t.locale)}, ${e(__(t.status))})</li>`).join("")}</ul>`);
				this.$body.find(".ha-tr").on("click", (ev) => { ev.preventDefault(); frappe.set_route("help-article", ev.currentTarget.dataset.id); });
			}
		}

		collect() {
			const a = this.article, $b = this.$body;
			Object.assign(a, {
				title: $b.find(".ha-title").val(), summary: $b.find(".ha-summary").val(), body_markdown: $b.find(".ha-body").val(),
				locale: $b.find(".ha-locale").val(), category: $b.find(".ha-category").val() || null, slug: $b.find(".ha-slug").val().trim(),
				is_faq: $b.find(".ha-faq").is(":checked") ? 1 : 0, noindex: $b.find(".ha-noindex").is(":checked") ? 1 : 0, seo_title: $b.find(".ha-seo").val(),
			});
			return a;
		}

		save() {
			const a = this.collect();
			if (!a.title.trim()) { frappe.msgprint(__("Give the article a title.")); return Promise.resolve(); }
			const data = { portal: this.portal, locale: a.locale, title: a.title, summary: a.summary, body_markdown: a.body_markdown,
				category: a.category || "", is_faq: a.is_faq, noindex: a.noindex, seo_title: a.seo_title };
			if (a.slug) data.slug = a.slug;
			return call("save_article", { data: JSON.stringify(data), id: this.id }, "POST").then((r) => {
				this.dirty = false;
				frappe.show_alert({ message: __("Saved"), indicator: "green" });
				if (!this.id) { frappe.set_route("help-article", r.id); } else { return this.open(r.id); }
			});
		}

		act(action) {
			const run = () => this.save().then(() => call("article_action", { id: this.id, action }, "POST")).then(() => {
				frappe.show_alert({ message: __("Done"), indicator: "green" });
				return this.open(this.id);
			});
			if (action === "publish") {
				frappe.confirm(__("Publish this article? Your customers will be able to see it."), run);
			} else if (action === "archive") {
				frappe.confirm(__("Archive this article? It will disappear from the help center."), run);
			} else {
				run();
			}
		}

		translate() {
			const other = this.article.locale === "en" ? "bn" : "en";
			call("new_translation", { id: this.id, locale: other }, "POST").then((r) => frappe.set_route("help-article", r.id));
		}

		history() {
			call("article_versions", { id: this.id }).then((d) => {
				const rows = d.items || [];
				frappe.msgprint({ title: __("History"), message: rows.length ? `<table class="table table-sm"><tbody>${rows.map((v) => `<tr>
					<td>${e(frappe.datetime.str_to_user(v.when.slice(0, 16)))}</td><td>${e(v.by)}</td><td class="text-muted small">${e((v.changed || []).join(", "))}</td></tr>`).join("")}</tbody></table>` : __("No earlier versions yet.") });
			});
		}

		import_dialog() {
			const d = new frappe.ui.Dialog({
				title: __("Import"),
				fields: [
					{ fieldname: "url", fieldtype: "Data", label: __("Web page address"), description: __("A public page, starting with https://. We read the text; you review it before saving.") },
					{ fieldname: "text", fieldtype: "Long Text", label: __("Or paste text") },
				],
				primary_action_label: __("Import"),
				primary_action: (v) => {
					call("import_article", { url: v.url || "", text: v.text || "" }, "POST").then((r) => {
						d.hide();
						const $b = this.$body;
						if (!$b.find(".ha-title").val()) $b.find(".ha-title").val(r.title);
						$b.find(".ha-body").val(r.body_markdown).trigger("input");
						this.dirty = true;
						frappe.show_alert({ message: __("Imported. Please read it and edit before you publish."), indicator: "blue" });
					});
				},
			});
			d.show();
		}
	}
})();
