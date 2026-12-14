// Support assistant: what it knows, how it behaves, where it may answer, and a place to test it.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const API = "reckon_sales_agent.api_v1_conversations_ai.";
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

	frappe.pages["support-assistant"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Support assistant"), single_column: true });
		wrapper.assistant = new SupportAssistant(page);
	};
	frappe.pages["support-assistant"].on_page_show = function (wrapper) {
		wrapper.assistant && wrapper.assistant.load();
	};

	const TABS = [["knowledge", __("What it knows")], ["settings", __("How it behaves")], ["inboxes", __("Where it answers")], ["test", __("Try it")], ["answers", __("Its answers")]];
	const MODES = { Off: __("Off"), "Copilot only": __("Only helps my team"), "Draft for approval": __("Writes replies for my team to approve"), "Auto reply": __("Replies by itself") };

	class SupportAssistant {
		constructor(page) {
			this.page = page;
			this.tab = "knowledge";
			this.settings = null;
			this.$body = $('<div class="sa-desk" style="padding: 12px 0"></div>').appendTo(page.main);
		}

		load() {
			return call("get_assistant_settings").then((s) => { this.settings = s; return this.render(); });
		}

		render() {
			const s = this.settings, u = s.usage || {};
			const limit = u.limit || 0, used = u.used || 0;
			const pct = limit ? Math.min(100, Math.round((used * 100) / limit)) : 0;
			this.$body.html(`
				<div class="frappe-card" style="padding: 14px 16px; margin-bottom: 14px">
					<div style="display: flex; gap: 16px; align-items: center; flex-wrap: wrap">
						<span class="indicator-pill ${s.enabled ? "green" : "gray"}">${s.enabled ? __("The assistant is on") : __("The assistant is off")}</span>
						<span class="text-muted">${__("This month: {0} of {1} AI answers used", [used, limit || __("your plan's limit")])}</span>
						${limit ? `<div style="flex: 1; min-width: 140px; height: 6px; background: #e5e7eb; border-radius: 3px"><div style="width: ${pct}%; height: 6px; background: ${pct > 90 ? "#dc2626" : "#16a34a"}; border-radius: 3px"></div></div>` : ""}
					</div>
					<p class="text-muted small" style="margin: 8px 0 0">${__("The assistant answers only from the sources you add here and always names them. When it is not sure, it hands the conversation to a person. Nothing is sent to a customer unless you allow it.")}</p>
				</div>
				<ul class="nav nav-tabs sa-tabs">${TABS.map(([k, label]) => `<li class="${k === this.tab ? "active" : ""}"><a href="#" data-tab="${k}">${e(label)}</a></li>`).join("")}</ul>
				<div class="sa-pane" style="padding-top: 14px"></div>`);
			this.$body.find(".sa-tabs a").on("click", (ev) => { ev.preventDefault(); this.tab = ev.currentTarget.dataset.tab; this.render(); });
			return this[`pane_${this.tab}`](this.$body.find(".sa-pane"));
		}

		// ---- knowledge
		pane_knowledge($p) {
			return call("list_sources").then((d) => {
				const rows = d.items || [];
				const colour = { Active: "green", Paused: "gray", Processing: "orange", Failed: "red" };
				$p.html(`<div style="margin-bottom: 10px"><button class="btn btn-primary btn-sm sa-add">${__("Add a source")}</button></div>
					${rows.length ? `<table class="table table-sm"><thead><tr><th>${__("Source")}</th><th>${__("Kind")}</th><th>${__("Status")}</th><th>${__("Passages")}</th><th></th></tr></thead><tbody>
					${rows.map((r) => `<tr><td>${e(r.title)}${r.error ? `<div class="text-danger small">${e(r.error)}</div>` : ""}</td><td>${e(__(r.kind))}</td>
						<td><span class="indicator-pill ${colour[r.status] || "gray"}">${e(__(r.status))}</span></td><td>${r.chunks}</td>
						<td style="text-align: right; white-space: nowrap"><a href="#" class="sa-re" data-id="${e(r.id)}">${__("Refresh")}</a> ·
							<a href="#" class="sa-pause" data-id="${e(r.id)}" data-paused="${r.status === "Paused" ? 0 : 1}">${r.status === "Paused" ? __("Resume") : __("Pause")}</a> ·
							<a href="#" class="sa-del" data-id="${e(r.id)}">${__("Remove")}</a></td></tr>`).join("")}</tbody></table>`
					: `<p class="text-muted">${__("The assistant knows nothing yet. Add your help center articles, a document, a web page or a question and answer.")}</p>`}`);
				$p.find(".sa-add").on("click", () => this.add_source());
				$p.find(".sa-re").on("click", (ev) => { ev.preventDefault(); call("reindex_source", { id: ev.currentTarget.dataset.id }, "POST").then(() => frappe.show_alert({ message: __("Refreshing…"), indicator: "blue" })); });
				$p.find(".sa-pause").on("click", (ev) => { ev.preventDefault(); call("pause_source", { id: ev.currentTarget.dataset.id, paused: ev.currentTarget.dataset.paused }, "POST").then(() => this.render()); });
				$p.find(".sa-del").on("click", (ev) => {
					ev.preventDefault();
					const id = ev.currentTarget.dataset.id;
					frappe.confirm(__("Remove this source? The assistant will stop using it. Your original file stays in your Google Drive."), () => call("delete_source", { id }, "POST").then(() => this.render()));
				});
			});
		}

		add_source() {
			const d = new frappe.ui.Dialog({
				title: __("Add a source"),
				fields: [
					{ fieldname: "kind", fieldtype: "Select", label: __("What do you want to add?"), reqd: 1, default: "Help articles",
						options: [["Help articles", __("My help center articles")], ["Uploaded document", __("A document")], ["Web page", __("A web page")], ["FAQ", __("A question and answer")], ["Knowledge item", __("My approved knowledge items")]].map((o) => o[0]).join("\n") },
					{ fieldname: "portal", fieldtype: "Data", label: __("Help center (address)"), depends_on: "eval:doc.kind=='Help articles'", description: __("The name of the help center, as shown on the Help Center page.") },
					{ fieldname: "file_html", fieldtype: "HTML", depends_on: "eval:doc.kind=='Uploaded document'",
						options: `<div class="form-group"><label>${__("Document")}</label><input type="file" class="form-control sa-file" accept=".pdf,.docx,.txt,.md,.html,.htm">
							<p class="help-box small text-muted">${__("PDF, Word, text, Markdown or HTML, up to 10 MB. It is kept in your own Google Drive, not on our servers.")}</p></div>` },
					{ fieldname: "url", fieldtype: "Data", label: __("Page address"), depends_on: "eval:doc.kind=='Web page'", description: __("Starts with https://. Only websites you listed in the settings can be read.") },
					{ fieldname: "question", fieldtype: "Data", label: __("Question"), depends_on: "eval:doc.kind=='FAQ'" },
					{ fieldname: "answer", fieldtype: "Small Text", label: __("Answer"), depends_on: "eval:doc.kind=='FAQ'" },
					{ fieldname: "language", fieldtype: "Select", label: __("Language"), options: "\nen\nbn" },
				],
				primary_action_label: __("Add"),
				primary_action: (v) => this.submit_source(d, v),
			});
			d.show();
			// The help center field takes the address chosen on the Help Center page; keep it simple for now.
			frappe.call({ method: "reckon_sales_agent.api_v1_conversations_help.list_portals", type: "GET" }).then((r) => {
				const items = (r.message && r.message.data && r.message.data.items) || [];
				if (items.length) {
					const f = d.get_field("portal");
					f.df.fieldtype = "Select";
					f.df.options = items.map((p) => p.id).join("\n");
					f.refresh();
					d.set_value("portal", items[0].id);
				}
			});
		}

		submit_source(d, v) {
			const data = { title: "", language: v.language || "", portal: v.portal, url: v.url, question: v.question, answer: v.answer };
			if (v.kind !== "Uploaded document") {
				return call("add_source", { kind: v.kind, data: JSON.stringify(data) }, "POST").then(() => { d.hide(); this.render(); });
			}
			const input = d.$wrapper.find(".sa-file")[0];
			const file = input && input.files && input.files[0];
			if (!file) { frappe.msgprint(__("Choose a file first.")); return; }
			const form = new FormData();
			form.append("kind", v.kind);
			form.append("data", JSON.stringify(data));
			form.append("file", file, file.name);
			return fetch("/api/method/" + API + "add_source", { method: "POST", body: form, headers: { "X-Frappe-CSRF-Token": frappe.csrf_token }, credentials: "same-origin" })
				.then((r) => r.json()).then((r) => {
					const body = r.message || {};
					if (!body.ok) { frappe.msgprint({ title: __("Could not do that"), message: e(body.error || __("Something went wrong.")), indicator: "red" }); return; }
					d.hide();
					this.render();
				});
		}

		// ---- settings
		pane_settings($p) {
			const s = this.settings;
			const $form = $('<div class="sa-form"></div>').appendTo($p.empty());
			this.form = new frappe.ui.FieldGroup({
				body: $form[0],
				fields: [
					{ fieldname: "enabled", fieldtype: "Check", label: __("Turn the assistant on"), default: s.enabled },
					{ fieldname: "name_shown", fieldtype: "Data", label: __("Name your customers see"), default: s.name_shown },
					{ fieldname: "tone", fieldtype: "Data", label: __("How it should sound"), default: s.tone, description: __("For example: friendly and professional") },
					{ fieldname: "guidelines", fieldtype: "Small Text", label: __("Guidelines"), default: s.guidelines, description: __("Anything it should always keep in mind about your business.") },
					{ fieldname: "blocked_topics", fieldtype: "Small Text", label: __("Topics it must never answer"), default: s.blocked_topics, description: __("One per line. Questions about these always go to a person.") },
					{ fieldname: "handoff_message", fieldtype: "Small Text", label: __("What customers read when a person takes over"), default: s.handoff_message },
					{ fieldname: "languages", fieldtype: "Data", label: __("Languages it may use"), default: s.languages, description: __("en, bn") },
					{ fieldname: "banglish_reply", fieldtype: "Select", label: __("When a customer writes Bangla in English letters, reply in"), options: "Bangla\nEnglish", default: s.banglish_reply },
					{ fieldname: "col1", fieldtype: "Section Break", label: __("Safety") },
					{ fieldname: "auto_reply_min_citations", fieldtype: "Int", label: __("Sources an answer must show"), default: s.auto_reply_min_citations },
					{ fieldname: "max_ai_turns_per_conversation", fieldtype: "Int", label: __("Most answers in one conversation before a person joins"), default: s.max_ai_turns_per_conversation },
					{ fieldname: "daily_ai_cap", fieldtype: "Int", label: __("Daily limit of AI answers (0 = no extra limit)"), default: s.daily_ai_cap },
					{ fieldname: "allowed_link_domains", fieldtype: "Small Text", label: __("Websites the assistant may link to"), default: s.allowed_link_domains, description: __("One per line. Links to any other website are removed from its answers.") },
					{ fieldname: "web_allowed_domains", fieldtype: "Small Text", label: __("Websites it may read as a source"), default: s.web_allowed_domains },
					{ fieldname: "col2", fieldtype: "Section Break", label: __("Helping your team") },
					{ fieldname: "copilot_enabled", fieldtype: "Check", label: __("Let my team ask for suggested replies, summaries and translations"), default: s.copilot_enabled },
					{ fieldname: "auto_resolve_enabled", fieldtype: "Check", label: __("Close conversations that look finished"), default: s.auto_resolve_enabled },
					{ fieldname: "auto_resolve_after_hours", fieldtype: "Int", label: __("Close after this many quiet hours"), default: s.auto_resolve_after_hours },
					{ fieldname: "col3", fieldtype: "Section Break", label: __("Automatic replies") },
					{ fieldname: "auto_reply_enabled", fieldtype: "Check", label: __("Allow the assistant to reply to customers by itself"), default: s.auto_reply_enabled,
						description: __("Only a company admin can turn this on. It replies only inside your working hours, only on website, Messenger and Instagram inboxes you set to \"Replies by itself\", and only when its answer passes every safety check. Everything else waits for your team.") },
					{ fieldname: "col4", fieldtype: "Section Break", label: __("Search") },
					{ fieldname: "synonyms", fieldtype: "Small Text", label: __("Words that mean the same"), default: s.synonyms, description: __("One group per line, single words separated by commas. For example: refund, return, reimbursement") },
					{ fieldname: "retrieval_floor", fieldtype: "Float", label: __("How close a source must match (0 to 1)"), default: s.retrieval_floor, description: __("Leave empty for the safe default.") },
				],
			});
			this.form.make();
			$(`<button class="btn btn-primary btn-sm" style="margin-top: 12px">${__("Save")}</button>`).appendTo($p).on("click", () => this.save_settings());
		}

		save_settings() {
			const v = this.form.get_values();
			if (!v) return;
			const turning_on = v.auto_reply_enabled && !this.settings.auto_reply_enabled;
			const send = (confirm) => call("save_assistant_settings", { data: JSON.stringify(v), confirm: confirm || "" }, "POST").then((s) => {
				this.settings = s;
				frappe.show_alert({ message: __("Saved"), indicator: "green" });
				this.render();
			});
			if (!turning_on) return send("");
			frappe.prompt([{ fieldname: "confirm", fieldtype: "Data", label: __("Type {0} to confirm", [this.settings.auto_reply_phrase]), reqd: 1,
				description: __("The assistant will reply to customers without a person reading the reply first. You can turn this off at any time.") }],
				(c) => send(c.confirm), __("Turn on automatic replies?"), __("Turn on"));
		}

		// ---- inboxes
		pane_inboxes($p) {
			return call("list_inbox_modes").then((d) => {
				const rows = d.items || [];
				$p.html(rows.length ? `<p class="text-muted">${__("Choose what the assistant does in each inbox.")}</p><table class="table table-sm"><tbody>
					${rows.map((r) => `<tr><td>${e(r.title)} <span class="text-muted small">${e(r.channel)}</span></td><td>
					<select class="form-control input-sm sa-mode" data-id="${e(r.id)}" style="max-width: 320px">${Object.keys(MODES).filter((m) => m !== "Auto reply" || r.auto_possible).map((m) => `<option value="${e(m)}" ${m === r.mode ? "selected" : ""}>${e(MODES[m])}</option>`).join("")}</select></td></tr>`).join("")}</tbody></table>
					<p class="text-muted small">${__("Working hours for automatic replies are set in Conversation settings.")}</p>` : `<p class="text-muted">${__("You have no inboxes yet.")}</p>`);
				$p.find(".sa-mode").on("change", (ev) => {
					const el = ev.currentTarget;
					call("set_inbox_mode", { inbox: el.dataset.id, mode: el.value }, "POST").then(() => frappe.show_alert({ message: __("Saved"), indicator: "green" })).catch(() => this.render());
				});
			});
		}

		// ---- test console
		pane_test($p) {
			$p.html(`<p class="text-muted">${__("Ask a question as a customer would. Nothing is sent to anyone and nothing is saved.")}</p>
				<div style="display: flex; gap: 8px; max-width: 760px"><input class="form-control sa-q" maxlength="500" placeholder="${__("Type a question")}"><button class="btn btn-primary btn-sm sa-ask">${__("Ask")}</button></div>
				<div class="sa-out" style="margin-top: 16px; max-width: 760px"></div>`);
			const ask = () => {
				const q = $p.find(".sa-q").val();
				$p.find(".sa-out").html(`<span class="text-muted">${__("Thinking…")}</span>`);
				call("playground", { question: q }, "POST").then((r) => {
					$p.find(".sa-out").html(`<div class="frappe-card" style="padding: 14px">
						<div><b>${e(__(r.outcome))}</b></div>
						${r.answer ? `<p style="white-space: pre-wrap; margin: 10px 0">${e(r.answer)}</p>` : ""}
						${(r.why || []).length ? `<p class="text-muted small">${r.why.map(e).join("<br>")}</p>` : ""}
						${(r.sources || []).length ? `<div class="small"><b>${__("Sources it used")}</b><ul>${r.sources.map((s) => `<li>${e(s.title)} <span class="text-muted">(${s.score})</span></li>`).join("")}</ul></div>` : ""}
						${(r.found || []).length ? `<div class="small text-muted"><b>${__("What it found")}</b><ul>${r.found.map((s) => `<li>${e(s.title)}${s.heading ? " › " + e(s.heading) : ""} (${s.score})</li>`).join("")}</ul></div>` : ""}
					</div>`);
				}).catch(() => $p.find(".sa-out").empty());
			};
			$p.find(".sa-ask").on("click", ask);
			$p.find(".sa-q").on("keydown", (ev) => { if (ev.key === "Enter") ask(); });
		}

		// ---- review
		pane_answers($p) {
			return call("list_answers", { limit: 30 }).then((d) => {
				const rows = d.items || [];
				$p.html(rows.length ? rows.map((r) => `<div class="frappe-card" style="padding: 12px; margin-bottom: 10px">
					<div class="text-muted small">${e(frappe.datetime.str_to_user(r.when.slice(0, 16)))} · ${e(__(r.decision))}${r.reason ? " · " + e(r.reason) : ""}</div>
					<div style="margin: 6px 0"><b>${e(r.question)}</b></div>
					${r.answer ? `<div style="white-space: pre-wrap">${e(r.answer)}</div>` : ""}
					${(r.sources || []).length ? `<div class="small text-muted">${__("Sources")}: ${r.sources.map((s) => e(s.title)).join(", ")}</div>` : ""}
					<div style="margin-top: 8px"><button class="btn btn-xs ${r.review === "Good" ? "btn-success" : "btn-default"} sa-rate" data-id="${e(r.id)}" data-rating="Good">${__("Good answer")}</button>
					<button class="btn btn-xs ${r.review === "Bad" ? "btn-danger" : "btn-default"} sa-rate" data-id="${e(r.id)}" data-rating="Bad">${__("Not good")}</button></div></div>`).join("")
					: `<p class="text-muted">${__("No answers yet.")}</p>`);
				$p.find(".sa-rate").on("click", (ev) => {
					const el = ev.currentTarget;
					call("review_answer", { id: el.dataset.id, rating: el.dataset.rating }, "POST").then(() => this.render());
				});
			});
		}
	}
})();
