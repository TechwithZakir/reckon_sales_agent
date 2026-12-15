// Conversation settings: guided pages for the people who run the support desk (inboxes, teams, labels, quick replies,
// macros, rules, working hours, answer time, ratings, details, alerts). Built from public/js/conv/conv_settings.js.
// Wrapped in a closure: Desk evaluates page scripts in the global scope. The ?v= number changes with every release.
(() => {
	const V = "?v=20261215b";
	const A = "/assets/reckon_sales_agent/";
	const FILES = [A + "js/rsa_ui.js" + V + ".js", A + "css/rsa_ui.css" + V + ".css", A + "css/conv.css" + V + ".css", A + "js/conv/conv_i18n.js" + V + ".js", A + "js/conv/conv_api.js" + V + ".js", A + "js/conv/conv_settings.js" + V + ".js"];
	frappe.pages["conversation-settings"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Conversation settings"), single_column: true });
		page.add_inner_button(__("Conversations"), () => frappe.set_route("sales-inbox"));
		page.add_inner_button(__("Reports"), () => frappe.set_route("conversation-reports"));
		const $mount = $('<div class="cv-host"></div>').appendTo(page.main);
		wrapper.cvReady = new Promise((resolve) => frappe.require(FILES, () => { wrapper.cvs = new window.rsa_conv.ConvSettings(page, $mount); resolve(wrapper.cvs); }));
	};
	frappe.pages["conversation-settings"].on_page_show = (wrapper) => {
		const route = frappe.get_route();
		const id = route && route[1] ? decodeURIComponent(route[1]) : "inboxes";
		if (wrapper.cvReady) wrapper.cvReady.then((app) => { app.show(id); window.rsa_ui && rsa_ui.focusHeading(app.$root); });
	};
})();
