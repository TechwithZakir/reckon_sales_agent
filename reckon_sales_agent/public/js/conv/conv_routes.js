/* Conversations: sends business users who open a Desk list or form of a Conversations record to the guided page that
 * replaces it, so nobody sees a default Frappe form for these records. Platform staff (System Manager, Reckon Vendor
 * Superuser) keep the Desk screens for support work.
 *
 * Loaded on every Desk page (the lead lists it in hooks.py app_include_js). It only reads the route, never the server,
 * and a failure here can never break a page.
 */
(function () {
	"use strict";
	if (!window.frappe) return;
	const BUSINESS = ["Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Sales Agent User", "Reckon Sales Agent Viewer"];
	const STAFF = ["System Manager", "Reckon Vendor Superuser"];
	const S = "conversation-settings";
	const MAP = {
		"Sales Conversation": ["sales-inbox"], "Sales Chat Message": ["sales-inbox"], "Conv Contact Profile": ["sales-inbox"], "Conv Contact Note": ["sales-inbox"],
		"Conv Read State": ["sales-inbox"], "Conv Conversation Label": ["sales-inbox"], "Conv Saved View": ["sales-inbox"],
		"Conv Inbox": [S, "inboxes"], "Conv Inbox Member": [S, "inboxes"], "Conv Agent Status": [S, "people"],
		"Conv Team": [S, "teams"], "Conv Team Member": [S, "teams"], "Conv Label": [S, "labels"], "Conv Canned Response": [S, "canned"],
		"Conv Macro": [S, "macros"], "Conv Action": [S, "macros"], "Conv Rule": [S, "rules"], "Conv Condition": [S, "rules"],
		"Conv Business Hours": [S, "hours"], "Conv Hours Day": [S, "hours"], "Conv SLA Policy": [S, "sla"], "Conv Attribute Definition": [S, "attrs"],
		"Conv Notification Pref": [S, "notify"], "Conv CSAT": ["conversation-reports"],
		"Conv Widget Config": ["conversation-inboxes"], "Conv Visitor Session": ["conversation-inboxes"],
		"Help Portal": ["help-center"], "Help Portal Locale": ["help-center"], "Help Category": ["help-center"], "Help Article": ["help-center"], "Help Article Feedback": ["help-center"],
		"Conv Knowledge Source": ["support-assistant"], "Conv Knowledge Chunk": ["support-assistant"], "Conv Assistant Settings": ["support-assistant"], "Conv AI Answer": ["support-assistant"],
	};
	const has = (r) => !!(frappe.user && frappe.user.has_role && frappe.user.has_role(r));

	// Platform staff keep the old Desk list of conversations and messages; a note on top points them to Conversations.
	const OLD_LISTS = ["Sales Conversation", "Sales Chat Message"];
	// One style block for the note (Aura variables), added once; no inline style attributes.
	function styleOnce() {
		if (document.getElementById("rsa-moved-css")) return;
		const st = document.createElement("style");
		st.id = "rsa-moved-css";
		st.textContent = ".rsa-moved{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;padding:10px 12px;margin-bottom:10px;border:1px solid var(--aura-line,var(--border-color));border-radius:var(--aura-r-card,8px);background:var(--aura-hover,var(--control-bg))}.rsa-moved-text{flex:1 1 240px;min-width:0;overflow-wrap:anywhere}.rsa-moved-btn{min-height:36px}";
		document.head.appendChild(st);
	}
	function pointer(tries) {
		try {
			const route = frappe.get_route && frappe.get_route();
			if (!route || route[0] !== "List" || OLD_LISTS.indexOf(route[1]) < 0) return;
			const main = document.querySelector(".page-container:not([style*='display: none']) .layout-main-section, .layout-main-section");
			if (!main) { if (tries > 0) setTimeout(() => pointer(tries - 1), 300); return; }
			if (main.querySelector(".rsa-moved")) return;
			const box = document.createElement("div");
			box.className = "rsa-moved"; box.setAttribute("role", "note");
			styleOnce();
			const t = document.createElement("span");
			t.className = "rsa-moved-text";
			t.textContent = __("Conversations has moved: WhatsApp, Messenger, website chat and email now arrive in Conversations");
			const b = document.createElement("button");
			b.type = "button"; b.className = "btn btn-primary btn-sm rsa-moved-btn";
			b.textContent = __("Open Conversations");
			b.addEventListener("click", () => frappe.set_route("sales-inbox"));
			box.appendChild(t); box.appendChild(b);
			main.insertBefore(box, main.firstChild);
		} catch (err) { /* never break a page */ }
	}

	function check() {
		try {
			const route = frappe.get_route && frappe.get_route();
			if (route && route[0] === "List" && OLD_LISTS.indexOf(route[1]) >= 0 && STAFF.some(has)) pointer(12);
			if (!route || (route[0] !== "List" && route[0] !== "Form") || !MAP[route[1]]) return;
			if (STAFF.some(has) || !BUSINESS.some(has)) return;
			const target = MAP[route[1]].slice();
			if (route[0] === "Form" && route[2] && target[0] === "sales-inbox" && route[1] === "Sales Conversation") target.push(route[2]);
			frappe.set_route(...target);
		} catch (err) { /* never break a page */ }
	}
	window.rsa_conv_routes = { MAP, check };
	if (frappe.router && frappe.router.on) frappe.router.on("change", check);
	$(document).on("page-change", check);
	$(check);
})();
