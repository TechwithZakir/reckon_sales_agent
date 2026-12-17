// Help article editor: a plain writing screen (title, language, topic, text with a live preview) with Save draft and Publish.
// The web address is made from the title by the server and is never shown or asked for.
// Opened by the Help Center page at #/help-center/article/<id> or #/help-center/article/new. It cannot live on its own
// "help-article" Desk page: Frappe reads that route as the Help Article record and shows its raw form instead.
(() => {
	"use strict";
	const API = "reckon_sales_agent.api_v1_conversations_help.";
	const e = frappe.utils.escape_html;
	const STATUS_COLOUR = { Published: "green", Draft: "gray", "In review": "orange", Archived: "red" };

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

	// The payload the server saves. The web address is left out on purpose: the server keeps or makes it.
	function payload(a, portal) {
		return {
			portal, locale: a.locale, title: (a.title || "").trim(), summary: a.summary || "", body_markdown: a.body_markdown || "",
			category: a.category || "", is_faq: a.is_faq ? 1 : 0, noindex: a.noindex ? 1 : 0, seo_title: a.seo_title || "",
		};
	}

	class Editor {
		constructor(page, $host, opts) {
			this.page = page;
			this.opts = opts; // { leave(), open(id), locales: ["en", "bn"] }
			this.$body = $('<div class="ha-desk rsa-u1"></div>').appendTo($host);
			this.id = null;
			this.article = null;
			this.categories = [];
			this.portal = null;
			this.dirty = false;
		}

		open(id, portal) {
			this.id = id && id !== "new" ? id : null;
			if (!this.id) {
				this.portal = portal;
				if (!portal) { this.opts.leave(); return Promise.resolve(); }
				this.article = { portal, locale: (this.opts.locales || ["en"])[0], title: "", summary: "", body_markdown: "", status: "Draft",
					is_faq: 0, noindex: 0, seo_title: "", translations: [] };
				return this.load_categories().then(() => this.render());
			}
			return call("get_article", { id: this.id }).then((a) => {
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
			const locales = this.opts.locales && this.opts.locales.length ? this.opts.locales : ["en", "bn"];
			const names = { en: "English", bn: "বাংলা" };
			const cats = this.categories.filter((c) => c.locale === a.locale);
			this.page.set_title(a.title || __("New article"));
			this.$body.html(`
				<div class="rsa-u62">
					<span class="indicator-pill ${STATUS_COLOUR[a.status] || "gray"}">${e(__(a.status))}</span>
					${a.used_by_assistant ? `<span class="text-muted small">${__("Used by the Support assistant ({0} passages)", [a.assistant_passages])}</span>` : ""}
					${this.id ? `<span class="text-muted small">${__("Views")}: ${a.views || 0} · ${__("Helpful")}: ${a.helpful_yes || 0} / ${a.helpful_no || 0}</span>` : ""}
					<span class="ha-actions rsa-u54"></span>
				</div>
				<div class="row">
					<div class="col-md-6">
						<div class="form-group"><label>${__("Title")}</label><input class="form-control ha-title" maxlength="140" value="${e(a.title)}"></div>
						<div class="row">
							<div class="col-sm-6 form-group"><label>${__("Language")}</label>
								<select class="form-control ha-locale" ${this.id ? "disabled" : ""}>${locales.map((l) => `<option value="${l}" ${a.locale === l ? "selected" : ""}>${names[l] || l}</option>`).join("")}</select></div>
							<div class="col-sm-6 form-group"><label>${__("Topic")}</label>
								<select class="form-control ha-category"><option value="">${__("None")}</option>${cats.map((c) => `<option value="${e(c.name)}" ${c.name === a.category ? "selected" : ""}>${e(c.title)}</option>`).join("")}</select></div>
						</div>
						<div class="form-group"><label>${__("Text")} <span class="text-muted small">${__("Write plainly. You can use # heading, **bold**, - list, [link](https://…)")}</span></label>
							<textarea class="form-control ha-body" rows="16">${e(a.body_markdown)}</textarea></div>
						<details class="ha-more rsa-u63"><summary class="text-muted">${__("More options")}</summary>
							<div class="form-group rsa-u45"><label>${__("Short summary")}</label><textarea class="form-control ha-summary" rows="2" maxlength="300">${e(a.summary)}</textarea></div>
							<div class="checkbox"><label><input type="checkbox" class="ha-faq" ${a.is_faq ? "checked" : ""}> ${__("This article is a single question and answer")}</label></div>
							<div class="checkbox"><label><input type="checkbox" class="ha-noindex" ${a.noindex ? "checked" : ""}> ${__("Hide this article from search engines")}</label></div>
							<div class="form-group"><label>${__("Title for search engines (optional)")}</label><input class="form-control ha-seo" maxlength="70" value="${e(a.seo_title)}"></div>
						</details>
						<div class="ha-bottom"></div>
					</div>
					<div class="col-md-6"><label>${__("Preview")}</label>
						<div class="ha-preview frappe-card rsa-u64"></div>
						<div class="ha-extra rsa-u65"></div></div>
				</div>`);
			this.buttons(this.$body.find(".ha-actions"));
			this.buttons(this.$body.find(".ha-bottom"));
			this.$body.find("input, textarea, select").on("input change", () => { this.dirty = true; });
			let timer = null;
			const preview = () => call("article_preview", { portal: this.portal, markdown: this.$body.find(".ha-body").val() }, "POST")
				.then((d) => this.$body.find(".ha-preview").html(d.html));
			this.$body.find(".ha-body").on("input", () => { clearTimeout(timer); timer = setTimeout(preview, 400); });
			this.$body.find(".ha-locale").on("change", (ev) => { this.collect(); a.locale = ev.target.value; a.category = null; this.render(); });
			preview();
			if ((a.translations || []).length) {
				this.$body.find(".ha-extra").html(`<b>${__("Translations")}</b><ul>${a.translations.map((t) => `<li><a href="#" class="ha-tr" data-id="${e(t.name)}">${e(t.title)}</a> (${e(t.locale)}, ${e(__(t.status))})</li>`).join("")}</ul>`);
				this.$body.find(".ha-tr").on("click", (ev) => { ev.preventDefault(); this.opts.open(ev.currentTarget.dataset.id); });
			}
		}

		buttons($at) {
			const a = this.article;
			const add = (label, fn, cls) => $(`<button class="btn btn-sm rsa-ml ${cls || "btn-default"}"></button>`).text(label).on("click", fn).appendTo($at);
			if (a.status !== "Archived") add(a.status === "Published" ? __("Save changes") : __("Save draft"), () => this.save(), a.status === "Published" ? "btn-primary" : "btn-default");
			if (["Draft", "In review", "Archived"].includes(a.status)) add(__("Publish"), () => this.act("publish"), "btn-primary");
			if (this.id && a.status === "Draft") add(__("Send for review"), () => this.act("submit"));
			if (this.id && a.status === "Published") add(__("Back to draft"), () => this.act("unpublish"));
			if (this.id && a.can_delete) add(__("Delete"), () => this.remove(), "btn-danger");
			else if (this.id && a.status !== "Archived") add(__("Archive"), () => this.act("archive"));
			if ($at.hasClass("ha-actions")) {
				add(__("Import from a web page or text"), () => this.import_dialog());
				if (this.id) {
					add(__("History"), () => this.history());
					const other = a.locale === "en" ? "bn" : "en";
					const have = (a.translations || []).find((t) => t.locale === other);
					if (have) add(__("Open the translation"), () => this.opts.open(have.name));
					else add(__("Write a translation"), () => this.translate());
				}
			}
		}

		collect() {
			const a = this.article, $b = this.$body;
			Object.assign(a, {
				title: $b.find(".ha-title").val(), summary: $b.find(".ha-summary").val(), body_markdown: $b.find(".ha-body").val(),
				locale: $b.find(".ha-locale").val(), category: $b.find(".ha-category").val() || null,
				is_faq: $b.find(".ha-faq").is(":checked") ? 1 : 0, noindex: $b.find(".ha-noindex").is(":checked") ? 1 : 0, seo_title: $b.find(".ha-seo").val(),
			});
			return a;
		}

		// Saves the draft. Resolves to the article id (a new article gets its record here), or null when nothing was saved.
		save() {
			const a = this.collect();
			if (!(a.title || "").trim()) { frappe.msgprint(__("Give the article a title.")); return Promise.resolve(null); }
			return call("save_article", { data: JSON.stringify(payload(a, this.portal)), id: this.id }, "POST").then((r) => {
				this.dirty = false;
				frappe.show_alert({ message: __("Saved"), indicator: "green" });
				this.id = r.id;
				return r.id;
			});
		}

		reload(id) {
			return this.opts.current_id() === id ? this.open(id) : this.opts.open(id);
		}

		act(action) {
			const run = () => this.save().then((id) => {
				if (!id) return null;
				return call("article_action", { id, action }, "POST").then(() => {
					frappe.show_alert({ message: __("Done"), indicator: "green" });
					return this.reload(id);
				});
			});
			if (action === "publish") {
				window.rsa_ui_ask(__("Publish this article?"), __("Your customers will be able to see it."), __("Publish"), run);
			} else if (action === "archive") {
				window.rsa_ui_ask(__("Archive this article?"), __("It will disappear from the help center."), __("Archive"), run);
			} else {
				run();
			}
		}

		// Only an article that was never published can be deleted for good; the server checks that again.
		remove() {
			window.rsa_ui_ask(__("Delete this article?"), __("It was never published. This cannot be undone."), __("Delete"), () => {
				call("delete_article", { id: this.id }, "POST").then(() => {
					frappe.show_alert({ message: __("The article was deleted."), indicator: "green" });
					this.dirty = false;
					this.opts.leave();
				});
			});
		}

		translate() {
			const other = this.article.locale === "en" ? "bn" : "en";
			call("new_translation", { id: this.id, locale: other }, "POST").then((r) => this.opts.open(r.id));
		}

		history() {
			call("list_article_versions", { id: this.id }).then((d) => {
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
			d.set_secondary_action(() => d.hide()); d.set_secondary_action_label(__("Cancel"));
			d.show();
		}
	}

	window.rsa_help_editor = { Editor, payload };
})();
