// Chat and channels: where a manager adds a channel (website chat, email, WhatsApp, Messenger, Instagram, API),
// sets how the chat bubble looks, and copies the one-line embed code. Server text is only ever inserted as text.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const API = "reckon_sales_agent.api_v1_conversations_inboxes.";
	const V = "?v=20261217j";
	const RSA_UI = "/assets/reckon_sales_agent/js/rsa_ui.js" + V + ".js";
	const PAGES_CSS = "/assets/reckon_sales_agent/css/conv_pages.css" + V + ".css";
	// A confirmation: a title that names the thing, a button that names the action, and a Cancel.
	const ask = (title, message, label, done, onCancel) => frappe.require(RSA_UI, () => window.rsa_ui.confirm(title, message, label, done, onCancel));
	// The colours the visitor can pick for the chat bubble. They are customer-facing data, so they stay fixed hex values.
	const COLOURS = ["blue", "indigo", "purple", "pink", "red", "orange", "amber", "green", "teal", "grey"];
	const HEX = { grey: "#4b5563", red: "#c62828", orange: "#d9480f", amber: "#b7791f", green: "#2f855a", teal: "#0f766e", blue: "#1f6feb", indigo: "#4f46e5", purple: "#7e3ff2", pink: "#be185d" };

	function call(method, args, type) {
		return frappe.call({ method: API + method, args: args || {}, type: type || "GET" }).then((r) => r.message);
	}
	const post = (m, a) => call(m, a, "POST");
	function text(tag, value, cls) { const n = document.createElement(tag); if (cls) n.className = cls; n.textContent = value == null ? "" : String(value); return n; }

	class Screen {
		constructor(wrapper) {
			this.page = frappe.ui.make_app_page({ parent: wrapper, title: __("Chat and channels"), single_column: true });
			this.body = $("<div class='rsa-conv-inboxes'></div>").appendTo(this.page.main);
			this.page.set_primary_action(__("Add a channel"), () => this.add(), "add");
			this.options = null;
			this.refresh();
		}

		// Every dialog here: role=dialog and aria-modal, Escape closes it, Tab stays inside it, and focus goes back to the
		// button that opened it (or to the page's main button when that button has been redrawn).
		remember() { if (document.activeElement && document.activeElement !== document.body) this.opener = document.activeElement; }

		present(dialog) {
			const opener = this.opener;
			dialog.show();
			const $wrap = dialog.$wrapper || dialog.$wrap;
			if (!$wrap) return;
			const box = $wrap.find(".modal-dialog").attr({ role: "dialog", "aria-modal": "true", "aria-label": dialog.title || "" });
			const focusables = () => $wrap.find("a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])").filter(":visible").toArray();
			$wrap.off("keydown.rsaDialog").on("keydown.rsaDialog", (ev) => {
				if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); dialog.hide(); return; }
				if (ev.key !== "Tab") return;
				const items = focusables();
				if (!items.length) return;
				const first = items[0], last = items[items.length - 1];
				if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
				else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
				else if (!$wrap[0].contains(document.activeElement)) { ev.preventDefault(); first.focus(); }
			});
			$wrap.one("hidden.bs.modal", () => {
				const target = opener && document.body.contains(opener) ? opener : this.page.btn_primary && this.page.btn_primary[0];
				if (target && target.focus) target.focus();
			});
			if (box.length && !$wrap[0].contains(document.activeElement)) { const first = focusables()[0]; if (first) first.focus(); }
		}

		refresh() {
			this.body.empty().append($("<p class='text-muted'></p>").text(__("Loading…")));
			// A connected WhatsApp number gets its inbox here before the first customer writes (a manager's page load, once).
			const ensure = this.ensured ? Promise.resolve() : new Promise((done) => frappe.call({ method: API + "ensure_whatsapp_inbox", type: "POST", silent: true, callback: () => done(), error: () => done() })).then(() => { this.ensured = true; });
			return ensure.then(() => Promise.all([call("list_inboxes"), call("channel_options")])).then(([rows, options]) => {
				this.options = options;
				this.body.empty();
				if (!rows.length) {
					this.body.append($("<div class='text-muted rsa-u67'></div>")
						.text(__("You have no channels yet. Choose “Add a channel” to start. Website chat is the quickest.")));
				}
				rows.forEach((row) => this.card(row));
			});
		}

		card(row) {
			const box = $("<div class='frappe-card rsa-u30'></div>").appendTo(this.body);
			const top = $("<div class='rsa-u68'></div>").appendTo(box);
			const label = (this.options.channels.find((c) => c.type === row.channel_type) || {}).label || row.channel_type;
			const who = $("<div></div>").appendTo(top);
			who.append($("<strong></strong>").text(row.title || row.name)).append($("<span class='text-muted rsa-u69'></span>").text(label));
			const status = $("<span class='indicator-pill'></span>").text(row.enabled ? __("On") : __("Off"))
				.addClass(row.enabled ? "green" : "gray").appendTo(who.append(" "));
			const actions = $("<div></div>").appendTo(top);
			$("<button class='btn btn-default btn-sm'></button>").text(__("Settings")).appendTo(actions).on("click", () => this.settings(row));
			if (row.channel_type === "Website") {
				const held = row.held ? __("Held messages ({0})", [row.held]) : __("Held messages");
				$("<button class='btn btn-default btn-sm rsa-u66'></button>").text(held).appendTo(actions).on("click", () => this.heldMessages(row));
			}
			$("<button class='btn btn-default btn-sm rsa-u66'></button>").text(__("Send a test")).appendTo(actions).on("click", () => {
				post("test_channel", { inbox: row.name }).then((r) => frappe.msgprint({ title: r.ok ? __("It works") : __("Not working yet"), message: frappe.utils.escape_html(r.detail || ""), indicator: r.ok ? "green" : "orange" }));
			});
			void status;
		}

		add() {
			this.remember();
			const channels = this.options.channels;
			const dialog = new frappe.ui.Dialog({
				title: __("Add a channel"),
				fields: [
					{ fieldtype: "Select", fieldname: "channel_type", label: __("What do you want to connect?"),
						options: channels.filter((c) => c.ready).map((c) => ({ value: c.type, label: c.label })) },
					{ fieldtype: "HTML", fieldname: "hint" },
					{ fieldtype: "Data", fieldname: "title", label: __("A name for this channel"), description: __("Only your team sees this name.") },
					{ fieldtype: "Select", fieldname: "social_account", hidden: 1, label: __("Which account?"), options: [] },
					{ fieldtype: "Select", fieldname: "email_account", hidden: 1, label: __("Which email account?"), options: [] },
					{ fieldtype: "Select", fieldname: "whatsapp_account", hidden: 1, label: __("Which WhatsApp number?"), options: [] },
				],
				primary_action_label: __("Add"),
				primary_action: (values) => {
					if (dialog._saving) return;
					const need = [["channel_type", __("What do you want to connect?")], ["title", __("A name for this channel")], ["social_account", __("Which account?")], ["email_account", __("Which email account?")], ["whatsapp_account", __("Which WhatsApp number?")]]
						.find(([k]) => !(dialog.fields_dict[k].df.hidden) && !String(values[k] || "").trim());
					if (need) { dialog.$wrapper.find(".rsa-dlg-err").remove(); dialog.$wrapper.find(".modal-body").prepend($("<p class='rsa-dlg-err text-danger' role='alert'></p>").text(__("Please fill in “{0}”.", [need[1]]))); return; }
					dialog._saving = true; dialog.get_primary_btn().prop("disabled", true);
					post("save_inbox", { data: JSON.stringify(values) }).then((row) => { dialog.hide(); this.refresh().then(() => this.settings(row)); },
						() => { dialog._saving = false; dialog.get_primary_btn().prop("disabled", false); });
				},
			});
			dialog.set_secondary_action(() => dialog.hide()); dialog.set_secondary_action_label(__("Cancel"));
			const sync = () => {
				const type = dialog.get_value("channel_type");
				const pick = (field, list, show) => {
					dialog.set_df_property(field, "options", list);
					dialog.set_df_property(field, "hidden", show ? 0 : 1);
									};
				const o = this.options;
				pick("social_account", (type === "Messenger" ? o.facebook_pages : o.instagram_accounts).map((a) => ({ value: a.name, label: a.label })), type === "Messenger" || type === "Instagram");
				pick("email_account", o.email_accounts.map((a) => ({ value: a.name, label: a.email || a.name })), type === "Email");
				pick("whatsapp_account", o.whatsapp_accounts.map((a) => ({ value: a.name, label: a.label })), type === "WhatsApp");
				const info = (channels.find((c) => c.type === type) || {}).help || "";
				dialog.fields_dict.hint.$wrapper.empty().append($("<p class='text-muted'></p>").text(info));
			};
			this.present(dialog);
			dialog.fields_dict.channel_type.df.onchange = sync;
			dialog.set_value("channel_type", "Website");
			sync();
		}

		heldMessages(row) {
			this.remember();
			const dialog = new frappe.ui.Dialog({ title: __("Held messages: {0}", [row.title || row.name]), size: "large",
				fields: [{ fieldtype: "HTML", fieldname: "list" }] });
			this.present(dialog);
			const holder = dialog.fields_dict.list.$wrapper;
			holder.empty().append($("<p class='text-muted'></p>").text(__("Loading")));
			const load = () => call("list_held_messages", { inbox: row.name }).then((items) => {
				holder.empty().append($("<p class='text-muted'></p>").text(__("These messages looked like spam, so they were not added to Conversations. The visitor was not told. Approve a message that is real, or dismiss it to delete it.")));
				if (!items.length) { holder.append($("<p></p>").text(__("Nothing is waiting. Messages that look like spam will appear here."))); return; }
				items.forEach((it) => {
					const box = $("<div class='frappe-card rsa-held'></div>").appendTo(holder);
					box.append($("<div class='text-muted rsa-small'></div>").text([it.reason, it.name, it.email, it.phone].filter(Boolean).join(" · ")));
					box.append($("<div class='rsa-prewrap'></div>").text(it.text + (it.long ? "…" : "")));
					const buttons = $("<div></div>").appendTo(box);
					const act = (action) => post("review_held_message", { session: it.session, item: it.item, action }).then(load);
					$("<button class='btn btn-primary btn-xs'></button>").text(__("Approve")).appendTo(buttons).on("click", () => act("approve"));
					$("<button class='btn btn-default btn-xs rsa-ml'></button>").text(__("Dismiss")).appendTo(buttons).on("click", () => act("dismiss"));
				});
			}, () => holder.empty().append($("<p class='text-danger'></p>").text(__("Could not load the held messages. Please try again."))));
			load();
			dialog.onhide = () => this.refresh();
		}

		settings(row) {
			this.remember();
			call("get_inbox", { inbox: row.name }).then((inbox) => {
				if (inbox.channel_type === "Website") return this.websiteSettings(inbox);
				if (inbox.channel_type === "API") return this.apiSettings(inbox);
				if (inbox.channel_type === "Telegram") return this.telegramSettings(inbox);
				return this.simpleSettings(inbox);
			});
		}

		simpleSettings(inbox) {
			const dialog = new frappe.ui.Dialog({
				title: inbox.title || inbox.name,
				fields: [
					{ fieldtype: "Data", fieldname: "title", label: __("Name"), default: inbox.title },
					{ fieldtype: "Check", fieldname: "enabled", label: __("Receive messages on this channel"), default: inbox.enabled ? 1 : 0 },
					{ fieldtype: "HTML", fieldname: "danger" },
				],
				primary_action_label: __("Save"),
				primary_action: (v) => post("save_inbox", { data: JSON.stringify({ name: inbox.name, title: v.title, enabled: v.enabled }) }).then(() => { dialog.hide(); this.refresh(); }),
			});
			dialog.set_secondary_action(() => dialog.hide()); dialog.set_secondary_action_label(__("Cancel"));
			this.present(dialog);
			this.removeButton(dialog, inbox);
		}

		removeButton(dialog, inbox) {
			const link = $("<a href='#'></a>").text(__("Remove this channel")).addClass("rsa-danger-link");
			link.on("click", (e) => {
				e.preventDefault();
				ask(__("Remove this channel?"), __("Its past conversations stay in Conversations."), __("Remove"), () => post("delete_inbox", { inbox: inbox.name }).then(() => { dialog.hide(); this.refresh(); }));
			});
			const holder = dialog.fields_dict.danger ? dialog.fields_dict.danger.$wrapper : dialog.$body;
			holder.append($("<div class='rsa-u45'></div>").append(link));
		}

		websiteSettings(inbox) {
			const w = inbox.widget || {};
			const dialog = new frappe.ui.Dialog({
				title: __("Website chat: {0}", [inbox.title || inbox.name]),
				size: "large",
				fields: [
					{ fieldtype: "Check", fieldname: "enabled", label: __("The chat is on"), default: inbox.enabled ? 1 : 0 },
					{ fieldtype: "Small Text", fieldname: "allowed_origins", label: __("Websites that may show the chat"), default: w.allowed_origins || "",
						description: __("One address per line, like https://www.example.com. The chat stays off until you add at least one.") },
					{ fieldtype: "Section Break", label: __("How it looks") },
					{ fieldtype: "Data", fieldname: "title", label: __("Chat title"), default: w.title },
					{ fieldtype: "Data", fieldname: "tagline", label: __("Short line under the title"), default: w.tagline },
					{ fieldtype: "Small Text", fieldname: "welcome_text", label: __("Welcome message"), default: w.welcome_text },
					{ fieldtype: "Select", fieldname: "colour", label: __("Colour"), options: COLOURS, default: w.colour || "blue" },
					{ fieldtype: "Select", fieldname: "position", label: __("Side of the page"), options: ["Right", "Left"], default: w.position || "Right" },
					{ fieldtype: "Data", fieldname: "launcher_label", label: __("Words on the chat button (optional)"), default: w.launcher_label },
					{ fieldtype: "Select", fieldname: "locale_default", label: __("Language"), options: [{ value: "en", label: "English" }, { value: "bn", label: "বাংলা" }], default: w.locale_default || "en" },
					{ fieldtype: "Column Break" },
					{ fieldtype: "Section Break", label: __("What visitors are asked") },
					{ fieldtype: "Check", fieldname: "prechat_enabled", label: __("Ask for name and phone first"), default: w.prechat_enabled ? 1 : 0 },
					{ fieldtype: "Select", fieldname: "collect_email_mode", label: __("Email address"), options: [{ value: "Off", label: __("Do not ask") }, { value: "Ask", label: __("Ask, but not required") }, { value: "Required", label: __("Required") }], default: w.collect_email_mode || "Off" },
					{ fieldtype: "Small Text", fieldname: "consent_text", label: __("Privacy note visitors must accept (optional)"), default: w.consent_text },
					{ fieldtype: "Data", fieldname: "consent_link", label: __("Link to your privacy policy (optional)"), default: w.consent_link },
					{ fieldtype: "Check", fieldname: "allow_visitor_attachments", label: __("Let visitors send a file"), default: w.allow_visitor_attachments ? 1 : 0 },
					{ fieldtype: "Section Break", label: __("Check that visitors are people") },
					{ fieldtype: "Select", fieldname: "captcha_mode", label: __("Ask visitors to prove they are a person"),
						options: [{ value: "Off", label: __("Never") }, { value: "On suspicion", label: __("Only when a message looks like spam") }, { value: "Always", label: __("Before every visitor's first message") }],
						default: w.captcha_mode || "Off",
						description: __("Uses Cloudflare Turnstile, which is free. Create a Turnstile widget in your Cloudflare account, then paste its two keys here.") },
					{ fieldtype: "Data", fieldname: "turnstile_site_key", label: __("Turnstile site key"), default: w.turnstile_site_key },
					{ fieldtype: "Password", fieldname: "turnstile_secret", label: __("Turnstile secret key"),
						description: w.captcha_secret_set ? __("A secret key is saved. Leave this empty to keep it, or paste a new one to replace it.") : __("Saved safely and never shown again.") },
					{ fieldtype: "Section Break" },
					{ fieldtype: "Select", fieldname: "offhours_mode", label: __("When nobody is available"), options: ["Show away message", "Collect email", "Hide"], default: w.offhours_mode || "Show away message" },
					{ fieldtype: "Section Break", label: __("Preview and embed code") },
					{ fieldtype: "HTML", fieldname: "preview" },
					{ fieldtype: "HTML", fieldname: "embed" },
					{ fieldtype: "HTML", fieldname: "danger" },
				],
				primary_action_label: __("Save"),
				primary_action: (v) => {
					const widget = { ...v }; delete widget.enabled;
					if (!widget.turnstile_secret) delete widget.turnstile_secret;
					post("save_inbox", { data: JSON.stringify({ name: inbox.name, enabled: v.enabled }) })
						.then(() => post("save_widget_config", { inbox: inbox.name, data: JSON.stringify(widget) }))
						.then(() => { dialog.hide(); this.refresh(); });
				},
			});
			dialog.set_secondary_action(() => dialog.hide()); dialog.set_secondary_action_label(__("Cancel"));
			this.present(dialog);
			const paint = () => {
				const colour = HEX[dialog.get_value("colour")] || HEX.blue;
				const p = dialog.fields_dict.preview.$wrapper.empty();
				const frame = $("<div class='rsa-u70'></div>").appendTo(p);
				$("<div class='rsa-u71'></div>").css("background", colour).append($("<strong></strong>").text(dialog.get_value("title") || __("Chat"))).append($("<div class='rsa-u72'></div>").text(dialog.get_value("tagline") || "")).appendTo(frame);
				$("<div class='rsa-u73'></div>").text(dialog.get_value("welcome_text") || __("Hello! How can we help?")).appendTo(frame);
			};
			["title", "tagline", "welcome_text", "colour"].forEach((f) => { dialog.fields_dict[f].df.onchange = paint; });
			paint();
			const holder = dialog.fields_dict.embed.$wrapper;
			call("embed_snippet", { inbox: inbox.name }).then((r) => {
				holder.empty();
				if (!r || !r.snippet) { holder.append($("<p class='text-muted'></p>").text(__("Save the chat settings first."))); return; }
				holder.append($("<p class='text-muted'></p>").text(__("Paste this line just before the closing </body> tag of your website.")));
				const code = $("<textarea class='form-control' rows='3' readonly></textarea>").val(r.snippet).appendTo(holder);
				$("<button class='btn btn-default btn-sm rsa-u74'></button>").text(__("Copy")).appendTo(holder).on("click", () => { frappe.utils.copy_to_clipboard(code.val()); });
				$("<button class='btn btn-default btn-sm rsa-u75'></button>").text(__("Make a new key")).appendTo(holder).on("click", () => {
					ask(__("Make a new key?"), __("The old embed code will stop working."), __("Make a new key"), () => post("rotate_widget_key", { inbox: inbox.name }).then((n) => { code.val(n.snippet || ""); }));
				});
			});
			this.removeButton(dialog, inbox);
		}

		telegramSettings(inbox) {
			const t = inbox.telegram || {};
			const dialog = new frappe.ui.Dialog({
				title: __("Telegram: {0}", [inbox.title || inbox.name]),
				fields: [
					{ fieldtype: "Check", fieldname: "enabled", label: __("Receive messages on this channel"), default: inbox.enabled ? 1 : 0 },
					{ fieldtype: "HTML", fieldname: "state" },
					{ fieldtype: "Password", fieldname: "token", label: __("Bot token from BotFather"),
						description: __("Open Telegram, chat with @BotFather, make a bot, and paste the token here. It is saved safely and never shown again.") },
					{ fieldtype: "HTML", fieldname: "danger" },
				],
				primary_action_label: __("Save"),
				primary_action: (v) => {
					post("save_inbox", { data: JSON.stringify({ name: inbox.name, enabled: v.enabled }) })
						.then(() => (v.token ? post("connect_telegram", { inbox: inbox.name, token: v.token }) : null))
						.then(() => { dialog.hide(); this.refresh(); });
				},
			});
			dialog.set_secondary_action(() => dialog.hide()); dialog.set_secondary_action_label(__("Cancel"));
			this.present(dialog);
			dialog.fields_dict.state.$wrapper.empty().append($("<p></p>").text(t.connected
				? __("Connected to {0}. Paste a new token to replace it.", [t.bot || __("your bot")]) : __("Not connected yet.")));
			this.removeButton(dialog, inbox);
		}

		apiSettings(inbox) {
			const api = inbox.api || {};
			const dialog = new frappe.ui.Dialog({
				title: __("Your own app (API): {0}", [inbox.title || inbox.name]),
				fields: [
					{ fieldtype: "Check", fieldname: "enabled", label: __("This channel is on"), default: inbox.enabled ? 1 : 0 },
					{ fieldtype: "HTML", fieldname: "key" },
					{ fieldtype: "Data", fieldname: "webhook_url", label: __("Where we send your replies (https address)"), default: api.webhook_url },
					{ fieldtype: "HTML", fieldname: "secret" },
					{ fieldtype: "HTML", fieldname: "danger" },
				],
				primary_action_label: __("Save"),
				primary_action: (v) => {
					post("save_inbox", { data: JSON.stringify({ name: inbox.name, enabled: v.enabled }) })
						.then(() => (v.webhook_url ? post("save_api_webhook", { inbox: inbox.name, url: v.webhook_url }) : null))
						.then((r) => {
							if (r && r.secret) frappe.msgprint({ title: __("Copy this signing secret now"), message: frappe.utils.escape_html(r.secret) + "<br><br>" + __("For your safety it is not shown again.") });
							dialog.hide(); this.refresh();
						});
				},
			});
			dialog.set_secondary_action(() => dialog.hide()); dialog.set_secondary_action_label(__("Cancel"));
			this.present(dialog);
			const holder = dialog.fields_dict.key.$wrapper.empty();
			holder.append($("<p></p>").text(api.key_set ? __("Your key ends with {0}.", [api.key_hint]) : __("No key yet.")));
			$("<button class='btn btn-default btn-sm'></button>").text(api.key_set ? __("Make a new key") : __("Make a key")).appendTo(holder).on("click", () => {
				post(api.key_set ? "rotate_api_key" : "create_api_key", { inbox: inbox.name }).then((r) => {
					frappe.msgprint({ title: __("Copy this key now"), message: "<code>" + frappe.utils.escape_html(r.key) + "</code><br><br>" + frappe.utils.escape_html(r.note || ""), indicator: "orange" });
				});
			});
			this.removeButton(dialog, inbox);
		}
	}

	frappe.pages["conversation-inboxes"].on_page_load = function (wrapper) {
		frappe.require(PAGES_CSS);
		new Screen(wrapper);
	};
})();
