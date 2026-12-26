/* Conversations: the one place that knows the server's function names and whether each is a read (GET) or a write (POST).
 *
 * Names follow docs/conversation-agent/design.md section 7. Reads must be sent as GET (frappe.xcall always posts, so it
 * is never used). The browser never sends a Company: the server works it out from the signed-in person.
 * Rows marked `soon` are functions this screen needs that the design does not list yet; they are asked of the lead and
 * the screen shows a plain "not ready yet" message if the server does not have them.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});

	const CORE = "api_v1_conversations", MSG = "api_v1_conversations_messages", CFG = "api_v1_conversations_config",
		REP = "api_v1_conversations_reports", DATA = "api_v1_conversations_data", INB = "api_v1_conversations_inboxes", AI = "api_v1_conversations_ai", CH = "api_channels";
	const G = "GET", P = "POST";

	// key: [module, function, http method, optional flag]
	const ENDPOINTS = {
		// core
		listConversations: [CORE, "list_conversations", G], getConversation: [CORE, "get_conversation", G],
		listMessages: [CORE, "list_messages", G], listChanges: [CORE, "list_changes", G], getCounts: [CORE, "get_counts", G],
		contactPanel: [CORE, "contact_panel", G],
		setStatus: [CORE, "set_status", P], setPriority: [CORE, "set_priority", P], handBack: [CORE, "hand_back", P], assign: [CORE, "assign", P], unassign: [CORE, "unassign", P],
		addLabel: [CORE, "add_label", P], removeLabel: [CORE, "remove_label", P], markRead: [CORE, "mark_read", P], markUnread: [CORE, "mark_unread", P],
		addContactNote: [CORE, "add_contact_note", P], setContactAttributes: [CORE, "set_contact_attributes", P],
		setContactBlocked: [CORE, "set_contact_blocked", P], deleteConversation: [CORE, "delete_conversation", P],
		startConversation: [CORE, "start_conversation", P, "soon"], mergeContacts: [CORE, "merge_contacts", P, "soon"],
		eraseContact: [CORE, "erase_contact", P, "soon"], getContactExport: [CORE, "export_contact", G],
		setContactConsent: [CORE, "set_contact_consent", P],
		// messages
		sendReply: [MSG, "send_reply", P], addNote: [MSG, "add_note", P], approveDraft: [MSG, "approve_draft", P],
		editDraft: [MSG, "edit_draft", P], discardDraft: [MSG, "discard_draft", P], retryDelivery: [MSG, "retry_delivery", P],
		runMacro: [MSG, "run_macro", P],
		listWhatsappTemplates: [MSG, "list_whatsapp_templates", G, "soon"], sendWhatsappTemplate: [MSG, "send_whatsapp_template", P, "soon"], refreshWhatsappTemplates: [MSG, "refresh_whatsapp_templates", P, "soon"], listCanned: [MSG, "list_canned", G],
		requestUpload: [MSG, "request_attachment_upload", P], confirmUpload: [MSG, "confirm_attachment", P],
		// the customer's sales orders (read only)
		getContactOrders: [DATA, "get_contact_orders", G, "soon"],
		// settings (config)
		listAgents: [CFG, "list_agents", G], setMyStatus: [CFG, "set_my_status", P],
		listLabels: [CFG, "list_labels", G], saveLabel: [CFG, "save_label", P], deleteLabel: [CFG, "delete_label", P],
		listTeams: [CFG, "list_teams", G], saveTeam: [CFG, "save_team", P], deleteTeam: [CFG, "delete_team", P],
		listCannedResponses: [CFG, "list_canned_responses", G], saveCannedResponse: [CFG, "save_canned_response", P], deleteCannedResponse: [CFG, "delete_canned_response", P],
		listMacros: [CFG, "list_macros", G], saveMacro: [CFG, "save_macro", P], deleteMacro: [CFG, "delete_macro", P],
		listRules: [CFG, "list_rules", G], saveRule: [CFG, "save_rule", P], deleteRule: [CFG, "delete_rule", P],
		listBusinessHours: [CFG, "list_business_hours", G], saveBusinessHours: [CFG, "save_business_hours", P], deleteBusinessHours: [CFG, "delete_business_hours", P],
		listSlaPolicies: [CFG, "list_sla_policies", G], saveSlaPolicy: [CFG, "save_sla_policy", P], deleteSlaPolicy: [CFG, "delete_sla_policy", P],
		listAttributes: [CFG, "list_attributes", G], saveAttribute: [CFG, "save_attribute", P], deleteAttribute: [CFG, "delete_attribute", P],
		listSavedViews: [CFG, "list_saved_views", G], saveSavedView: [CFG, "save_saved_view", P], deleteSavedView: [CFG, "delete_saved_view", P],
		getPrivacy: [CFG, "get_privacy_settings", G], savePrivacy: [CFG, "save_privacy_settings", P],
		getNotificationPrefs: [CFG, "get_notification_prefs", G], saveNotificationPrefs: [CFG, "save_notification_prefs", P],
		// inboxes (the channel side belongs to another screen; this one lists and edits the conversation side)
		listInboxes: [INB, "list_inboxes", G], getInbox: [INB, "get_inbox", G], saveInbox: [INB, "save_inbox", P],
		// WhatsApp connection (managers only; the server never sends a token)
		getWhatsapp: [CH, "whatsapp_connection", G], waDisconnect: [CH, "whatsapp_disconnect", P], waCheck: [CH, "whatsapp_check", P],
		// reports
		repOverview: [REP, "overview", G], repAgent: [REP, "by_agent", G], repTeam: [REP, "by_team", G], repLabel: [REP, "by_label", G],
		repChannel: [REP, "by_channel", G], repSla: [REP, "sla", G], repCsat: [REP, "csat", G], repAssistant: [REP, "assistant", G],
		repExport: [REP, "export_csv", G],
		// the support assistant's helper for people (copilot); the screen works without it
		aiSuggest: [AI, "suggest_reply", P], aiSummarize: [AI, "summarize", P], aiRewrite: [AI, "rewrite", P],
		aiTranslate: [AI, "translate", P], aiLabels: [AI, "suggest_labels", P],
	};

	class ConvError extends Error {
		constructor(message, info) { super(message); this.name = "ConvError"; Object.assign(this, info || {}); }
	}

	// The server's own plain sentence when it sent one; otherwise a safe generic one. Never a stack trace.
	function plainError(xhr) {
		try {
			const raw = xhr && xhr.responseJSON && xhr.responseJSON._server_messages;
			if (raw) {
				const first = JSON.parse(JSON.parse(raw)[0]);
				if (first && first.message) return String(first.message).replace(/<[^>]*>/g, "").slice(0, 300);
			}
		} catch (err) { /* fall through */ }
		return __("Something went wrong. Please try again.");
	}

	// Default transport: Frappe's own call, with the HTTP method the table says. Tests replace it with a fake server.
	function frappeTransport(method, args, http) {
		return new Promise((resolve, reject) => {
			frappe.call({
				method, args: args || {}, type: http, freeze: false, silent: true,
				callback: (r) => resolve(r && r.message),
				error: (xhr) => reject(new ConvError(plainError(xhr), { status: xhr && xhr.status, network: true })),
			});
		});
	}
	let transport = frappeTransport;

	// The server answers with `id`, `number`, `type`, `sender`, `delivery` and `at`; the screens read `name`, `display_id`, `message_type`,
	// `sender_type`, `delivery_status` and `sent_at`. This maps one to the other in one place (found on the sandbox 2026-12-14).
	function adapt(value, depth) {
		if (depth > 4 || value === null || typeof value !== "object") return value;
		if (Array.isArray(value)) { for (const v of value) adapt(v, depth + 1); return value; }
		if (value.id !== undefined && value.name === undefined) value.name = value.id;
		if (value.number !== undefined && value.display_id === undefined) value.display_id = value.number;
		if ("text" in value || "html" in value) {
			if (value.type !== undefined && value.message_type === undefined) value.message_type = value.type;
			if (value.sender !== undefined && value.sender_type === undefined) value.sender_type = value.sender;
			if (value.delivery !== undefined && value.delivery_status === undefined) value.delivery_status = value.delivery;
			if (value.at !== undefined && value.sent_at === undefined) value.sent_at = value.at;
			if (value.sender_user && value.sender_name === undefined) value.sender_name = value.sender_user;
		}
		for (const k of ["rows", "messages", "conversation", "contact", "items"]) if (value[k] && typeof value[k] === "object") adapt(value[k], depth + 1);
		return value;
	}

	function call(key, args) {
		const row = ENDPOINTS[key];
		if (!row) return Promise.reject(new ConvError(__("Something went wrong. Please try again.")));
		const clean = {};
		for (const k of Object.keys(args || {})) if (args[k] !== undefined) clean[k] = args[k];
		return Promise.resolve(transport(`reckon_sales_agent.${row[0]}.${row[1]}`, clean, row[2])).then((msg) => {
			if (msg && typeof msg === "object" && "ok" in msg) {
				if (!msg.ok) throw new ConvError(String(msg.error || __("Something went wrong. Please try again.")));
				return adapt(msg.data, 0);
			}
			return adapt(msg, 0);
		}, (err) => {
			if (err && err.network && row[3] === "soon" && (err.status === 404 || err.status === 500 || err.status === 403)) {
				throw new ConvError(__("This part is not ready yet. It will work after the next update."), { soon: true });
			}
			throw err;
		});
	}

	rc.api = { ENDPOINTS, call, adapt, ConvError, plainError, setTransport: (fn) => { transport = fn || frappeTransport; } };
	if (typeof module === "object" && module.exports) module.exports = rc.api;
})();
