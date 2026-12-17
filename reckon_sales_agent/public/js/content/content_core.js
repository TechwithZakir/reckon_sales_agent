/* Social Content Agent: shared helpers for the six pages. Every server call goes through api() and the ENDPOINTS table below,
 * so the method name and the HTTP verb (reads are GET, writes are POST) are written in one place and checked by a test.
 *
 * Nothing here holds a key or a signed address. Pictures are shown through the server's own file route (the same one Media
 * Studio uses), never through a link that carries a secret. The server works out the company from the signed-in person.
 */
(function (root) {
	"use strict";

	const CONTENT = "reckon_sales_agent.api_v1_content.";
	const AI = "reckon_sales_agent.api_v1_content_ai.";
	// name: [module, HTTP verb]. Keep one name per line: tests read this table.
	const ENDPOINTS = {
		hub_summary: ["content", "GET"],
		list_ideas: ["content", "GET"],
		list_items: ["content", "GET"],
		get_item: ["content", "GET"],
		calendar: ["content", "GET"],
		library: ["content", "GET"],
		create_item: ["content", "POST"],
		update_item: ["content", "POST"],
		attach_media: ["content", "POST"],
		request_media: ["content", "POST"],
		get_media_request: ["content", "GET"],
		submit_for_approval: ["content", "POST"],
		approve_item: ["content", "POST"],
		schedule_item: ["content", "POST"],
		publish_now: ["content", "POST"],
		cancel_item: ["content", "POST"],
		reschedule: ["content", "POST"],
		duplicate_item: ["content", "POST"],
		save_template: ["content", "POST"],
		save_hashtag_set: ["content", "POST"],
		delete_library_entry: ["content", "POST"],
		create_idea: ["content", "POST"],
		update_idea: ["content", "POST"],
		generate_ideas: ["ai", "POST"],
		generate_variants: ["ai", "POST"],
		suggest_hashtags: ["ai", "POST"],
		check_tone: ["ai", "POST"],
		repurpose: ["ai", "POST"],
		weekly_plan: ["ai", "POST"],
		suggest_replies: ["ai", "POST"],
		performance: ["ai", "GET"],
		recommendations: ["ai", "GET"],
		best_times: ["ai", "GET"],
		import_metrics: ["ai", "POST"],
	};

	const e = (v) => String(v == null ? "" : v).replace(/[&<>"'`]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;", "`": "&#96;" }[c]));

	// The transport is replaced by tests. In the browser it is frappe.call.
	let transport = (method, args, type) =>
		root.frappe.call({ method, args: args || {}, type, freeze: false }).then((r) => r.message);
	const setTransport = (fn) => { transport = fn; };

	function api(name, args) {
		const row = ENDPOINTS[name];
		if (!row) return Promise.reject(new Error("Unknown call: " + name));
		return transport((row[0] === "ai" ? AI : CONTENT) + name, args, row[1]);
	}

	// ---- plain words for states
	const STATUS = {
		Draft: [__("Draft"), "muted"],
		"Pending Approval": [__("Waiting for approval"), "warn"],
		Approved: [__("Approved"), "ok"],
		Scheduled: [__("Scheduled"), "info"],
		Publishing: [__("Going out now"), "info"],
		Published: [__("Posted"), "ok"],
		Failed: [__("Did not go out"), "bad"],
		Cancelled: [__("Cancelled"), "muted"],
	};
	const badge = (status) => {
		const row = STATUS[status] || [status || "", "muted"];
		return `<span class="rsa-ct-badge ${e(row[1])}">${e(row[0])}</span>`;
	};
	const channelLabel = (c) => root.rsa_content_rules.ruleFor(c).label;

	// ---- errors
	// The person never sees a code or a stack. A server message is shown only when it is plain text.
	function errorText(err) {
		let text = "";
		try {
			if (err && err.responseJSON && err.responseJSON._server_messages) {
				const msgs = JSON.parse(err.responseJSON._server_messages);
				text = msgs.map((m) => { try { return JSON.parse(m).message; } catch (x) { return String(m); } }).join(" ");
			} else if (err && err.message) text = err.message;
			else if (typeof err === "string") text = err;
		} catch (x) { text = ""; }
		text = String(text || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
		if (!text || text.length > 300 || /traceback|exception|\bat line\b|\.py\b/i.test(text)) return __("That did not work. Please try again.");
		return text;
	}
	// The server's stable code for a refusal (never shown), from the extra key or from the message title.
	function errorCode(err) {
		try {
			const j = err && err.responseJSON;
			if (!j) return (err && err.code) || "";
			if (j.content_error_code) return String(j.content_error_code);
			const first = JSON.parse(j._server_messages || "[]")[0];
			const title = first ? JSON.parse(first).title : "";
			return /^content_/.test(title || "") ? title : "";
		} catch (x) { return ""; }
	}
	// What each refusal means to a person, and what to do next. Anything else falls back to the server's own plain message.
	const CODES = {
		content_account_invalid: () => __("No page or account is chosen for this post yet. Open the post, choose where it posts, then try again."),
		content_time_past: () => __("That time has already passed. Choose a time later than now."),
		content_time_far: () => __("Posts can be planned up to 90 days ahead."),
		content_in_flight: () => __("This post is going out right now, so it cannot be changed."),
		content_final: () => __("This post is already finished, so it cannot be changed."),
		content_stale_approval: () => __("Someone changed this post after it was approved, so it needs approving again. The screen was refreshed."),
		content_revision_changed: () => __("Someone else changed this post while you were looking. The screen was refreshed. Look at the new version and try again."),
		content_stale: () => __("Someone else changed this post while you were looking. The screen was refreshed. Look at the new version and try again."),
		content_budget: () => __("Your picture budget is used up for now. Ask a manager to raise it, or add a picture from your library."),
		content_not_editable: () => __("Someone else changed this post while you were looking. The screen was refreshed. Look at the new version and try again."),
		content_permission: () => __("Only a manager can do that."),
		content_media_not_approved: () => __("A picture in this post is no longer approved. Open the post and choose an approved picture."),
	};
	// A refusal that means "the post is not as you saw it": reload before trying again.
	const STALE = ["content_stale", "content_stale_approval", "content_revision_changed", "content_not_editable", "content_in_flight", "content_final"];
	function plainError(err) {
		const code = errorCode(err);
		return CODES[code] ? CODES[code]() : errorText(err);
	}

	// The company's AI allowance is used up: writing by hand still works.
	const isAiLimit = (err) => !!(err && (err.ai_limit || err.code === "ai_limit" || errorCode(err) === "content_ai_limit")) || /ai limit|ai allowance|quota|limit reached/i.test(errorText(err));
	const aiLimitHtml = () => `<div class="rsa-ct-note warn" role="status"><b>${e(__("AI limit reached"))}</b> ${e(__("You have used this month’s AI allowance. You can still write and schedule posts by hand."))}</div>`;

	// ---- pictures: the server's own file route, the same one Media Studio uses
	const FILE = "/api/method/reckon_sales_agent.api_v1_media.asset_file";
	const VIDEO = "/api/method/reckon_sales_agent.api_v1_video.video_file";
	function mediaUrl(m) {
		if (!m || !m.asset) return "";
		return (m.kind === "video" ? VIDEO : FILE) + "?asset=" + encodeURIComponent(m.asset) + (m.revision ? "&revision=" + encodeURIComponent(m.revision) : "");
	}
	function thumb(m, alt) {
		if (!m || !m.asset) return "";
		if (m.kind === "video") return `<video class="rsa-ct-thumb" preload="metadata" muted playsinline aria-label="${e(alt || __("Video"))}" src="${e(mediaUrl(m))}#t=0.1"></video>`;
		return `<img class="rsa-ct-thumb" loading="lazy" alt="${e(alt || __("Picture"))}" src="${e(mediaUrl(m))}">`;
	}

	// ---- dates. The server sends and takes "YYYY-MM-DD HH:MM:SS" in the company's time zone.
	const pad = (n) => String(n).padStart(2, "0");
	const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
	const stamp = (d) => `${ymd(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}:00`;
	function parse(s) {
		const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(String(s || ""));
		return m ? new Date(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0), 0) : null;
	}
	// Month and day names follow the language the person chose in Desk, not the browser's.
	function localeTag() { return (window.frappe && frappe.boot && frappe.boot.lang) || undefined; }
	function whenText(s) {
		const d = parse(s);
		if (!d) return __("Not scheduled");
		return d.toLocaleDateString(localeTag(), { weekday: "short", day: "numeric", month: "short" }) + ", " + pad(d.getHours()) + ":" + pad(d.getMinutes());
	}

	const isManager = () => {
		const f = root.frappe;
		const roles = ["Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser", "System Manager"];
		return !!f && (f.session.user === "Administrator" || roles.some((r) => f.user.has_role(r)));
	};

	// ---- small building blocks
	const empty = (text, label, attr) => `<div class="rsa-ct-empty" role="status"><p>${e(text)}</p>${label ? `<button class="btn btn-primary btn-sm" ${attr || ""}>${e(label)}</button>` : ""}</div>`;
	const loading = () => `<div class="rsa-ct-empty" role="status">${e(__("Loading…"))}</div>`;
	const failure = (err, attr) => `<div class="rsa-ct-note bad" role="alert">${e(plainError(err))} <button class="btn btn-xs btn-default" ${attr || "data-retry"}="1">${e(__("Try again"))}</button></div>`;
	function toast(text, tone) { if (root.frappe && root.frappe.show_alert) root.frappe.show_alert({ message: text, indicator: tone || "green" }); }
	// A required text box in a dialog: say what is missing right under the box and keep the focus there (no separate message box).
	function needText(dialog, field, value, message) {
		if (String(value == null ? "" : value).trim()) { dialog.set_df_property(field, "description", ""); return true; }
		dialog.set_df_property(field, "description", `<span class="rsa-ct-need" role="alert">${e(message)}</span>`);
		const f = dialog.get_field(field);
		if (f && f.$input) f.$input.trigger("focus");
		return false;
	}
	const go = (route, options) => { root.frappe.route_options = options || null; root.frappe.set_route(route); };

	const NAV = [["content-hub", __("Content Hub")], ["content-calendar", __("Content Calendar")], ["content-studio", __("Post Composer")], ["content-library", __("Content Library")], ["content-ideas", __("Content Ideas")], ["content-performance", __("Performance")]];
	// Buttons that move between the six screens.
	function addNav(page, current) {
		NAV.forEach(([route, label]) => { if (route !== current) page.add_inner_button(label, () => root.frappe.set_route(route)); });
	}

	const api2 = { needText, addNav, ENDPOINTS, e, api, setTransport, STATUS, badge, channelLabel, errorText, errorCode, plainError, STALE, isAiLimit, aiLimitHtml, mediaUrl, thumb, pad, ymd, stamp, parse, whenText, localeTag, isManager, empty, loading, failure, toast, go };
	root.rsa_content = api2;
	if (typeof module !== "undefined" && module.exports) module.exports = api2;
})(typeof window !== "undefined" ? window : globalThis);
