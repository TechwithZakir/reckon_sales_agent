/* Conversations: the centre pane. Header, Messages / Customer dashboard tabs, bubbles, notes, activity lines.
 *
 * All functions return HTML text. Every value that came from the server is escaped, and message text goes through
 * rc.formatText (escape first). Email HTML is never shown: only its plain text is.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const { e, icon, avatar, formatText, clock, dayLabel, plain, safeUrl } = rc;

	const safePath = (u) => { const s = String(u == null ? "" : u); return /^\/[\w\-./?=&#%:]*$/.test(s) && !s.startsWith("//") ? s : ""; };
	const linkOf = (u) => { const w = safeUrl(u); return w || safePath(u); };

	function sizeText(n) {
		const b = Number(n) || 0;
		return b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : b >= 1024 ? `${Math.round(b / 1024)} KB` : `${b} B`;
	}

	// ---- header ------------------------------------------------------------------------------------------------------
	function headerHtml(c, model, opts) {
		const o = opts || {};
		const status = c.status || "Open";
		const chip = rc.slaChip(c, o.now);
		const inbox = rc.list.inboxMap(model)[c.inbox] || {};
		const resolved = status === "Resolved";
		const name = plain(c.contact_name, 70) || __("Visitor");
		return `<header class="cv-thead">
			<button type="button" class="cv-ibtn cv-only-narrow" data-act="back" aria-label="${e(__("Back to the list"))}">${icon("back")}</button>
			<button type="button" class="cv-ibtn cv-wide-only" data-act="show-list" aria-label="${e(__("Show the list"))}" title="${e(__("Show the list"))}">${icon("panel-left")}</button>
			${avatar(c.contact_name, "m", c.channel)}
			<div class="cv-thead-id"><h2 data-focus tabindex="-1">${e(name)} <span class="cv-card-id">#${e(c.display_id)}</span></h2>
				<p>${rc.channelIcon(c.channel)}<span>${e(plain(c.inbox_title || inbox.title, 40))}</span>
				<span class="cv-chip cv-st-${e(String(status).toLowerCase())}">${e(rc.statusLabel(status))}</span>${
				status === "Snoozed" && c.snoozed_until ? `<span class="cv-muted">${e(__("until {0}", [typeof frappe !== "undefined" && frappe.datetime ? frappe.datetime.str_to_user(c.snoozed_until) : c.snoozed_until]))}</span>` : ""}<span class="cv-only-narrow">${rc.list.slaHtml(chip)}</span></p></div>
			<span class="cv-sla-wide">${rc.list.slaHtml(chip)}</span>
			<div class="cv-split" data-role="resolve">
				<button type="button" class="cv-btn cv-btn-primary cv-split-main" data-act="${resolved ? "reopen" : "resolve"}" title="${e(resolved ? __("Reopen") : __("Resolve"))}">${icon(resolved ? "refresh" : "check")}<span class="cv-btn-t">${e(resolved ? __("Reopen") : __("Resolve"))}</span></button>
				<button type="button" class="cv-btn cv-btn-primary cv-split-more" data-act="status-actions" aria-haspopup="menu" aria-label="${e(__("More status choices"))}">${icon("chev-down")}</button>
			</div>
			<button type="button" class="cv-ibtn" data-act="thread-more" aria-haspopup="menu" aria-label="${e(__("More actions"))}" title="${e(__("More actions"))}">${icon("more")}</button>
			<button type="button" class="cv-ibtn cv-hide-narrow" data-act="toggle-details" aria-label="${e(__("Show or hide the details"))}" title="${e(__("Show or hide the details"))}">${icon("panel-right")}</button>
			<button type="button" class="cv-ibtn cv-only-narrow" data-act="show-details" aria-label="${e(__("Show the details"))}">${icon("user")}</button>
		</header>${c.ai_mode === "Human only" && (!c.can || c.can.set_status) ? `
		<div class="cv-handback" role="status"><span>${e(__("A person is handling this chat, so the assistant is not answering."))}</span>
			<button type="button" class="cv-btn" data-act="hand-back">${e(__("Let the assistant answer again"))}</button></div>` : ""}
		<div class="cv-ttabs" role="tablist" aria-label="${e(__("What to show"))}">
			<button type="button" role="tab" class="cv-tab${o.tab !== "dash" ? " on" : ""}" data-ttab="messages" aria-selected="${o.tab !== "dash"}">${e(__("Messages"))}</button>
			<button type="button" role="tab" class="cv-tab${o.tab === "dash" ? " on" : ""}" data-ttab="dash" aria-selected="${o.tab === "dash"}">${e(__("Customer dashboard"))}</button>
		</div>`;
	}

	// ---- messages ----------------------------------------------------------------------------------------------------
	// A tick with its plain word beside it (the word is visible, the icon is decoration, the whole has an accessible name).
	const TICKS = () => ({
		Queued: ["clock", __("Sending"), ""], Sent: ["check", __("Sent"), ""], Delivered: ["check2", __("Delivered"), ""],
		Read: ["check2", __("Read"), " seen"], Failed: ["alert", __("Failed"), " bad"], Cancelled: ["close", __("Cancelled"), ""],
	});
	function ticks(m) {
		const t = TICKS()[m.delivery_status];
		if (!t) return "";
		return `<span class="cv-tick${t[2]}" role="img" aria-label="${e(t[1])}" title="${e(t[1])}">${icon(t[0])}<span class="cv-tick-t" aria-hidden="true">${e(t[1])}</span></span>`;
	}

	function attachmentsHtml(m) {
		const raw = m.attachments || m.attachments_json;
		const list = Array.isArray(raw) ? raw : rc.arr(rc.obj(raw), "items");
		if (!list.length) return "";
		const href = (a) => (a.file && a.scan_state !== "Blocked" && m.conversation && m.name)
			? `/api/method/reckon_sales_agent.api_v1_conversations_messages.get_attachment?id=${encodeURIComponent(m.conversation)}&message=${encodeURIComponent(m.name)}&file=${encodeURIComponent(a.file)}` : "";
		return `<ul class="cv-atts">${list.slice(0, 10).map((a) => `<li>${icon("clip")}${href(a) ? `<a class="cv-att-n" href="${e(href(a))}" target="_blank" rel="noopener noreferrer">${e(plain(a.name, 60))}</a>` : `<span class="cv-att-n">${e(plain(a.name, 60))}</span>`}<small>${e(sizeText(a.size))}${
			a.scan_state === "Blocked" ? ` · ${e(__("Blocked by the safety check"))}` : a.scan_state === "Pending" ? ` · ${e(__("Being checked"))}` : ""}</small></li>`).join("")}</ul>`;
	}

	function sourcesHtml(m) {
		const cites = rc.arr(m.citations || (m.ai_answer && m.ai_answer.citations));
		if (!cites.length) return "";
		return `<div class="cv-sources"><span>${e(__("Sources"))}:</span> ${cites.slice(0, 5).map((c) => {
			const href = linkOf(c.url);
			return href ? `<a href="${e(href)}" rel="noopener noreferrer nofollow" target="_blank">${e(plain(c.title, 50))}</a>` : `<span>${e(plain(c.title, 50))}</span>`;
		}).join(", ")}</div>`;
	}

	const OUTSIDE = (m) => !!(m.sent_outside_inbox || m.outside_inbox || m.sender_type === "External" || m.sender_type === "Outside" || m.source === "external");
	function senderName(m, model) {
		if (OUTSIDE(m)) return __("Agent (sent outside the inbox)");
		if (m.sender_type === "Assistant") return __("Support assistant");
		if (m.sender_type === "Rule") return __("Automatic rule");
		if (m.sender_type === "System") return __("System");
		return plain(m.sender_name || (m.sender_user ? rc.list.agentName(model, m.sender_user) : ""), 50);
	}

	function messageHtml(m, ctx) {
		const model = ctx.model;
		const at = m.sent_at || m.creation || m.at;
		const time = `<time datetime="${e(at)}">${e(clock(at))}</time>`;
		if (m.message_type === "Activity") {
			return `<li class="cv-act" data-m="${e(m.name)}">${icon("clock")}<span>${e(plain(m.body_text || m.text, 300))}</span>${time}</li>`;
		}
		if (m.message_type === "Note" || m.private) {
			return `<li class="cv-msg note" data-m="${e(m.name)}"><div class="cv-bub">
				<div class="cv-bub-h">${icon("lock")}<b>${e(__("Private note"))}</b><span class="cv-muted">${e(senderName(m, model))}</span>${time}</div>
				<div class="cv-bub-t">${formatText(m.body_text || m.text)}</div>
				<div class="cv-bub-f">${e(__("Only your team sees this"))}</div></div></li>`;
		}
		const out = m.message_type === "Outgoing";
		if (!out) {
			return `<li class="cv-msg in${ctx.grouped ? " grouped" : ""}" data-m="${e(m.name)}">${ctx.grouped ? '<span class="cv-av-gap"></span>' : avatar(ctx.contactName, "s")}<div class="cv-bub">
				<div class="cv-bub-t">${formatText(m.body_text || m.text)}</div>${attachmentsHtml(m)}<div class="cv-bub-f">${time}</div></div></li>`;
		}
		const ai = m.sender_type === "Assistant";
		const waiting = m.delivery_status === "Pending approval" || m.delivery_status === "Draft";
		const who = senderName(m, model);
		const body = `<div class="cv-bub-t">${formatText(m.body_text || m.text)}</div>${attachmentsHtml(m)}${sourcesHtml(m)}`;
		if (waiting) {
			return `<li class="cv-msg out draft" data-m="${e(m.name)}"><div class="cv-bub">
				<div class="cv-bub-h">${icon("sparkle")}<b>${e(ai ? __("Reply written by the assistant") : __("Reply waiting for approval"))}</b>${time}</div>${body}
				<div class="cv-draft-actions"><span class="cv-muted">${e(__("Nothing is sent until you approve it."))}</span>
				<button type="button" class="cv-btn cv-btn-primary" data-act="draft-approve" data-m="${e(m.name)}">${icon("send")}${e(__("Approve and send"))}</button>
				<button type="button" class="cv-btn" data-act="draft-edit" data-m="${e(m.name)}">${icon("edit")}${e(__("Edit first"))}</button>
				<button type="button" class="cv-btn" data-act="draft-discard" data-m="${e(m.name)}">${icon("trash")}${e(__("Discard"))}</button></div></div></li>`;
		}
		return `<li class="cv-msg out${ctx.grouped ? " grouped" : ""}${m.delivery_status === "Failed" ? " failed" : ""}" data-m="${e(m.name)}"><div class="cv-bub">
			${ctx.grouped && !OUTSIDE(m) ? "" : `<div class="cv-bub-h"><b>${e(who)}</b>${ai ? `<span class="cv-aitag">${e(__("AI"))}</span>` : ""}</div>`}${body}
			<div class="cv-bub-f">${time}${ticks(m)}</div>
			${m.delivery_status === "Failed" ? `<div class="cv-fail" role="alert"><span>${e(__(plain(m.delivery_error, 160)) || __("This message could not be sent."))}</span> <button type="button" class="cv-linkbtn" data-act="retry" data-m="${e(m.name)}">${e(__("Try again"))}</button></div>` : ""}
			</div>${ctx.grouped ? '<span class="cv-av-gap"></span>' : avatar(who || "?", "s")}</li>`;
	}

	function threadHtml(messages, ctx) {
		const items = rc.groupMessages(messages);
		const parts = items.map((it) => {
			if (it.kind === "day") return `<li class="cv-day" role="separator"><span>${e(dayLabel(it.at, ctx.now))}</span></li>`;
			return messageHtml(it.message, Object.assign({}, ctx, { grouped: it.grouped }));
		});
		return `${ctx.hasMore ? `<div class="cv-earlier"><button type="button" class="cv-linkbtn" data-act="earlier">${e(__("Show earlier messages"))}</button></div>` : ""}<ol class="cv-msgs" aria-label="${e(__("Messages"))}">${parts.join("")}</ol>`;
	}

	// A banner above the composer when the channel does not allow a free reply.
	function windowHtml(info) {
		const w = info && (info.reply_window || info.window);
		if (!w || w.open !== false) return "";
		return `<div class="cv-banner warn" role="status">${icon("alert")}<span>${e(plain(w.reason, 200) || __("The reply window for this channel is closed."))} ${w.needs_template ? e(__("Send an approved message template instead.")) : ""}</span></div>`;
	}

	// ---- Customer dashboard (CRM data) -----------------------------------------------------------------------------
	function dashboardHtml(panel) {
		const crm = panel && panel.crm;
		if (!crm || (!(crm.fields || []).length && !(crm.activities || []).length && !(crm.orders || []).length)) {
			return `<div class="cv-state" role="status">${icon("dashboard", "cv-state-i")}<p>${e(__("No customer record is linked to this conversation yet."))}</p></div>`;
		}
		const fields = rc.arr(crm.fields).map((f) => `<div class="cv-kv"><dt>${e(plain(Array.isArray(f) ? f[0] : f.label, 40))}</dt><dd>${e(plain(Array.isArray(f) ? f[1] : f.value, 200))}</dd></div>`).join("");
		const acts = rc.arr(crm.activities).slice(0, 15).map((a) => `<li><span>${e(plain(a.title, 160))}</span><small>${e(rc.relTime(a.at))}</small></li>`).join("");
		const orders = rc.arr(crm.orders).slice(0, 15).map((o) => `<li><span>${e(plain(o.title, 100))}</span><small>${e(plain(o.amount, 30))} ${e(plain(o.status, 30))}</small></li>`).join("");
		const href = linkOf(crm.url);
		return `<div class="cv-dash">
			<section class="cv-sec"><h3>${e(__("Customer record"))}</h3><dl class="cv-kvs">${fields}</dl>${href ? `<a class="cv-btn" href="${e(href)}" target="_blank" rel="noopener noreferrer">${e(__("Open in CRM"))}</a>` : ""}</section>
			${acts ? `<section class="cv-sec"><h3>${e(__("Recent activity"))}</h3><ul class="cv-plain">${acts}</ul></section>` : ""}
			${orders ? `<section class="cv-sec"><h3>${e(__("Orders"))}</h3><ul class="cv-plain">${orders}</ul></section>` : ""}</div>`;
	}

	rc.thread = { headerHtml, messageHtml, threadHtml, windowHtml, dashboardHtml, ticks, sizeText, safePath, senderName };
	if (typeof module === "object" && module.exports) module.exports = rc.thread;
})();
