/* Conversations: words, small pure helpers and the icon set shared by every Conversations screen.
 *
 * Everything here is pure (no page, no server), so it can be tested under Node. Every piece of text that comes from the
 * server goes through `e()` (HTML escape) or `formatText()` (escape first, then a few safe marks). Nothing from the
 * server is ever put into the page as markup.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	rc.V = "?v=20261226b";
	rc.ASSET = "/assets/reckon_sales_agent/";
	rc.EVENT = "rsa_conv"; // constants.CONV_REALTIME_EVENT

	// ---- escaping ------------------------------------------------------------------------------------------------
	const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;", "`": "&#96;" };
	const e = (v) => (v == null ? "" : String(v).replace(/[&<>"'`]/g, (c) => ESC[c]));

	// Only web and mail links are ever made clickable.
	function safeUrl(u) {
		const s = String(u == null ? "" : u).trim();
		return /^(https?:\/\/|mailto:)[^\s<>"']+$/i.test(s) ? s : "";
	}

	// ---- icons (own sprite: public/images/conv/icons.svg) ------------------------------------------------------
	const icon = (name, cls) =>
		`<svg class="cv-i ${e(cls || "")}" aria-hidden="true" focusable="false"><use href="${rc.ASSET}images/conv/icons.svg${rc.V}#cv-${e(name)}"></use></svg>`;

	// ---- fixed vocabularies ---------------------------------------------------------------------------------------
	rc.STATUSES = () => [["Open", __("Open")], ["Pending", __("Pending")], ["Snoozed", __("Snoozed")], ["Resolved", __("Resolved")]];
	rc.PRIORITIES = () => [["None", __("No priority")], ["Low", __("Low")], ["Medium", __("Medium")], ["High", __("High")], ["Urgent", __("Urgent")]];
	rc.CHANNELS = () => ({
		Website: __("Website chat"), Email: __("Email"), WhatsApp: "WhatsApp", Messenger: "Messenger",
		Instagram: "Instagram", Telegram: "Telegram", API: __("Other systems"),
	});
	const CH_ICON = { Website: "ch-web", Email: "ch-email", WhatsApp: "ch-whatsapp", Messenger: "ch-messenger", Instagram: "ch-instagram", Telegram: "ch-telegram", API: "ch-api" };
	const channelLabel = (c) => rc.CHANNELS()[c] || e(c) || "";
	const channelIcon = (c, cls) => icon(CH_ICON[c] || "all", cls);
	const labelOf = (pairs, key) => (pairs.find((p) => p[0] === key) || [0, key])[1];
	const statusLabel = (s) => labelOf(rc.STATUSES(), s);
	const priorityLabel = (p) => labelOf(rc.PRIORITIES(), p);
	// The ten label colours are fixed names, never free CSS.
	rc.LABEL_COLOURS = ["gray", "red", "orange", "amber", "green", "teal", "blue", "indigo", "purple", "pink"];
	const labelColour = (c) => (rc.LABEL_COLOURS.includes(c) ? c : "gray");
	const AVATAR_TONES = 8;

	// ---- time ------------------------------------------------------------------------------------------------------
	// The server sends ISO 8601 in UTC; a value without a zone is taken as UTC too.
	function parseTime(v) {
		if (!v) return null;
		if (v instanceof Date) return isNaN(v) ? null : v;
		let s = String(v).trim();
		if (/^\d{4}-\d{2}-\d{2} \d/.test(s)) s = s.replace(" ", "T");
		if (/T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(s)) s += "Z";
		const d = new Date(s);
		return isNaN(d) ? null : d;
	}
	const pad = (n) => String(n).padStart(2, "0");

	function relTime(v, now) {
		const d = parseTime(v);
		if (!d) return "";
		const t = (now || new Date()).getTime();
		const secs = Math.max(0, Math.round((t - d.getTime()) / 1000));
		if (secs < 60) return __("now");
		const mins = Math.floor(secs / 60);
		if (mins < 60) return __("{0}m", [mins]);
		const hrs = Math.floor(mins / 60);
		if (hrs < 24) return __("{0}h", [hrs]);
		const days = Math.floor(hrs / 24);
		if (days < 7) return __("{0}d", [days]);
		return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
	}
	const clock = (v) => { const d = parseTime(v); return d ? `${pad(d.getHours())}:${pad(d.getMinutes())}` : ""; };
	const dayKey = (v) => { const d = parseTime(v); return d ? `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` : ""; };
	function dayLabel(v, now) {
		const key = dayKey(v);
		const n = now || new Date();
		const today = `${n.getFullYear()}-${pad(n.getMonth() + 1)}-${pad(n.getDate())}`;
		const y = new Date(n.getTime() - 86400000);
		const yesterday = `${y.getFullYear()}-${pad(y.getMonth() + 1)}-${pad(y.getDate())}`;
		if (key === today) return __("Today");
		if (key === yesterday) return __("Yesterday");
		return key;
	}

	// A length of time in minutes as "5h 51m" (our own clean-room SLA display: pure and tested).
	function duration(totalMinutes) {
		const m = Math.max(0, Math.round(totalMinutes));
		if (m < 1) return "0m";
		const d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60), mm = m % 60;
		if (d) return `${d}d ${h}h`;
		if (h) return `${h}h ${mm}m`;
		return `${mm}m`;
	}

	// The SLA chip of a conversation card or header. `due` is the next deadline the server gives (ISO) when it has one.
	// Returns { text, tone: ok|warn|bad, breached } or null when no SLA applies.
	function slaChip(row, now) {
		if (!row) return null;
		const state = row.sla_state;
		if (!state || state === "None") return null;
		const due = parseTime(row.sla_due_at || row.sla_next_due);
		const n = (now || new Date()).getTime();
		if (due) {
			const mins = (due.getTime() - n) / 60000;
			if (mins >= 0) return { text: duration(mins), tone: state === "At risk" ? "warn" : "ok", breached: false };
			return { text: "-" + duration(-mins), tone: "bad", breached: true };
		}
		if (state === "Breached") return { text: __("Late"), tone: "bad", breached: true };
		if (state === "At risk") return { text: __("At risk"), tone: "warn", breached: false };
		return { text: __("On time"), tone: "ok", breached: false };
	}

	// ---- people --------------------------------------------------------------------------------------------------
	function initials(name) {
		const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
		if (!parts.length) return "?";
		const first = Array.from(parts[0])[0] || "?";
		const last = parts.length > 1 ? Array.from(parts[parts.length - 1])[0] : "";
		return (first + last).toUpperCase();
	}
	function tone(str) {
		let h = 0;
		const s = String(str || "");
		for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
		return h % AVATAR_TONES;
	}
	// Avatar with an optional small channel badge in the corner.
	const avatar = (name, size, channel) =>
		`<span class="cv-av cv-av-${e(size || "m")} cv-tone-${tone(name)}" aria-hidden="true">${e(initials(name))}${
			channel ? `<span class="cv-av-badge">${channelIcon(channel)}</span>` : ""}</span>`;

	// ---- text -------------------------------------------------------------------------------------------------------
	// Customer, agent and AI text becomes markup only here: escape everything first, then add a fixed set of safe
	// marks (bold, italic, code, links to http/https, lists, @mentions). Never innerHTML of raw text anywhere else.
	const MARK = /`([^`\n]+)`|\[([^\]\n]{1,80})\]\((https?:\/\/[^\s)]+)\)|\*\*([^*\n]+)\*\*|(^|[\s(])_([^_\n]+)_(?=[\s.,;:!?)]|$)|(https?:\/\/[^\s]+)|(^|[\s(])@([^\s@&<]+)/g;
	const REL = 'rel="noopener noreferrer nofollow ugc" target="_blank"';
	function inline(escaped) {
		return escaped.replace(MARK, (m, code, ltext, lurl, bold, ipre, ital, bare, mpre, ment) => {
			if (code != null) return `<code>${code}</code>`;
			if (lurl != null) { const u = safeUrl(lurl.replace(/&amp;/g, "&")); return u ? `<a href="${e(u)}" ${REL}>${ltext}</a>` : m; }
			if (bold != null) return `<strong>${bold}</strong>`;
			if (ital != null) return `${ipre}<em>${ital}</em>`;
			if (bare != null) {
				let url = bare, tail = "";
				const t = url.match(/(?:[.,;:!?)]|&quot;|&#39;|&lt;|&gt;)+$/);
				if (t) { tail = t[0]; url = url.slice(0, -tail.length); }
				const u = safeUrl(url.replace(/&amp;/g, "&"));
				return u ? `<a href="${e(u)}" ${REL}>${url}</a>${tail}` : m;
			}
			if (ment != null) return `${mpre}<span class="cv-mention">@${ment}</span>`;
			return m;
		});
	}
	function formatText(text) {
		const lines = String(text == null ? "" : text).replace(/\r\n?/g, "\n").split("\n");
		const out = [];
		let list = [];
		const flush = () => { if (list.length) { out.push(`<ul>${list.join("")}</ul>`); list = []; } };
		for (const line of lines) {
			const li = line.match(/^\s*[-*•]\s+(.*)$/);
			if (li) { list.push(`<li>${inline(e(li[1]))}</li>`); continue; }
			flush();
			out.push(inline(e(line)));
		}
		flush();
		return out.join("<br>").replace(/<br>(<\/?ul>)/g, "$1").replace(/(<\/ul>)<br>/g, "$1");
	}
	// Short plain text for previews and tooltips (never markup).
	const plain = (text, max) => {
		const s = String(text == null ? "" : text).replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
		return max && s.length > max ? s.slice(0, max - 1) + "…" : s;
	};

	// ---- composer helpers -----------------------------------------------------------------------------------------
	// "/" at the start of a line (or after a space) opens the quick-reply picker; returns the typed part or null.
	function slashQuery(before) {
		const m = String(before || "").match(/(?:^|\s)\/([\w-]{0,32})$/);
		return m ? m[1] : null;
	}
	function mentionQuery(before) {
		const m = String(before || "").match(/(?:^|\s)@([^\s@]{0,40})$/);
		return m ? m[1] : null;
	}
	// Only these placeholders are filled; anything else stays as typed.
	function fillVariables(text, vars) {
		return String(text == null ? "" : text).replace(/\{\{\s*(contact\.name|agent\.name|conversation\.id)\s*\}\}/g, (m, k) => {
			const v = vars && vars[k];
			return v == null ? m : String(v);
		});
	}
	// Mentions that are still in the text when it is sent.
	function liveMentions(text, picked) {
		const out = [];
		for (const p of picked || []) if (String(text).includes("@" + p.handle) && !out.includes(p.user)) out.push(p.user);
		return out;
	}
	const handleOf = (name) => String(name || "").trim().replace(/\s+/g, "_");

	// Thread items: day separators and "same sender within five minutes" grouping.
	function groupMessages(messages) {
		const out = [];
		let lastDay = "", prev = null;
		for (const m of messages || []) {
			const at = m.sent_at || m.creation || m.at;
			const key = dayKey(at);
			if (key && key !== lastDay) { out.push({ kind: "day", at }); lastDay = key; prev = null; }
			const same = prev && prev.message_type === m.message_type && prev.sender_user === m.sender_user
				&& prev.sender_type === m.sender_type && m.message_type !== "Activity"
				&& Math.abs((parseTime(at) || 0) - (parseTime(prev.sent_at || prev.creation || prev.at) || 0)) < 300000;
			out.push({ kind: "msg", message: m, grouped: !!same });
			prev = m;
		}
		return out;
	}

	// ---- misc -------------------------------------------------------------------------------------------------------
	const debounce = (fn, ms) => { let t; return function () { const a = arguments, c = this; clearTimeout(t); t = setTimeout(() => fn.apply(c, a), ms); }; };
	function copyText(text) {
		const s = String(text == null ? "" : text);
		if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(s);
		return new Promise((resolve, reject) => {
			try {
				const ta = document.createElement("textarea");
				ta.value = s; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
				document.body.appendChild(ta); ta.select();
				const ok = document.execCommand("copy");
				document.body.removeChild(ta);
				ok ? resolve() : reject(new Error("copy"));
			} catch (err) { reject(err); }
		});
	}
	const pref = {
		get(key, dflt) { try { const v = localStorage.getItem(key); return v == null ? dflt : JSON.parse(v); } catch (err) { return dflt; } },
		set(key, val) { try { localStorage.setItem(key, JSON.stringify(val)); } catch (err) { /* private browsing: this visit only */ } },
	};
	const arr = (d, ...keys) => {
		if (Array.isArray(d)) return d;
		for (const k of keys) if (d && Array.isArray(d[k])) return d[k];
		return [];
	};
	const obj = (v) => {
		if (v && typeof v === "object") return v;
		try { const p = JSON.parse(v); return p && typeof p === "object" ? p : {}; } catch (err) { return {}; }
	};

	// Keyboard shortcuts, one list for the handler and for the help overlay.
	rc.SHORTCUTS = () => [
		{ keys: "j / k", id: "next", label: __("Next or previous conversation") },
		{ keys: "r", id: "reply", label: __("Write a reply") },
		{ keys: "n", id: "note", label: __("Write a private note") },
		{ keys: "e", id: "resolve", label: __("Resolve the conversation") },
		{ keys: "z", id: "snooze", label: __("Snooze until tomorrow") },
		{ keys: "a", id: "mine", label: __("Assign to me") },
		{ keys: "/", id: "search", label: __("Search conversations") },
		{ keys: "m", id: "menu", label: __("Show or hide the menu") },
		{ keys: "[ / ]", id: "panes", label: __("Show or hide the list and the customer details") },
		{ keys: "Ctrl + Enter", id: "send", label: __("Send") },
		{ keys: "Esc", id: "esc", label: __("Close a menu, or go back") },
		{ keys: "?", id: "help", label: __("Show this list") },
	];

	// What this person may do on screen. This only decides which buttons to show; the server checks every action itself.
	const hasRole = (r) => !!(window.frappe && frappe.user && frappe.user.has_role && frappe.user.has_role(r));
	rc.permissions = function () {
		const admin = hasRole("Reckon Sales Agent Admin") || hasRole("System Manager") || hasRole("Reckon Vendor Superuser");
		const manager = admin || hasRole("Reckon Sales Agent Manager");
		const agent = manager || hasRole("Reckon Sales Agent User");
		return { admin, manager, reply: agent, assign: agent, label: agent, priority: agent, edit: agent, note: agent };
	};

	Object.assign(rc, { e, safeUrl, icon, channelLabel, channelIcon, statusLabel, priorityLabel, labelColour, parseTime, relTime, clock, dayKey, dayLabel,
		duration, slaChip, initials, tone, avatar, formatText, plain, slashQuery, mentionQuery, fillVariables, liveMentions, handleOf, groupMessages,
		debounce, copyText, pref, arr, obj });
	if (typeof module === "object" && module.exports) module.exports = rc;
})();
