/* Conversation settings: guided pages for the people who run the support desk.
 *
 * One small engine draws every section (a list, then an editor) from a description of its fields, so each section is a few
 * lines of data, not a Desk form. Every value from the server is escaped. The server checks every save and its plain
 * sentence is shown when something is wrong. No Company is ever sent.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const { e, icon, plain } = rc;

	// The server names the day ("Monday"), so the value is the name, not a number.
	// The server sends times like "9:00:00"; a time field needs "09:00".
	const hhmm = (v, dflt) => { const m = /^(\d{1,2}):(\d{2})/.exec(String(v || "")); return m ? m[1].padStart(2, "0") + ":" + m[2] : dflt; };
	const WEEKDAYS = () => ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((d) => [d, __(d)]);
	const EVENTS = () => [["Conversation created", __("A new conversation starts")], ["Conversation updated", __("A conversation changes")], ["Message created", __("A message arrives")],
		["Conversation reopened", __("A conversation is reopened")], ["SLA breached", __("The answer is late")], ["Idle for N hours", __("Nobody has written for a while")]];
	const COND_FIELDS = () => [["channel", __("Channel")], ["inbox", __("Inbox")], ["status", __("Status")], ["priority", __("Priority")], ["label", __("Label")], ["assignee", __("Assigned person")],
		["team", __("Team")], ["message_text", __("Message text")], ["language", __("Language")], ["business_hours", __("Inside working hours (yes or no)")], ["contact_attribute", __("Detail about the person")],
		["first_message", __("It is the person's first message (yes or no)")], ["waiting_minutes", __("Minutes waiting")]];
	const OPERATORS = () => [["equals", __("is")], ["not_equals", __("is not")], ["contains", __("contains")], ["not_contains", __("does not contain")], ["greater_than", __("is more than")]];
	const ACTIONS = () => [["assign_agent", __("Assign to a person")], ["assign_team", __("Assign to a team")], ["add_label", __("Add a label")], ["remove_label", __("Remove a label")],
		["set_priority", __("Set the priority")], ["snooze", __("Snooze")], ["resolve", __("Resolve")], ["send_template_message", __("Send a saved reply")], ["add_private_note", __("Add a private note")],
		["notify_team", __("Tell a team")], ["send_webhook", __("Tell another system")], ["set_attribute", __("Set a detail about the person")], ["mark_pending", __("Wait for the customer")],
		["run_assistant", __("Let the AI assistant answer")]];
	// What one action needs: the parameter name, and where its choices come from.
	const ACTION_PARAM = { assign_agent: ["user", "agents"], assign_team: ["team", "teams"], add_label: ["label", "labels"], remove_label: ["label", "labels"], set_priority: ["priority", "priorities"],
		snooze: ["hours", "number"], send_template_message: ["canned", "canned"], add_private_note: ["text", "text"], notify_team: ["team", "teams"], set_attribute: ["key", "attributes"] };

	const yesNo = () => [["1", __("Yes")], ["0", __("No")]];
	const slug = (t) => ({ type: "text", maxlength: 32, pattern: "[a-z0-9_-]{1,32}", help: t });

	// ---- the sections ---------------------------------------------------------------------------------------------
	// field: { key, label, type: text|textarea|number|check|select|colour|users|rows|time, options, help, req, tab, def }
	function sections() {
		return [
			{ id: "inboxes", icon: "inbox", title: __("Inboxes"), list: "listInboxes", save: "saveInbox", help: __("An inbox is one place where customers reach you, such as your website chat or an email address. Here you choose how its conversations are shared out. To connect a new channel, use “Chat and channels”."),
				empty: __("No inboxes yet. Connect one in “Chat and channels”."), noNew: true,
				title_of: (x) => x.title || x.name, sub: (x) => `${rc.channelLabel(x.channel_type)} · ${x.enabled === 0 ? __("Off") : __("On")}`,
				tabs: [["general", __("General")], ["assign", __("Sharing out")], ["people", __("People")], ["time", __("Working hours and answer time")], ["rating", __("Customer rating")], ["ai", __("AI assistant")], ["files", __("Files")]],
				fields: [
					{ key: "title", label: __("Name"), type: "text", req: 1, tab: "general" },
					{ key: "enabled", label: __("This inbox is on"), type: "check", tab: "general", def: 1 },
					{ key: "language_default", label: __("Usual language"), type: "select", tab: "general", options: [["", __("Not set")], ["en", "English"], ["bn", "বাংলা"]] },
					{ key: "visibility_mode", label: __("Who can see its conversations"), type: "select", tab: "general", options: [["All members", __("Everyone in this inbox")], ["Assigned and team", __("Their own, their team's and unassigned ones")], ["Assigned only", __("Only their own")]], help: __("Managers always see everything.") },
					{ key: "auto_assignment", label: __("Share new conversations out"), type: "select", tab: "assign", options: [["Off", __("No, people take them")], ["Round robin", __("Take turns")], ["Least busy", __("Give to the least busy person")]] },
					{ key: "max_open_per_agent", label: __("Most open conversations per person"), type: "number", tab: "assign", help: __("Leave empty for no limit.") },
					{ key: "default_team", label: __("Default team"), type: "select", tab: "assign", options: "teams", none: __("No team") },
					{ key: "members", label: __("People who work in this inbox"), type: "users", tab: "people" },
					{ key: "business_hours", label: __("Working hours"), type: "select", tab: "time", options: "hours", none: __("Always open") },
					{ key: "sla_policy", label: __("Answer time promise"), type: "select", tab: "time", options: "sla", none: __("None") },
					{ key: "csat_enabled", label: __("Ask customers to rate the help they got"), type: "check", tab: "rating" },
					{ key: "csat_message", label: __("What to say when asking"), type: "textarea", tab: "rating", help: __("A fixed message. It is never written by the AI.") },
					{ key: "assistant_mode", label: __("What the AI assistant may do"), type: "select", tab: "ai", options: [["Off", __("Nothing")], ["Copilot only", __("Only help my team, never write to customers")], ["Draft for approval", __("Write drafts that a person approves")], ["Auto reply", __("Reply by itself")]], help: __("Only an administrator can switch on replies by itself, in the assistant's own settings.") },
					{ key: "away_message", label: __("Message for after hours"), type: "textarea", tab: "ai", help: __("Sent as it is written here when nobody is working.") },
					{ key: "allow_attachments", label: __("Allow files and voice notes"), type: "check", tab: "files", help: __("Files are kept only in your Google Drive.") },
				] },
			{ id: "people", icon: "people", title: __("People"), list: "listAgents", readonly: true, help: __("Everyone who can work in Conversations. Roles are set where you manage your team's access. Each person sets their own Online, Busy or Offline from the menu at the bottom left of the Conversations page."),
				empty: __("Nobody yet."), title_of: (x) => x.full_name || x.user || x.name, sub: (x) => `${x.role ? rolePlain(x.role) + " · " : ""}${statusPlain(x.status)}` },
			{ id: "teams", icon: "team", title: __("Teams"), list: "listTeams", save: "saveTeam", del: "deleteTeam", help: __("A team is a group of people, for example Support or Billing. Conversations can be given to a team."),
				empty: __("No teams yet. Add your first team."), title_of: (x) => x.title || x.name, sub: (x) => __("{0} people", [rc.arr(x.members).length]),
				fields: [{ key: "title", label: __("Team name"), type: "text", req: 1 }, { key: "description", label: __("What the team does"), type: "textarea" },
					{ key: "allow_auto_assign", label: __("Include this team when conversations are shared out"), type: "check", def: 1 }, { key: "members", label: __("People in this team"), type: "users" }] },
			{ id: "labels", icon: "label", title: __("Labels"), list: "listLabels", save: "saveLabel", del: "deleteLabel", help: __("Labels are short tags such as Billing or Urgent. They help you sort and find conversations."),
				empty: __("No labels yet. Add your first label."), title_of: (x) => x.title || x.name, sub: (x) => x.description || "", chip: (x) => rc.labelColour(x.colour),
				fields: [{ key: "title", label: __("Label name"), type: "text", req: 1 }, { key: "colour", label: __("Colour"), type: "colour", def: "blue" }, { key: "description", label: __("What it means"), type: "textarea" },
					{ key: "show_on_sidebar", label: __("Show it in the menu on the left"), type: "check", def: 1 }] },
			{ id: "canned", icon: "reply", title: __("Quick replies"), list: "listCannedResponses", save: "saveCannedResponse", del: "deleteCannedResponse", help: __("Saved answers you can drop into a reply by typing / and a short word. You can use {{contact.name}}, {{agent.name}} and {{conversation.id}}."),
				empty: __("No quick replies yet."), title_of: (x) => x.title || x.short_code, sub: (x) => `/${x.short_code || ""} · ${plain(x.body_text, 60)}`,
				fields: [{ key: "short_code", label: __("Short word"), type: "text", req: 1, attrs: slug(__("Letters, numbers, - and _ only. People type / and this word.")) }, { key: "title", label: __("Name"), type: "text", req: 1 },
					{ key: "body_text", label: __("The reply"), type: "textarea", req: 1 }, { key: "language", label: __("Language"), type: "select", options: [["", __("Any")], ["en", "English"], ["bn", "বাংলা"]] },
					{ key: "scope", label: __("Who can use it"), type: "select", options: [["Company", __("Everyone on the team")], ["Personal", __("Only me")]], def: "Company" }, { key: "inbox", label: __("Only in this inbox"), type: "select", options: "inboxes", none: __("Every inbox") }] },
			{ id: "macros", icon: "list", title: __("Macros"), list: "listMacros", save: "saveMacro", del: "deleteMacro", help: __("A macro does several steps with one click, for example “add the Billing label, assign to Billing, and snooze”."),
				empty: __("No macros yet."), title_of: (x) => x.title || x.name, sub: (x) => __("{0} steps", [rc.arr(x.actions).length]),
				fields: [{ key: "title", label: __("Name"), type: "text", req: 1 }, { key: "visibility", label: __("Who can use it"), type: "select", options: [["Company", __("Everyone on the team")], ["Personal", __("Only me")]], def: "Company" },
					{ key: "actions", label: __("Steps"), type: "rows", rowKind: "actions", add: __("Add a step") }] },
			{ id: "rules", icon: "sparkle", title: __("Automatic rules"), list: "listRules", save: "saveRule", del: "deleteRule", help: __("A rule does something by itself when something happens, for example “when a message mentions a refund, add the Billing label”. Rules can only use the steps listed here."),
				empty: __("No rules yet."), title_of: (x) => x.title || x.name, sub: (x) => `${x.enabled === 0 ? __("Off") : __("On")} · ${labelOf(EVENTS(), x.event)}`,
				fields: [{ key: "title", label: __("Name"), type: "text", req: 1 }, { key: "enabled", label: __("This rule is on"), type: "check", def: 1 },
					{ key: "event", label: __("When"), type: "select", options: EVENTS(), req: 1 }, { key: "inbox", label: __("Only in this inbox"), type: "select", options: "inboxes", none: __("Every inbox") },
					{ key: "match_mode", label: __("The conditions"), type: "select", options: [["All", __("All of them must be true")], ["Any", __("Any one is enough")]], def: "All" },
					{ key: "conditions", label: __("Conditions"), type: "rows", rowKind: "conditions", add: __("Add a condition") }, { key: "actions", label: __("Then do"), type: "rows", rowKind: "actions", add: __("Add a step") }] },
			{ id: "hours", icon: "clock", title: __("Working hours"), list: "listBusinessHours", save: "saveBusinessHours", del: "deleteBusinessHours", help: __("When your team is available. Answer times and the AI assistant's rules can follow these hours."),
				empty: __("No working hours yet."), title_of: (x) => x.title || x.name, sub: (x) => x.time_zone || "",
				fields: [{ key: "title", label: __("Name"), type: "text", req: 1 }, { key: "time_zone", label: __("Time zone"), type: "text", req: 1, def: localZone(), help: __("Pick the place your team works from. It starts with the time zone of this computer."), attrs: { list: "cvs-tz", placeholder: "Asia/Dhaka" } },
					{ key: "days", label: __("Days"), type: "rows", rowKind: "days", add: __("Add a day") }, { key: "holidays_json", label: __("Days off (one date per line, like 2026-12-16)"), type: "textarea" }] },
			{ id: "sla", icon: "unattended", title: __("Answer time"), list: "listSlaPolicies", save: "saveSlaPolicy", del: "deleteSlaPolicy", help: __("The time you promise to answer and to finish. The list shows a timer and turns red when you are late."),
				empty: __("No promises yet."), title_of: (x) => x.title || x.name, sub: (x) => __("First answer in {0} min", [x.first_response_minutes || "-"]),
				fields: [{ key: "title", label: __("Name"), type: "text", req: 1 }, { key: "first_response_minutes", label: __("Answer within (minutes)"), type: "number" }, { key: "resolution_minutes", label: __("Finish within (minutes)"), type: "number" },
					{ key: "only_business_hours", label: __("Count only working hours"), type: "check" }, { key: "applies_to_priority", label: __("Only for this priority"), type: "select", options: rc.PRIORITIES().filter((p) => p[0] !== "None"), none: __("Any priority") },
					{ key: "at_risk_percent", label: __("Warn when this much time has gone (%)"), type: "number", def: 80 }] },
			{ id: "csat", icon: "chart", title: __("Customer rating"), custom: "csat", help: __("After a conversation is resolved you can ask the customer to rate the help. Choose which inboxes do this. The message is fixed text, never written by the AI.") },
			{ id: "attrs", icon: "user", title: __("Details about people"), list: "listAttributes", save: "saveAttribute", del: "deleteAttribute", help: __("Extra details you want to keep about people or conversations, such as a customer number."),
				empty: __("No extra details yet."), title_of: (x) => x.label || x.key, sub: (x) => `${x.applies_to === "Conversation" ? __("Conversation") : __("Person")} · ${x.data_type || ""}`,
				fields: [{ key: "applies_to", label: __("Belongs to"), type: "select", options: [["Contact", __("A person")], ["Conversation", __("A conversation")]], def: "Contact" },
					{ key: "key", label: __("Short name"), type: "text", req: 1, attrs: { maxlength: 32, pattern: "[a-z][a-z0-9_]{0,31}" }, help: __("Small letters, numbers and _ only.") }, { key: "label", label: __("Name people see"), type: "text", req: 1 },
					{ key: "data_type", label: __("Kind of detail"), type: "select", options: [["Text", __("Text")], ["Number", __("Number")], ["Date", __("Date")], ["List", __("Choose from a list")], ["Checkbox", __("Yes or no")]], def: "Text" },
					{ key: "options", label: __("The choices (one per line)"), type: "textarea" }, { key: "show_in_prechat", label: __("Ask for it before a website chat starts"), type: "check" }] },
			{ id: "whatsapp", icon: "inbox", title: __("WhatsApp"), custom: "whatsapp", help: __("Connect your WhatsApp number so customers can write to you there. Your conversations are always kept.") },
			{ id: "notify", icon: "bell", title: __("My alerts"), custom: "notify", help: __("Choose when you want to be told. These choices are only for you.") },
			{ id: "data", icon: "download", title: __("Data and privacy"), custom: "data", help: __("How long conversations are kept, and how to remove a person's data.") },
		];
	}
	const labelOf = (pairs, key) => (pairs.find((p) => p[0] === key) || [0, key])[1];
	const rolePlain = (r) => ({ admin: __("Administrator"), manager: __("Manager"), agent: __("Agent"), viewer: __("Can only read") }[String(r).toLowerCase()] || plain(r, 30));
	const statusPlain = (s) => (s === "Online" ? __("Online") : s === "Busy" ? __("Busy") : __("Offline"));

	// ---- field drawing ------------------------------------------------------------------------------------------------
	function optionsFor(f, refs) {
		const o = f.options;
		if (Array.isArray(o)) return o;
		const src = { teams: refs.teams, labels: refs.labels, hours: refs.hours, sla: refs.sla, inboxes: refs.inboxes, agents: refs.agents, canned: refs.canned, attributes: refs.attributes }[o] || [];
		return src.map((x) => [x.name || x.user, x.full_name || x.title || x.label || x.short_code || x.key || x.name]);
	}
	const attrs = (a) => Object.keys(a || {}).map((k) => ` ${e(k)}="${e(a[k])}"`).join("");

	function fieldHtml(f, v, refs) {
		const id = `cvf-${e(f.key)}`;
		const lab = `<span>${e(f.label)}${f.req ? ' <b aria-hidden="true">*</b>' : ""}</span>`;
		const help = f.help ? `<small class="cv-muted">${e(f.help)}</small>` : "";
		const val = v == null || v === "" ? (f.def != null ? f.def : "") : v;
		if (f.type === "check") return `<label class="cv-check" for="${id}"><input type="checkbox" id="${id}" name="${e(f.key)}"${val && val !== "0" ? " checked" : ""}> ${e(f.label)}</label>${help}`;
		if (f.type === "textarea") return `<label class="cv-field" for="${id}">${lab}<textarea id="${id}" name="${e(f.key)}" rows="3" maxlength="2000"${f.req ? " required" : ""}>${e(val)}</textarea>${help}</label>`;
		if (f.type === "number") return `<label class="cv-field" for="${id}">${lab}<input id="${id}" type="number" min="0" name="${e(f.key)}" value="${e(val)}"${f.req ? " required" : ""}>${help}</label>`;
		if (f.type === "select") {
			const opts = optionsFor(f, refs);
			return `<label class="cv-field" for="${id}">${lab}<select id="${id}" name="${e(f.key)}"${f.req ? " required" : ""}>${f.none != null ? `<option value="">${e(f.none)}</option>` : ""}${opts.map((o) => `<option value="${e(o[0])}"${String(o[0]) === String(val) ? " selected" : ""}>${e(o[1])}</option>`).join("")}</select>${help}</label>`;
		}
		if (f.type === "colour") return `<fieldset class="cv-field"><span>${e(f.label)}</span><div class="cvs-colors">${rc.LABEL_COLOURS.map((c) => `<label><input type="radio" name="${e(f.key)}" value="${c}"${c === val ? " checked" : ""}><span class="cv-dot cv-lab-${c}"></span>${e(colourName(c))}</label>`).join("")}</div></fieldset>`;
		if (f.type === "users") {
			const mine = new Set(rc.arr(val).map((m) => (typeof m === "string" ? m : m.user)));
			const people = (refs.agents || []).map((a) => [a.user || a.name, a.full_name || a.user]);
			return `<fieldset class="cv-field"><span>${e(f.label)}</span>${people.length ? people.map((p) => `<label class="cv-check"><input type="checkbox" name="${e(f.key)}" value="${e(p[0])}"${mine.has(p[0]) ? " checked" : ""}> ${e(plain(p[1], 50))}</label>`).join("") : `<span class="cv-muted">${e(__("No people to choose from yet."))}</span>`}</fieldset>`;
		}
		if (f.type === "rows") return rowsHtml(f, val, refs);
		return `<label class="cv-field" for="${id}">${lab}<input id="${id}" type="text" name="${e(f.key)}" value="${e(val)}"${f.req ? " required" : ""}${attrs(f.attrs)}>${help}</label>`;
	}
	const colourName = (c) => ({ gray: __("Grey"), red: __("Red"), orange: __("Orange"), amber: __("Amber"), green: __("Green"), teal: __("Teal"), blue: __("Blue"), indigo: __("Indigo"), purple: __("Purple"), pink: __("Pink") }[c] || c);

	const sel = (cls, pairs, cur, none, label) => `<select class="${cls}"${label ? ` aria-label="${e(label)}"` : ""}>${none != null ? `<option value="">${e(none)}</option>` : ""}${pairs.map((p) => `<option value="${e(p[0])}"${String(p[0]) === String(cur) ? " selected" : ""}>${e(p[1])}</option>`).join("")}</select>`;

	function paramHtml(action, params, refs) {
		const spec = ACTION_PARAM[action];
		if (!spec) return "";
		const cur = (params || {})[spec[0]];
		const choices = { agents: () => (refs.agents || []).map((a) => [a.user || a.name, a.full_name || a.user]), teams: () => (refs.teams || []).map((t) => [t.name, t.title || t.name]),
			labels: () => (refs.labels || []).map((l) => [l.name, l.title || l.name]), priorities: () => rc.PRIORITIES().filter((p) => p[0] !== "None"), canned: () => (refs.canned || []).map((c) => [c.name, c.title || c.short_code]),
			attributes: () => (refs.attributes || []).map((a) => [a.key, a.label || a.key]) };
		if (spec[1] === "number") return `<input type="number" min="1" class="r-p" value="${e(cur == null ? "" : cur)}" aria-label="${e(__("Hours"))}" placeholder="${e(__("Hours"))}">`;
		if (spec[1] === "text") return `<input type="text" class="r-p" value="${e(cur == null ? "" : cur)}" maxlength="500" aria-label="${e(__("Text"))}" placeholder="${e(__("Text"))}">`;
		const extra = action === "set_attribute" ? `<input type="text" class="r-p2" value="${e((params || {}).value == null ? "" : (params || {}).value)}" maxlength="200" aria-label="${e(__("Value"))}" placeholder="${e(__("Value"))}">` : "";
		return `${sel("r-p", choices[spec[1]](), cur, __("Choose..."), __("Choose a value"))}${extra}`;
	}

	function rowHtml(kind, row, refs) {
		const rm = `<button type="button" class="cv-ibtn" data-rmrow aria-label="${e(__("Remove this row"))}">${icon("trash")}</button>`;
		if (kind === "actions") {
			const params = rc.obj(row.params || row.params_json);
			return `<div class="cvs-row" data-row><select class="r-a" aria-label="${e(__("Step"))}">${ACTIONS().map((a) => `<option value="${a[0]}"${a[0] === row.action ? " selected" : ""}>${e(a[1])}</option>`).join("")}</select><span class="r-pw">${paramHtml(row.action || ACTIONS()[0][0], params, refs)}</span>${rm}</div>`;
		}
		if (kind === "conditions") {
			return `<div class="cvs-row" data-row>${sel("r-f", COND_FIELDS(), row.field, null, __("What to check"))}${sel("r-o", OPERATORS(), row.operator || "equals", null, __("How to compare"))}<input type="text" class="r-v" value="${e(row.value == null ? "" : row.value)}" maxlength="200" aria-label="${e(__("Value"))}">${rm}</div>`;
		}
		const cl = row.closed ? " checked" : "";
		return `<div class="cvs-row" data-row>${sel("r-w", WEEKDAYS(), row.weekday, null, __("Day of the week"))}<input type="time" class="r-open" value="${e(hhmm(row.open_time, "09:00"))}" aria-label="${e(__("Opens"))}"><input type="time" class="r-close" value="${e(hhmm(row.close_time, "17:00"))}" aria-label="${e(__("Closes"))}"><label class="cv-check"><input type="checkbox" class="r-cl"${cl}> ${e(__("Closed"))}</label>${rm}</div>`;
	}
	function rowsHtml(f, val, refs) {
		const rows = rc.arr(typeof val === "string" ? rc.obj(val) : val);
		const list = Array.isArray(val) ? val : rows;
		return `<fieldset class="cv-field" data-rows="${e(f.key)}" data-kind="${e(f.rowKind)}"><span>${e(f.label)}</span><div class="cvs-rows">${list.map((r) => rowHtml(f.rowKind, r, refs)).join("")}</div>
			<button type="button" class="cv-btn" data-addrow="${e(f.key)}">${icon("plus")}${e(f.add)}</button></fieldset>`;
	}

	// Reads a form back into a plain object (the server validates it again).
	function readForm(form, section) {
		const out = {};
		for (const f of section.fields || []) {
			if (f.type === "check") out[f.key] = form.elements[f.key] && form.elements[f.key].checked ? 1 : 0;
			else if (f.type === "users") out[f.key] = Array.from(form.querySelectorAll(`input[name="${f.key}"]:checked`)).map((i) => ({ user: i.value }));
			else if (f.type === "colour") { const c = form.querySelector(`input[name="${f.key}"]:checked`); out[f.key] = c ? c.value : ""; }
			else if (f.type === "rows") out[f.key] = readRows(form.querySelector(`[data-rows="${f.key}"]`), f.rowKind);
			else if (f.type === "number") { const v = form.elements[f.key] && form.elements[f.key].value; out[f.key] = v === "" || v == null ? null : Number(v); }
			else out[f.key] = form.elements[f.key] ? form.elements[f.key].value : "";
		}
		return out;
	}
	function readRows(box, kind) {
		const rows = [];
		if (!box) return rows;
		box.querySelectorAll("[data-row]").forEach((r) => {
			const q = (c) => r.querySelector(c);
			if (kind === "actions") {
				const action = q(".r-a").value, spec = ACTION_PARAM[action], params = {};
				if (spec) { const p = q(".r-p"); params[spec[0]] = p ? (spec[1] === "number" ? Number(p.value || 0) : p.value) : ""; }
				if (action === "set_attribute") params.value = q(".r-p2") ? q(".r-p2").value : "";
				rows.push({ action, params }); // the server reads `params` (an object); it makes params_json itself
			} else if (kind === "conditions") rows.push({ field: q(".r-f").value, operator: q(".r-o").value, value: q(".r-v").value });
			else rows.push({ weekday: q(".r-w").value, open_time: q(".r-open").value, close_time: q(".r-close").value, closed: q(".r-cl").checked ? 1 : 0 });
		});
		return rows;
	}

	// ---- the page --------------------------------------------------------------------------------------------------------
	class ConvSettings {
		constructor(page, $mount) {
			this.page = page;
			this.id = "inboxes";
			this.state = { items: [], loading: false, error: "", editing: null, tab: "", saving: false };
			this.refs = { agents: [], teams: [], labels: [], hours: [], sla: [], inboxes: [], canned: [], attributes: [] };
			this.$root = $(`<div class="cvs"></div>`).appendTo($mount);
			this.bind();
		}
		get sec() { return sections().find((s) => s.id === this.id) || sections()[0]; }
		show(id) {
			if (id && sections().some((s) => s.id === id)) this.id = id;
			else if (id && id !== this.id && !this.warned) {
				this.warned = true;
				// An address that names no settings page: say so, and put the real section in the address.
				frappe.show_alert({ message: __("That settings page does not exist. Showing “{0}”.", [(sections().find((s) => s.id === this.id) || {}).title || this.id]), indicator: "orange" }, 6);
				setTimeout(() => { this.warned = false; frappe.set_route("conversation-settings", this.id); }, 0);
			}
			this.state = { items: [], loading: true, error: "", editing: null, tab: "", saving: false }; this.draw(); this.load();
		}

		load() {
			const s = this.sec;
			const soft = (key, set) => rc.api.call(key).then((d) => { set(rc.arr(d, "rows", "items", "agents", "teams", "labels")); }, () => {});
			const refs = Promise.all([soft("listAgents", (r) => { this.refs.agents = r; }), soft("listTeams", (r) => { this.refs.teams = r; }), soft("listLabels", (r) => { this.refs.labels = r; }),
				soft("listBusinessHours", (r) => { this.refs.hours = r; }), soft("listSlaPolicies", (r) => { this.refs.sla = r; }), soft("listInboxes", (r) => { this.refs.inboxes = r; }),
				soft("listCannedResponses", (r) => { this.refs.canned = r; }), soft("listAttributes", (r) => { this.refs.attributes = r; })]);
			if (s.custom) { this.state.loading = false; return refs.then(() => this.draw()); }
			const id = this.id;
			return refs.then(() => rc.api.call(s.list)).then((d) => { if (id !== this.id) return; this.state.items = rc.arr(d, "rows", "items", "agents", "teams", "labels", "inboxes"); this.state.loading = false; this.draw(); },
				(err) => { if (id !== this.id) return; this.state.loading = false; this.state.error = err.message; this.draw(); });
		}

		draw() {
			const nav = sections().map((s) => `<li><button type="button" data-sec="${s.id}" class="${s.id === this.id ? "on" : ""}"${s.id === this.id ? ' aria-current="page"' : ""}>${icon(s.icon)}<span>${e(s.title)}</span></button></li>`).join("");
			this.$root.html(`<h2 data-focus tabindex="-1">${e(__("Conversation settings"))}</h2>
				<p class="cvs-lead">${e(__("Set up how your team shares out and answers conversations."))}</p>
				<div class="cvs-grid"><ul class="cvs-nav" aria-label="${e(__("Settings sections"))}">${nav}
					<li><button type="button" data-go="support-assistant">${icon("sparkle")}<span>${e(__("AI assistant"))}</span>${icon("chev-right")}</button></li>
					<li><button type="button" data-go="conversation-inboxes">${icon("ch-web")}<span>${e(__("Chat and channels"))}</span>${icon("chev-right")}</button></li></ul>
				<section class="cvs-main" aria-labelledby="cvs-h"><h3 id="cvs-h">${e(this.sec.title)}</h3><p class="cvs-help">${e(this.sec.help)}</p><div data-role="body"></div></section></div>
				<datalist id="cvs-tz">${tzList().map((z) => `<option value="${e(z)}">`).join("")}</datalist>`);
			this.drawBody();
		}
		$body() { return this.$root.find('[data-role="body"]'); }
		drawBody() {
			const s = this.sec, st = this.state, $b = this.$body();
			if (st.loading) return $b.html(`<div class="cvs-state" role="status">${e(__("Loading"))}</div>`);
			if (st.error) return $b.html(`<div class="cvs-state cv-state-bad" role="alert"><p>${e(st.error)}</p><button type="button" class="cv-btn" data-act="reload">${e(__("Try again"))}</button></div>`);
			if (s.custom) return this["body_" + s.custom]($b);
			if (st.editing) return $b.html(this.editorHtml(s, st.editing));
			const canAdd = !s.readonly && !s.noNew;
			$b.html(`<div class="cvs-bar"><span class="cv-muted" role="status">${e(__("{0} in the list", [st.items.length]))}</span>${canAdd && st.items.length ? `<button type="button" class="cv-btn cv-btn-primary" data-act="new">${icon("plus")}${e(__("Add"))}</button>` : ""}</div>${
				st.items.length ? `<ul class="cvs-list" aria-label="${e(s.title)}">${st.items.map((x, i) => `<li class="cvs-item"><div class="cvs-t"><b>${e(plain(s.title_of(x), 70))}</b>${s.chip ? ` <span class="cv-chip cv-lab-${e(s.chip(x))}">${e(colourName(s.chip(x)))}</span>` : ""}<small>${e(plain(s.sub(x), 120))}</small></div>${
					s.readonly ? "" : `<button type="button" class="cv-btn" data-act="edit" data-i="${i}" aria-label="${e(__("Edit {0}", [plain(s.title_of(x), 70)]))}">${icon("edit")}${e(__("Edit"))}</button>`}${s.del ? `<button type="button" class="cv-btn cv-btn-danger" data-act="delete" data-i="${i}" aria-label="${e(__("Delete {0}", [plain(s.title_of(x), 70)]))}">${icon("trash")}${e(__("Delete"))}</button>` : ""}</li>`).join("")}</ul>`
					: `<div class="cvs-state" role="status"><p>${e(s.empty)}</p>${canAdd ? `<button type="button" class="cv-btn cv-btn-primary" data-act="new">${e(__("Add"))}</button>` : ""}</div>`}`);
		}

		editorHtml(s, item) {
			const tabs = s.tabs || null;
			const cur = this.state.tab || (tabs ? tabs[0][0] : "");
			const fields = (s.fields || []).filter((f) => !tabs || f.tab === cur);
			return `<form class="cvs-form" data-role="form" novalidate>
				<h3>${e(item.name ? __("Edit") : __("Add"))}</h3>
				${tabs ? `<div class="cvs-tabs" role="tablist">${tabs.map((t) => `<button type="button" role="tab" class="cv-tab${t[0] === cur ? " on" : ""}" data-etab="${t[0]}" aria-selected="${t[0] === cur}">${e(t[1])}</button>`).join("")}</div>` : ""}
				${fields.map((f) => fieldHtml(f, item[f.key], this.refs)).join("")}
				<p class="cv-err" data-role="err" role="alert" hidden></p>
				<div class="cv-form-actions"><button type="button" class="cv-btn" data-act="cancel">${e(__("Cancel"))}</button><button type="submit" class="cv-btn cv-btn-primary">${e(__("Save"))}</button></div></form>`;
		}

		// ---- the sections that are not lists ----
		body_csat($b) {
			const rows = this.refs.inboxes;
			$b.html(rows.length ? `<ul class="cvs-list">${rows.map((x, i) => `<li class="cvs-item"><div class="cvs-t"><b>${e(plain(x.title || x.name, 60))}</b><small>${e(x.csat_enabled ? __("Asks for a rating") : __("Does not ask"))}</small></div>
				<button type="button" class="cv-btn" data-act="csat-edit" data-i="${i}">${icon("edit")}${e(__("Change"))}</button></li>`).join("")}</ul>` : `<div class="cvs-state" role="status"><p>${e(__("No inboxes yet. Connect one in “Chat and channels”."))}</p></div>`);
		}
		body_notify($b) {
			const p = this.prefs;
			if (!p) { rc.api.call("getNotificationPrefs").then((d) => { this.prefs = d || {}; this.drawBody(); }, (err) => { this.state.error = err.message; this.drawBody(); }); return $b.html(`<div class="cvs-state" role="status">${e(__("Loading"))}</div>`); }
			const on = (k) => (p[k] === undefined ? k !== "email_digest" : !!p[k] && p[k] !== "0");
			const c = (k, t) => `<label class="cv-check"><input type="checkbox" name="${k}"${on(k) ? " checked" : ""}> ${e(t)}</label>`;
			$b.html(`<form class="cvs-form" data-role="notify">${c("on_assigned", __("A conversation is given to me"))}${c("on_mention", __("A teammate mentions me in a note"))}${c("on_new_in_my_inbox", __("A new conversation arrives in my inbox"))}${c("on_sla_risk", __("Answer time is running out"))}${c("email_digest", __("Send me a daily summary by email"))}
				<p class="cv-err" data-role="err" role="alert" hidden></p><div class="cv-form-actions"><button type="submit" class="cv-btn cv-btn-primary">${e(__("Save"))}</button></div></form>`);
		}
		body_whatsapp($b) {
			const w = this.wa;
			if (!w) {
				rc.api.call("getWhatsapp").then((d) => { this.wa = d || {}; this.drawBody(); }, (err) => { this.state.error = err.message; this.drawBody(); });
				return $b.html(`<div class="cvs-state" role="status">${e(__("Loading"))}</div>`);
			}
			const tone = ["on", "warn", "off"].includes(w.tone) ? w.tone : "off";
			const again = w.state === "token_expired" || w.state === "disconnected";
			const rows = [[__("Number"), w.number], [__("Name"), w.name], [__("Connected on"), w.connected_on]].filter((r) => r[1])
				.map((r) => `<li><b>${e(r[0])}:</b> ${e(plain(r[1], 80))}</li>`).join("");
			$b.html(`<section class="cvs-wa" aria-label="${e(__("WhatsApp"))}">
				<p class="cvs-wa-state"><span class="cvs-pill cvs-${tone}" role="status">${e(plain(w.text, 200))}</span></p>
				${rows ? `<ul class="cv-plain">${rows}</ul>` : ""}
				${w.problem ? `<p class="cv-err" role="alert">${e(plain(w.problem, 300))}</p>` : ""}
				${w.can_connect ? `<p class="cv-muted">${e(__("Meta charges you directly: add your own payment method in WhatsApp Manager (we cannot pay for it)."))}</p>` : ""}
				<p class="cv-err" data-role="err" role="alert" hidden></p>
				<div class="cv-form-actions">
					${w.can_connect ? `<button type="button" class="cv-btn cv-btn-primary" data-go="sales-channels">${e(again ? __("Reconnect") : __("Connect WhatsApp"))}</button>` : ""}
					${w.state === "connected" || w.state === "waiting_for_meta" ? `<button type="button" class="cv-btn" data-act="wa-check">${e(__("Check the connection"))}</button>` : ""}
					${w.can_disconnect ? `<button type="button" class="cv-btn" data-act="wa-disconnect">${e(__("Disconnect"))}</button>` : ""}
				</div></section>`);
		}
		waCall(key) {
			rc.api.call(key).then((d) => { this.wa = d || {}; this.drawBody(); },
				(err) => this.$root.find('[data-role="err"]').text(err.message).prop("hidden", false));
		}
		body_data($b) {
			const d = this.privacy;
			if (!d) { rc.api.call("getPrivacy").then((x) => { this.privacy = x || {}; this.drawBody(); }, (err) => { this.state.error = err.message; this.drawBody(); }); return $b.html(`<div class="cvs-state" role="status">${e(__("Loading…"))}</div>`); }
			const pv = d.preview || {};
			const months = d.retention_months == null ? 24 : d.retention_months;
			$b.html(`<form class="cvs-form" data-role="privacy"><h3>${e(__("How long things are kept"))}</h3>
				<label class="cv-field"><span>${e(__("Keep resolved conversations for (months)"))}</span><input type="number" min="0" max="120" name="retention_months" value="${e(months)}"><small class="cv-muted">${e(__("0 keeps everything. After this time a resolved conversation is hidden, and 14 days later it is removed for good."))}</small></label>
				<p class="cv-muted">${e(__("Website visitors who never wrote: 90 days. AI answer records: 12 months. Customer ratings: 24 months."))}</p>
				<h3>${e(__("What the next clean-up would do"))}</h3>
				<ul class="cv-plain"><li>${e(__("{0} conversations would be hidden", [pv.to_hide || 0]))}</li><li>${e(__("{0} conversations would be removed for good", [pv.to_delete || 0]))}</li><li>${e(__("{0} AI answer records would be removed", [pv.ai_answers || 0]))}</li><li>${e(__("{0} customer ratings would be removed", [pv.surveys || 0]))}</li></ul>
				<p class="cv-err" data-role="err" role="alert" hidden></p><div class="cv-form-actions"><button type="submit" class="cv-btn cv-btn-primary">${e(__("Save"))}</button></div>
				<h3>${e(__("Remove or download a person's data"))}</h3><p>${e(__("Open the conversation, then in the details on the right choose Download their data or Delete."))}</p>
				<button type="button" class="cv-btn" data-go="sales-inbox">${e(__("Go to Conversations"))}</button></form>`);
		}
		savePrivacy(form) {
			rc.api.call("savePrivacy", { retention_months: form.elements.retention_months.value }).then((d) => { this.privacy = d; frappe.show_alert({ message: __("Saved"), indicator: "green" }, 3); this.drawBody(); },
				(err) => $(form).find('[data-role="err"]').text(err.message).prop("hidden", false));
		}

		// ---- events ----
		bind() {
			const r = this.$root;
			r.on("click", "[data-sec]", (ev) => frappe.set_route("conversation-settings", ev.currentTarget.dataset.sec));
			r.on("click", "[data-go]", (ev) => frappe.set_route(ev.currentTarget.dataset.go));
			r.on("click", "[data-etab]", (ev) => { this.keepForm(); this.state.tab = ev.currentTarget.dataset.etab; this.drawBody(); });
			r.on("click", "[data-act]", (ev) => this.onAct(ev.currentTarget.dataset.act, ev.currentTarget));
			r.on("click", "[data-addrow]", (ev) => this.addRow(ev.currentTarget.dataset.addrow, ev.currentTarget));
			r.on("click", "[data-rmrow]", (ev) => $(ev.currentTarget).closest("[data-row]").remove());
			r.on("change", ".r-a", (ev) => { const $row = $(ev.currentTarget).closest("[data-row]"); $row.find(".r-pw").html(paramHtml(ev.currentTarget.value, {}, this.refs)); });
			r.on("submit", '[data-role="form"]', (ev) => { ev.preventDefault(); this.save(ev.currentTarget); });
			r.on("submit", '[data-role="notify"]', (ev) => { ev.preventDefault(); this.saveNotify(ev.currentTarget); });
			r.on("submit", '[data-role="privacy"]', (ev) => { ev.preventDefault(); this.savePrivacy(ev.currentTarget); });
		}
		// Keep what was typed when switching tabs inside one editor.
		keepForm() {
			const form = this.$root.find('[data-role="form"]')[0];
			if (!form || !this.state.editing) return;
			const s = this.sec, tabs = s.tabs, cur = this.state.tab || (tabs ? tabs[0][0] : "");
			const part = Object.assign({}, s, { fields: (s.fields || []).filter((f) => !tabs || f.tab === cur) });
			Object.assign(this.state.editing, readForm(form, part));
		}
		addRow(key, btn) {
			const s = this.sec, f = (s.fields || []).find((x) => x.key === key);
			const html = rowHtml(f.rowKind, {}, this.refs);
			$(btn).closest("[data-rows]").find(".cvs-rows").append(html);
		}
		onAct(act, el) {
			const s = this.sec, st = this.state, item = st.items[Number(el.dataset.i)];
			if (act === "reload") { this.wa = null; return this.show(this.id); }
			if (act === "wa-check") return this.waCall("waCheck");
			if (act === "wa-disconnect") return rsa_ui.confirm(__("Disconnect WhatsApp?"), __("Your conversations are kept."), __("Disconnect"), () => this.waCall("waDisconnect"));
			if (act === "new") { st.editing = {}; st.tab = ""; return this.drawBody(); }
			if (act === "edit") {
				st.editing = Object.assign({}, item); st.tab = "";
				if (s.id === "hours") { const h = rc.obj(item.holidays_json); st.editing.holidays_json = Array.isArray(h) ? h.join("\n") : (Array.isArray(rc.arr(item.holidays_json)) && typeof item.holidays_json === "string" && !item.holidays_json.trim().startsWith("[") ? item.holidays_json : ""); }
				return this.drawBody();
			}
			if (act === "cancel") { st.editing = null; return this.drawBody(); }
			if (act === "csat-edit") return this.csatEdit(this.refs.inboxes[Number(el.dataset.i)]);
			if (act === "delete") {
				return rsa_ui.confirm(__("Delete this?"), __("“{0}” will be removed. This cannot be undone.", [plain(s.title_of(item), 60)]), __("Delete"), () => {
					rc.api.call(s.del, { id: item.name }).then(() => { frappe.show_alert({ message: __("Deleted"), indicator: "green" }, 3); this.load(); }, (err) => frappe.show_alert({ message: e(err.message), indicator: "red" }, 6));
				});
			}
			return null;
		}
		save(form) {
			if (this.state.saving) return; // a second click or Enter while saving must not save twice
			const s = this.sec, tabs = s.tabs;
			this.keepForm();
			const data = Object.assign({}, this.state.editing);
			if (tabs) { for (const f of s.fields) if (!(f.key in data)) data[f.key] = f.type === "check" ? 0 : ""; } else Object.assign(data, readForm(form, s));
			const $err = this.$root.find('[data-role="err"]');
			const missing = (s.fields || []).find((f) => f.req && (data[f.key] == null || data[f.key] === ""));
			if (missing) { if (tabs && missing.tab !== (this.state.tab || tabs[0][0])) { this.state.tab = missing.tab; this.drawBody(); this.$root.find('[data-role="err"]').text(__("Please fill in “{0}”.", [missing.label])).prop("hidden", false); return; } $err.text(__("Please fill in “{0}”.", [missing.label])).prop("hidden", false); return; }
			if (this.state.editing.name) data.name = this.state.editing.name;
			if (s.id === "hours") { data.holidays = String(data.holidays_json || "").split(/\s+/).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d)); delete data.holidays_json; }
			this.state.saving = true;
			const $sub = $(form).find('button[type="submit"]').prop("disabled", true);
			rc.api.call(s.save, this.state.editing.name ? { data, id: this.state.editing.name } : { data }).then(() => { this.state.saving = false; this.state.editing = null; frappe.show_alert({ message: __("Saved"), indicator: "green" }, 3); this.load(); },
				(err) => { this.state.saving = false; $sub.prop("disabled", false); this.$root.find('[data-role="err"]').text(err.message).prop("hidden", false); });
		}
		saveNotify(form) {
			const data = {};
			for (const k of ["on_assigned", "on_mention", "on_new_in_my_inbox", "on_sla_risk", "email_digest"]) data[k] = form.elements[k].checked ? 1 : 0;
			rc.api.call("saveNotificationPrefs", { data }).then(() => { this.prefs = Object.assign({}, data); frappe.show_alert({ message: __("Saved"), indicator: "green" }, 3); }, (err) => $(form).find('[data-role="err"]').text(err.message).prop("hidden", false));
		}
		csatEdit(inbox) {
			const dlg = new frappe.ui.Dialog({
				title: plain(inbox.title || inbox.name, 60),
				fields: [{ fieldtype: "Check", fieldname: "csat_enabled", label: __("Ask customers to rate the help they got"), default: inbox.csat_enabled ? 1 : 0 },
					{ fieldtype: "Small Text", fieldname: "csat_message", label: __("What to say when asking"), default: inbox.csat_message || "", description: __("A fixed message. It is never written by the AI.") }],
				primary_action_label: __("Save"),
				primary_action: (v) => { dlg.hide(); rc.api.call("saveInbox", { data: { name: inbox.name, csat_enabled: v.csat_enabled ? 1 : 0, csat_message: v.csat_message || "" } }).then(() => { frappe.show_alert({ message: __("Saved"), indicator: "green" }, 3); this.load(); }, (err) => frappe.show_alert({ message: e(err.message), indicator: "red" }, 6)); },
			});
			dlg.set_secondary_action(() => dlg.hide()); dlg.set_secondary_action_label(__("Cancel"));
			dlg.show();
		}
	}
	function localZone() { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Dhaka"; } catch (err) { return "Asia/Dhaka"; } }
	function tzList() { try { return typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone").slice(0, 600) : ["Asia/Dhaka", "UTC"]; } catch (err) { return ["Asia/Dhaka", "UTC"]; } }

	rc.settings = { sections, ConvSettings, readForm, fieldHtml, rowHtml, ACTIONS, OPERATORS, COND_FIELDS, EVENTS, ACTION_PARAM };
	rc.ConvSettings = ConvSettings;
	if (typeof module === "object" && module.exports) module.exports = rc.settings;
})();
