/* Conversations: the right pane. Contact card and six folding sections, plus the Copilot tab.
 * Pure HTML builders; every server value is escaped. The controller (conv_app.js) wires the buttons and fields.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const { e, icon, avatar, plain, relTime, safeUrl } = rc;

	const SOCIAL = { linkedin: "LinkedIn", facebook: "Facebook", twitter: "X", x: "X", instagram: "Instagram", website: null, github: "GitHub" };

	function copyRow(label, value, kind) {
		if (!value) return "";
		return `<div class="cv-copyrow"><span class="cv-muted">${e(label)}</span><span class="cv-copyv">${e(plain(value, 120))}</span>
			<button type="button" class="cv-ibtn" data-copy="${e(plain(value, 200))}" aria-label="${e(__("Copy {0}", [label]))}" title="${e(__("Copy"))}">${icon("copy")}</button></div>`;
	}

	function cardHtml(panel, perm) {
		const p = panel || {};
		const social = Object.keys(p.social || {}).map((k) => {
			const url = safeUrl((p.social || {})[k]);
			return url ? `<a class="cv-soc" href="${e(url)}" target="_blank" rel="noopener noreferrer nofollow">${e(SOCIAL[String(k).toLowerCase()] || (() => { try { return new URL(url).hostname; } catch (err) { return k; } })())}</a>` : "";
		}).join("");
		const consent = p.consent_state === "Withdrawn" ? `<span class="cv-chip cv-st-bad">${e(__("Asked us not to contact them"))}</span>`
			: p.consent_state === "Given" ? `<span class="cv-chip cv-st-ok">${e(__("Agreed to be contacted"))}</span>` : "";
		return `<section class="cv-contact">
			${avatar(p.name || "?", "l")}
			<h3>${e(plain(p.name, 80)) || e(__("Visitor"))}</h3>
			${p.bio ? `<p class="cv-muted">${e(plain(p.bio, 160))}</p>` : ""}
			<div class="cv-badges">${consent}${p.blocked ? `<span class="cv-chip cv-st-bad">${e(__("Blocked"))}</span>` : ""}</div>
			${copyRow(__("Email"), p.email)}${copyRow(__("Phone"), p.phone)}
			${p.company_name ? `<div class="cv-copyrow"><span class="cv-muted">${e(__("Business"))}</span><span class="cv-copyv">${e(plain(p.company_name, 80))}</span></div>` : ""}
			${p.location ? `<div class="cv-copyrow"><span class="cv-muted">${e(__("Place"))}</span><span class="cv-copyv">${e(plain(p.location, 80))}</span></div>` : ""}
			${social ? `<div class="cv-socs">${social}</div>` : ""}
			<div class="cv-cactions">
				<button type="button" class="cv-btn" data-act="c-start">${icon("compose")}${e(__("Start a conversation"))}</button>
				<button type="button" class="cv-btn" data-act="c-edit">${icon("edit")}${e(__("Edit"))}</button>
				${perm.manager ? `<button type="button" class="cv-btn" data-act="c-merge">${icon("merge")}${e(__("Merge"))}</button>
				${p.consent_state === "Withdrawn" ? "" : `<button type="button" class="cv-btn" data-act="c-stop">${icon("lock")}${e(__("They asked us to stop"))}</button>`}
				<button type="button" class="cv-btn" data-act="c-export">${icon("download")}${e(__("Download their data"))}</button>
				<button type="button" class="cv-btn" data-act="c-block">${icon("lock")}${e(p.blocked ? __("Unblock") : __("Block"))}</button>
				<button type="button" class="cv-btn cv-btn-danger" data-act="c-delete">${icon("trash")}${e(__("Delete"))}</button>` : ""}
			</div></section>`;
	}

	function section(id, title, body, ui) {
		const open = ui.open[id] !== false;
		return `<section class="cv-fold${open ? " open" : ""}" data-sec="${id}"><h4><button type="button" class="cv-fold-h" data-fold="${id}" aria-expanded="${open}" aria-controls="cv-sec-${id}">${icon(open ? "chev-down" : "chev-right")}<span>${e(title)}</span></button></h4>
			<div class="cv-fold-b" id="cv-sec-${id}"${open ? "" : " hidden"}>${body}</div></section>`;
	}

	const opts = (pairs, cur, none) => `${none != null ? `<option value="">${e(none)}</option>` : ""}${pairs.map((p) => `<option value="${e(p[0])}"${String(p[0]) === String(cur == null ? "" : cur) ? " selected" : ""}>${e(p[1])}</option>`).join("")}`;

	function actionsBody(conv, model, perm) {
		const dis = perm.assign ? "" : " disabled";
		const labels = rc.list.labelMap(model);
		const mine = (conv.labels || []).map((n) => `<span class="cv-chip cv-lab-${e(rc.labelColour((labels[n] || {}).colour))}">${e(plain((labels[n] || {}).title || n, 24))}${
			perm.label ? `<button type="button" data-rmlabel="${e(n)}" aria-label="${e(__("Remove this label"))}">${icon("close")}</button>` : ""}</span>`).join("");
		const free = (model.labels || []).filter((l) => !(conv.labels || []).includes(l.name));
		return `<label class="cv-field"><span>${e(__("Assigned to"))}</span><select data-f="assignee"${dis}>${opts((model.agents || []).map((a) => [a.user || a.name, a.full_name || a.user]), conv.assigned_to, __("Not assigned"))}</select></label>
			<label class="cv-field"><span>${e(__("Team"))}</span><select data-f="team"${dis}>${opts((model.teams || []).map((t) => [t.name, t.title || t.name]), conv.team, __("No team"))}</select></label>
			<label class="cv-field"><span>${e(__("Priority"))}</span><select data-f="priority"${perm.priority ? "" : " disabled"}>${opts(rc.PRIORITIES(), conv.priority || "None")}</select></label>
			<div class="cv-field"><span>${e(__("Labels"))}</span><div class="cv-chips-in">${mine || `<span class="cv-muted">${e(__("No labels"))}</span>`}</div>
				${perm.label && free.length ? `<select data-f="addlabel" aria-label="${e(__("Add a label"))}">${opts(free.map((l) => [l.name, l.title || l.name]), "", __("Add a label..."))}</select>` : ""}</div>`;
	}

	function macrosBody(macros) {
		if (!macros || !macros.length) return `<p class="cv-muted">${e(__("No macros yet. A manager can add them in the settings."))}</p>`;
		return `<ul class="cv-plain">${macros.map((m) => `<li><button type="button" class="cv-linkbtn" data-macro="${e(m.name)}">${icon("list")}${e(plain(m.title, 50))}</button></li>`).join("")}</ul>`;
	}

	function participantsBody(conv, panel, model) {
		const people = rc.arr(conv.participants || (panel && panel.participants));
		const list = people.length ? people : (conv.assigned_to ? [{ user: conv.assigned_to }] : []);
		if (!list.length) return `<p class="cv-muted">${e(__("Nobody has joined yet."))}</p>`;
		return `<ul class="cv-people">${list.map((u) => { const n = u.name || u.full_name || rc.list.agentName(model, u.user); return `<li>${avatar(n, "s")}<span>${e(plain(n, 40))}</span></li>`; }).join("")}</ul>`;
	}

	function attributesBody(panel, ui, perm) {
		const defs = rc.arr(panel && panel.attribute_defs);
		const vals = (panel && panel.attributes) || {};
		if (!defs.length) return `<p class="cv-muted">${e(__("No extra details are set up for contacts."))}</p>`;
		if (ui.editAttrs) {
			return `<form data-role="attr-form">${defs.map((d) => {
				const v = vals[d.key] == null ? "" : vals[d.key];
				const id = `cv-attr-${e(d.key)}`;
				let input;
				if (d.data_type === "Checkbox") input = `<input id="${id}" type="checkbox" name="${e(d.key)}"${v && v !== "0" ? " checked" : ""}>`;
				else if (d.data_type === "List") input = `<select id="${id}" name="${e(d.key)}">${opts(String(d.options || "").split("\n").map((s) => s.trim()).filter(Boolean).map((s) => [s, s]), v, "")}</select>`;
				else input = `<input id="${id}" name="${e(d.key)}" type="${d.data_type === "Number" ? "number" : d.data_type === "Date" ? "date" : "text"}" value="${e(v)}" maxlength="200">`;
				return `<label class="cv-field" for="${id}"><span>${e(plain(d.label || d.key, 40))}</span>${input}</label>`;
			}).join("")}<div class="cv-form-actions"><button type="button" class="cv-btn" data-act="attr-cancel">${e(__("Cancel"))}</button><button type="submit" class="cv-btn cv-btn-primary">${e(__("Save"))}</button></div></form>`;
		}
		return `<dl class="cv-kvs">${defs.map((d) => `<div class="cv-kv"><dt>${e(plain(d.label || d.key, 40))}</dt><dd>${vals[d.key] == null || vals[d.key] === "" ? `<span class="cv-muted">${e(__("Not set"))}</span>` : e(plain(vals[d.key], 120))}</dd></div>`).join("")}</dl>${
			perm.edit ? `<button type="button" class="cv-linkbtn" data-act="attr-edit">${e(__("Edit details"))}</button>` : ""}`;
	}

	function infoBody(conv, model) {
		const rows = [
			[__("Conversation number"), conv.display_id != null ? `#${conv.display_id}` : ""],
			[__("Channel"), rc.channelLabel(conv.channel)],
			[__("Inbox"), conv.inbox_title || (rc.list.inboxMap(model)[conv.inbox] || {}).title || ""],
			[__("Started"), conv.created_at || conv.creation ? relTime(conv.created_at || conv.creation) : ""],
			[__("First reply"), conv.first_reply_at ? relTime(conv.first_reply_at) : ""],
			[__("Waiting since"), conv.waiting_since ? relTime(conv.waiting_since) : ""],
			[__("Language"), conv.language || ""],
			[__("AI helper"), conv.ai_mode || ""],
			[__("Page"), conv.page_url || ""],
		].filter((r) => r[1]);
		return `<dl class="cv-kvs">${rows.map((r) => `<div class="cv-kv"><dt>${e(r[0])}</dt><dd>${e(plain(r[1], 120))}</dd></div>`).join("")}</dl>`;
	}

	function previousBody(panel, current) {
		const prev = rc.arr(panel && panel.previous).filter((x) => x.name !== current).slice(0, 10);
		if (!prev.length) return `<p class="cv-muted">${e(__("This is their first conversation."))}</p>`;
		return `<ul class="cv-prev">${prev.map((x) => `<li><button type="button" class="cv-prevbtn" data-open="${e(x.name)}"><b>#${e(x.display_id)}</b> <span class="cv-chip cv-st-${e(String(x.status || "").toLowerCase())}">${e(rc.statusLabel(x.status))}</span><small>${e(relTime(x.last_activity_at))}</small><span class="cv-prevt">${e(plain(x.preview, 80))}</span></button></li>`).join("")}</ul>`;
	}

	// Recent sales orders of this customer: a link, date, status, delivery and total. No addresses are ever shown.
	function money(total, cur) {
		const n = Number(total); if (!isFinite(n)) return "";
		try { return new Intl.NumberFormat(undefined, { style: "currency", currency: String(cur || "BDT") }).format(n); } catch (err) { return `${cur ? cur + " " : ""}${n.toLocaleString()}`; }
	}
	function ordersBody(o) {
		if (!o || o.state === "loading") return `<p class="cv-muted" role="status">${e(__("Loading"))}</p>`;
		if (o.state === "error" || o.state === "denied" || o.state === "empty" || !(o.rows || []).length) {
			return `<p class="cv-muted" role="status">${e(plain(o && o.message, 200) || (o && o.state === "denied" ? __("You do not have access to orders.") : o && o.state === "error" ? __("Orders could not be loaded right now.") : __("No orders found for this customer.")))}</p>`;
		}
		return `<ul class="cv-orders" aria-label="${e(__("Orders"))}">${o.rows.slice(0, 10).map((r) => {
			const d = r.date && window.frappe && frappe.datetime && frappe.datetime.str_to_user ? frappe.datetime.str_to_user(r.date) : (r.date || "");
			const pct = r.delivered_percent != null && r.delivered_percent !== "" ? `${Math.round(Number(r.delivered_percent) || 0)}%` : "";
			return `<li><a class="cv-order" href="/desk/sales-order/${encodeURIComponent(r.order)}" target="_blank" rel="noopener noreferrer"><b>${e(plain(r.order, 40))}</b><span class="cv-order-t">${e(money(r.total, r.currency))}</span>
				<span class="cv-order-m">${e(plain(d, 30))}${r.status ? ` · ${e(plain(r.status, 30))}` : ""}${r.delivery ? ` · ${e(plain(r.delivery, 30))}` : ""}${pct ? ` · ${e(__("Delivered {0}", [pct]))}` : ""}</span></a></li>`;
		}).join("")}</ul>`;
	}

	function notesBody(panel, perm) {
		const notes = rc.arr(panel && panel.notes);
		return `${notes.length ? `<ul class="cv-plain">${notes.slice(0, 20).map((n) => `<li><div>${rc.formatText(n.note)}</div><small class="cv-muted">${e(plain(n.author_name || n.author, 40))} · ${e(relTime(n.creation))}</small></li>`).join("")}</ul>` : `<p class="cv-muted">${e(__("No notes about this person yet."))}</p>`}
			${perm.note ? `<form data-role="cnote"><label class="cv-sr" for="cv-cnote">${e(__("A note about this person"))}</label><textarea id="cv-cnote" rows="2" maxlength="2000" placeholder="${e(__("Write a note about this person"))}"></textarea><button type="submit" class="cv-btn">${e(__("Save note"))}</button></form>` : ""}`;
	}

	function copilotHtml(ui) {
		const st = ui.copilot || {};
		return `<div class="cv-copilot-panel">
			<p class="cv-muted">${e(__("The AI helper can suggest, shorten or translate. It never sends anything by itself."))}</p>
			<div class="cv-cactions"><button type="button" class="cv-btn" data-act="ai-suggest">${icon("sparkle")}${e(__("Suggest a reply"))}</button>
			<button type="button" class="cv-btn" data-act="ai-summary">${icon("note")}${e(__("Summarise"))}</button>
			<button type="button" class="cv-btn" data-act="ai-labels">${icon("label")}${e(__("Suggest labels"))}</button></div>
			${st.summary ? `<div class="cv-sg"><div class="cv-sg-t">${rc.formatText(st.summary)}</div></div>` : ""}
			${st.labels && st.labels.length ? `<div class="cv-chips-in">${st.labels.map((l) => `<button type="button" class="cv-chip cv-lab-blue" data-addlabel-name="${e(l.name)}">${icon("plus")}${e(plain(l.title, 24))}</button>`).join("")}</div>` : ""}
			${st.error ? `<p class="cv-err" role="alert">${e(st.error)}</p>` : ""}
			${st.busy ? `<p class="cv-muted" role="status">${e(__("Thinking..."))}</p>` : ""}</div>`;
	}

	// ui: { tab: details|copilot, open: {sectionId: bool}, editAttrs, copilot }, perm: { assign, label, priority, edit, note, manage }
	function detailsHtml(conv, panel, model, ui, perm) {
		const tabs = `<div class="cv-ttabs" role="tablist" aria-label="${e(__("Details"))}">
			<button type="button" role="tab" class="cv-tab${ui.tab !== "copilot" ? " on" : ""}" data-dtab="details" aria-selected="${ui.tab !== "copilot"}">${e(__("Details"))}</button>
			<button type="button" role="tab" class="cv-tab${ui.tab === "copilot" ? " on" : ""}" data-dtab="copilot" aria-selected="${ui.tab === "copilot"}">${icon("sparkle")}${e(__("AI helper"))}</button></div>`;
		const back = `<button type="button" class="cv-ibtn cv-only-narrow cv-dback" data-act="back-thread" aria-label="${e(__("Back to the conversation"))}">${icon("back")}</button>`;
		if (ui.tab === "copilot") return `${back}${tabs}<div class="cv-det-body">${copilotHtml(ui)}</div>`;
		return `${back}${tabs}<div class="cv-det-body">${cardHtml(panel, perm)}
			${section("actions", __("Conversation actions"), actionsBody(conv, model, perm), ui)}
			${section("macros", __("Macros"), macrosBody(model.macros), ui)}
			${section("people", __("People in this conversation"), participantsBody(conv, panel, model), ui)}
			${section("attrs", __("About this person"), attributesBody(panel, ui, perm), ui)}
			${section("orders", __("Orders"), ordersBody(ui.orders), ui)}
			${section("notes", __("Notes about this person"), notesBody(panel, perm), ui)}
			${section("info", __("Conversation information"), infoBody(conv, model), ui)}
			${section("prev", __("Earlier conversations"), previousBody(panel, conv.name), ui)}</div>`;
	}

	rc.contact = { ordersBody, cardHtml, detailsHtml, copilotHtml, actionsBody, attributesBody, previousBody, notesBody, copyRow };
	if (typeof module === "object" && module.exports) module.exports = rc.contact;
})();
