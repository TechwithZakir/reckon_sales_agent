// Support assistant: what it knows, how it behaves, where it may answer, and a place to test it.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const API = "reckon_sales_agent.api_v1_conversations_ai.";
	const DATA_API = "reckon_sales_agent.api_v1_conversations_data.";
	const e = frappe.utils.escape_html;

	function call(method, args, type, api) {
		return frappe.call({ method: (api || API) + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => {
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

	const TABS = [["knowledge", __("What it knows")], ["settings", __("How it behaves")], ["inboxes", __("Where it answers")], ["test", __("Try it")], ["answers", __("Its answers")], ["records", __("Customer records")]];
	const MODES = { Off: __("Off"), "Copilot only": __("Only helps my team"), "Draft for approval": __("Writes replies for my team to approve"), "Auto reply": __("Replies by itself") };

	// The sentence is built here from the numbers so it can be translated; the server's English headline is only a fallback.
	function headline(sum) {
		const need = (sum.failed || 0) + (sum.stale || 0);
		if (!sum.sources) return __("The assistant knows nothing yet. Add a source and it will start answering from it.");
		if (need) return __("{0} of your {1} sources need a look.", [need, sum.sources]);
		return __("All {0} sources are up to date.", [sum.sources]);
	}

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
			return Promise.all([call("list_sources"), call("get_knowledge_summary").catch(() => null)]).then(([d, sum]) => {
				const rows = d.items || [];
				const colour = { Active: "green", Paused: "gray", Processing: "orange", Failed: "red" };
				const card = sum ? `<div class="sa-summary" style="margin-bottom: 12px; padding: 10px 12px; border: 1px solid var(--border-color); border-radius: 8px">
					<div><b>${e(headline(sum))}</b></div>
					<div class="small text-muted" style="margin-top: 4px">${__("Sources")}: ${sum.sources} · ${__("Passages")}: ${sum.passages} ·
						${__("Last refreshed")}: ${e(sum.last_refresh ? frappe.datetime.str_to_user(sum.last_refresh) : __("never"))} ·
						${__("Out of date")}: ${sum.stale} · ${__("Failed")}: ${sum.failed}</div>
					<div class="small" style="margin-top: 4px"><span class="indicator-pill ${sum.mode === "Keyword and Claude" ? "blue" : "green"}">${e(__(sum.mode_label))}</span>
						<span class="text-muted">${e(__(sum.mode_text))}</span>${(sum.mode_notes || []).map((n) => `<div class="text-warning">${e(__(n))}</div>`).join("")}</div>
					${(sum.attention || []).length ? `<ul class="small" style="margin: 6px 0 0 16px">${sum.attention.map((a) => `<li>${e(a.title)}: ${e(a.problem)}</li>`).join("")}</ul>` : ""}</div>` : "";
				$p.html(`${card}<div style="margin-bottom: 10px"><button class="btn btn-primary btn-sm sa-add">${__("Add a source")}</button></div>
					${rows.length ? `<table class="table table-sm"><thead><tr><th>${__("Source")}</th><th>${__("Kind")}</th><th>${__("Status")}</th><th>${__("Passages")}</th><th></th></tr></thead><tbody>
					${rows.map((r) => `<tr><td>${e(r.title)}<div class="small text-muted">${e(r.state_template ? __(r.state_template, r.state_args) : (r.state_text || ""))}</div></td><td>${e(__(r.kind))}</td>
						<td><span class="indicator-pill ${r.state_tone || colour[r.status] || "gray"}">${e(__(r.state || r.status))}</span></td><td>${r.chunks}</td>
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
						description: __("Only a company admin can turn this on. It replies only inside your working hours, only on website, Messenger and Instagram inboxes you set to \"Replies by itself\" and on WhatsApp inboxes you switch on yourself, and only when its answer passes every safety check. Everything else waits for your team.") },
					{ fieldname: "col4", fieldtype: "Section Break", label: __("Search") },
					{ fieldname: "retrieval_mode", fieldtype: "Select", label: __("How the assistant finds articles"), default: s.retrieval_mode || "Keyword and Claude",
						options: [{ value: "Keyword and Claude", label: __("Keyword search, with Claude's help (usual choice)") },
							{ value: "All articles to Claude", label: __("Small help centre: Claude reads everything") },
							{ value: "Vector search", label: __("Advanced: needs a separate embeddings provider") }],
						description: __("Claude reads everything only works while all your articles fit in one request, and each question then uses one AI call from your monthly limit. Vector search only works when someone adds a separate embeddings provider; until then the assistant quietly uses keyword search.") },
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

		// The owner's three WhatsApp switches for one inbox. Everything starts off; test mode starts on.
		whatsapp_box(r) {
			const w = r.whatsapp;
			const box = (k, label, help, on, off) => `<div class="checkbox" style="margin: 6px 0 0"><label><input type="checkbox" class="sa-wa" data-k="${k}" ${on ? "checked" : ""} ${off ? "disabled" : ""}> ${label}</label>
				<div class="text-muted small" style="margin-left: 20px">${help}</div></div>`;
			return `<div class="sa-wa-box" data-id="${e(r.id)}" style="margin-top: 8px; padding: 8px 12px; border: 1px solid var(--border-color); border-radius: 8px; max-width: 520px">
				${box("auto", __("Answer on WhatsApp by itself"), __("Only inside the 24 hours after the customer's last message, only from your approved sources, and never on topics you keep for people. Anything else goes to your team."), w.auto, false)}
				${box("dry_run", __("Test mode"), __("The assistant writes its replies but does not send them. You read them in the conversation and approve them yourself."), w.dry_run, !w.auto)}
				${box("trust_new", __("Trust new contacts"), __("Without this, the first reply to someone you have never written to always waits for your approval."), w.trust_new, !w.auto)}
			</div>`;
		}

		// ---- inboxes
		pane_inboxes($p) {
			return call("list_inbox_modes").then((d) => {
				const rows = d.items || [];
				$p.html(rows.length ? `<p class="text-muted">${__("Choose what the assistant does in each inbox.")}</p><table class="table table-sm"><tbody>
					${rows.map((r) => `<tr><td>${e(r.title)} <span class="text-muted small">${e(r.channel)}</span></td><td>
					<select class="form-control input-sm sa-mode" data-id="${e(r.id)}" style="max-width: 320px">${Object.keys(MODES).filter((m) => m !== "Auto reply" || r.auto_possible || m === r.mode).map((m) => `<option value="${e(m)}" ${m === r.mode ? "selected" : ""}>${e(MODES[m])}</option>`).join("")}</select>${r.whatsapp ? this.whatsapp_box(r) : ""}</td></tr>`).join("")}</tbody></table>
					<p class="text-muted small">${__("Working hours for automatic replies are set in Conversation settings.")}</p>` : `<p class="text-muted">${__("You have no inboxes yet.")}</p>`);
				$p.find(".sa-wa").on("change", (ev) => {
					const $box = $(ev.currentTarget).closest(".sa-wa-box");
					const on = (k) => ($box.find(`[data-k="${k}"]`).is(":checked") ? 1 : 0);
					const send = () => call("set_whatsapp_inbox", { inbox: $box.data("id"), auto: on("auto"), trust_new: on("trust_new"), dry_run: on("dry_run") }, "POST")
						.then(() => { frappe.show_alert({ message: __("Saved"), indicator: "green" }); this.render(); }).catch(() => this.render());
					if (ev.currentTarget.dataset.k === "auto" && on("auto")) {
						frappe.confirm(__("Let the assistant answer customers on this WhatsApp number by itself? It starts in test mode, so nothing is sent until you turn test mode off."), send, () => this.render());
					} else if (ev.currentTarget.dataset.k === "dry_run" && !on("dry_run")) {
						frappe.confirm(__("Turn off test mode? The assistant will then send its replies on WhatsApp without a person reading them first."), send, () => this.render());
					} else {
						send();
					}
				});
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

		// ---- customer records (data skills): what the assistant may look up about the customer it is talking to
		pane_records($p) {
			return call("list_data_skills", {}, "GET", DATA_API).then((d) => {
				this.records = d;
				const ON = __("On"), OFF = __("Off");
				$p.html(`<div style="max-width: 860px">
					<p class="text-muted">${__("The assistant can look up a customer's own records, for example their orders, invoices or meetings, and answer from them. It only reads. It only does so for a customer whose identity is verified, and only for that customer's records, never anyone else's. Every lookup is off until you switch it on, and every lookup is recorded.")}</p>
					${(d.items || []).map((s) => this.record_card(s, d)).join("")}
					${(d.items || []).length ? "" : `<p class="text-muted">${__("No customer-record lookups are available yet.")}</p>`}
					<div class="frappe-card" style="padding: 14px; margin-top: 16px">
						<div style="font-weight: 600; margin-bottom: 4px">${__("Recent lookups")}</div>
						<p class="text-muted small" style="margin: 0 0 8px">${__("The last lookups the assistant made, including your own tests. Only what was looked up, when and how many records were found are shown, never the records themselves.")}</p>
						<div class="sa-rlog"><span class="text-muted">${__("Loading…")}</span></div>
					</div>
					<div class="frappe-card" style="padding: 14px; margin-top: 16px">
						<div style="font-weight: 600; margin-bottom: 4px">${__("Try a question")}</div>
						<p class="text-muted small" style="margin: 0 0 8px">${__("See which lookup a question would use. Choose a conversation to see what it would find for that customer. Nothing is sent and nothing is changed.")}</p>
						<div style="display: flex; gap: 8px; flex-wrap: wrap"><input class="form-control sa-rq" maxlength="500" style="flex: 2; min-width: 240px" placeholder="${__("For example: where is my order?")}">
							<div class="sa-rconv" style="flex: 1; min-width: 200px"></div>
							<button class="btn btn-primary btn-sm sa-rask">${__("Test")}</button></div>
						<div class="sa-rout" style="margin-top: 12px"></div>
					</div></div>`);
				$p.find(".sa-rcard").each((_, el) => this.bind_record_card($(el), d));
				this.conv_control = frappe.ui.form.make_control({ parent: $p.find(".sa-rconv"), render_input: true,
					df: { fieldtype: "Link", options: "Sales Conversation", fieldname: "conversation", placeholder: __("A conversation (optional)") } });
				this.load_lookup_log($p);
				const ask = () => this.ask_records($p);
				$p.find(".sa-rask").on("click", ask);
				$p.find(".sa-rq").on("keydown", (ev) => { if (ev.key === "Enter") ask(); });
			}).catch(() => {
				$p.html(`<p class="text-muted">${__("The customer-record lookups could not be loaded. Please try again.")} <button class="btn btn-default btn-xs sa-rretry">${__("Try again")}</button></p>`);
				$p.find(".sa-rretry").on("click", () => this.render());
			});
		}

		load_lookup_log($p) {
			const $log = $p.find(".sa-rlog");
			call("list_data_lookups", { limit: 30 }, "GET", DATA_API).then((d) => {
				const rows = d.items || [];
				if (!rows.length) { $log.html(`<span class="text-muted">${__("No lookups yet. When a verified customer asks about their own records, or when you test a question, it is listed here.")}</span>`); return; }
				$log.html(`<table class="table table-sm" style="margin: 0"><thead><tr><th>${__("When")}</th><th>${__("Lookup")}</th><th>${__("Result")}</th><th>${__("Records")}</th><th>${__("Conversation")}</th></tr></thead><tbody>${rows.map((r) => `<tr>
					<td>${e(frappe.datetime.str_to_user(r.when))}</td>
					<td>${e(__(r.title))}${r.test ? ` <span class="indicator-pill gray">${__("Test")}</span>` : ""}</td>
					<td><span class="indicator-pill ${r.ok ? "green" : "orange"}">${e(__(r.outcome))}</span>${r.why ? `<div class="small text-muted">${e(__(r.why))}</div>` : ""}</td>
					<td>${r.rows}</td><td>${r.conversation ? `<a href="/desk/sales-conversation/${encodeURIComponent(r.conversation)}">${e(r.conversation)}</a>` : ""}</td></tr>`).join("")}</tbody></table>`);
			}).catch(() => $log.html(`<span class="text-muted">${__("The recent lookups could not be loaded. Please try again in a moment.")}</span>`));
		}

		record_card(s, d) {
			const money = s.sensitive;
			const fields = s.fields.filter((f) => f.can_show).map((f) => `<label style="display: inline-block; margin: 2px 14px 2px 0; font-weight: normal"><input type="checkbox" class="sa-rfield" value="${e(f.name)}" ${f.allowed ? "checked" : ""}> ${e(__(f.label))}</label>`).join("");
			return `<div class="frappe-card sa-rcard" data-skill="${e(s.skill)}" style="padding: 14px; margin-bottom: 12px">
				<div style="display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap">
					<div><b>${e(__(s.title))}</b> <span class="indicator-pill ${s.enabled ? "green" : "gray"}">${s.enabled ? __("On") : __("Off")}</span>
						${money ? `<span class="indicator-pill orange">${__("Money or order details")}</span>` : ""}
						<div class="text-muted small" style="margin-top: 2px">${e(__(s.description))}</div></div>
					<label style="font-weight: normal; white-space: nowrap"><input type="checkbox" class="sa-ron" ${s.enabled ? "checked" : ""}> ${__("Allow the assistant to use this lookup")}</label>
				</div>
				<div class="sa-rbody" style="margin-top: 10px; ${s.enabled ? "" : "opacity: .55"}">
					<div class="small text-muted" style="margin-bottom: 2px">${__("Details the customer may be shown")}</div>
					<div>${fields}</div>
					<div style="display: flex; gap: 16px; flex-wrap: wrap; margin-top: 10px; align-items: center">
						<label style="font-weight: normal">${__("Most records to show")} <input type="number" class="form-control input-xs sa-rrows" min="0" max="${s.max_rows_limit}" value="${s.max_rows}" style="width: 70px; display: inline-block"></label>
						<label style="font-weight: normal">${__("Lookups allowed per day")} <input type="number" class="form-control input-xs sa-rcap" min="1" value="${s.daily_cap}" style="width: 90px; display: inline-block"></label>
						<span class="text-muted small">${__("Used today")}: ${s.calls_today}</span>
					</div>
					<div style="margin-top: 10px; padding: 10px; border: 1px solid var(--border-color); border-radius: 6px">
						<label style="font-weight: 600; margin: 0"><input type="checkbox" class="sa-rauto" ${s.auto_send ? "checked" : ""} ${d.can_allow_auto_send ? "" : "disabled"}> ${__("Send answers without approval")}</label>
						<div class="small text-muted" style="margin-top: 4px">${money
							? __("Off (recommended): answers that use money or order details wait as a draft for a person to approve. On: the assistant sends them itself, but only to a verified customer, in an inbox you set to reply by itself, and inside business hours. A wrong answer would then reach the customer without a person reading it.")
							: __("These details are not money or order details, so answers are not held back by this lookup. This switch only matters for lookups that hold money or order details.")}
							${d.can_allow_auto_send ? "" : `<br>${__("Only a company admin can change this.")}`}</div>
					</div>
				</div>
				<div style="margin-top: 10px"><button class="btn btn-primary btn-xs sa-rsave">${__("Save")}</button></div></div>`;
		}

		bind_record_card($c, d) {
			const skill = $c.data("skill");
			const spec = (d.items || []).find((x) => x.skill === skill);
			$c.find(".sa-ron").on("change", (ev) => $c.find(".sa-rbody").css("opacity", ev.currentTarget.checked ? 1 : 0.55));
			$c.find(".sa-rsave").on("click", () => {
				const fields = $c.find(".sa-rfield:checked").map((_, el) => el.value).get();
				if (!fields.length) { frappe.msgprint(__("Choose at least one detail.")); return; }
				const payload = { enabled: $c.find(".sa-ron").prop("checked") ? 1 : 0, auto_send: $c.find(".sa-rauto").prop("checked") ? 1 : 0,
					max_rows: $c.find(".sa-rrows").val() || 0, daily_cap: $c.find(".sa-rcap").val() || 200, allowed_fields: fields };
				const send = (confirm) => call("save_data_skill", { skill, data: JSON.stringify(payload), confirm: confirm || "" }, "POST", DATA_API)
					.then(() => { frappe.show_alert({ message: __("Saved"), indicator: "green" }); this.render(); });
				const turning_on = payload.enabled && payload.auto_send && !(spec && spec.auto_send);
				if (!turning_on) return send("");
				frappe.prompt([{ fieldname: "confirm", fieldtype: "Data", label: __("Type {0} to confirm", [d.confirm_phrase]), reqd: 1,
					description: __("Answers with this customer's own records will be sent without a person reading them first. You can turn this off at any time.") }],
					(c) => send(c.confirm), __("Send answers without approval?"), __("Turn on"));
			});
		}

		ask_records($p) {
			const q = $p.find(".sa-rq").val();
			const conversation = (this.conv_control && this.conv_control.get_value()) || "";
			const $out = $p.find(".sa-rout").html(`<span class="text-muted">${__("Thinking…")}</span>`);
			call("try_data_question", { question: q, conversation }, "POST", DATA_API).then((r) => {
				this.load_lookup_log($p);
				const tone = r.status === "ok" ? "green" : "orange";
				$out.html(`<div class="frappe-card" style="padding: 12px">
					${r.title ? `<div><b>${e(__(r.title))}</b> ${r.mode === "conversation" && r.status ? `<span class="indicator-pill ${tone}">${e(__(r.status === "ok" ? "Found" : r.status === "empty" ? "Nothing found" : r.status === "denied" ? "Not allowed" : "No lookup"))}</span>` : ""}</div>` : ""}
					<p style="margin: 8px 0">${e(__(r.message || ""))}${r.note ? " " + e(__(r.note)) : ""}${r.hint ? " " + e(__(r.hint)) : ""}</p>
					${r.details && r.details.length ? `<div class="small text-muted">${__("It could show")}: ${r.details.map((x) => e(__(x))).join(", ")}</div>` : ""}
					${r.records ? `<div style="white-space: pre-wrap; margin-top: 8px; padding: 8px; background: var(--control-bg); border-radius: 6px">${e(r.records)}</div>` : ""}
					${r.decision ? `<div class="small" style="margin-top: 8px"><span class="indicator-pill ${r.decision === "waits_for_approval" ? "orange" : "blue"}">${r.decision === "waits_for_approval" ? __("Would wait for a person to approve it") : __("Could be sent by itself")}</span></div>` : ""}
				</div>`);
			}).catch(() => $out.empty());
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
