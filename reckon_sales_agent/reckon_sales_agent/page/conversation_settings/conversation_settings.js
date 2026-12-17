// Conversation settings: guided pages for the people who run the support desk (inboxes, teams, labels, quick replies,
// macros, rules, working hours, answer time, ratings, details, alerts). Built from public/js/conv/conv_settings.js.
// Wrapped in a closure: Desk evaluates page scripts in the global scope. The ?v= number changes with every release.
(() => {
	const V = "?v=20261217j";
	const A = "/assets/reckon_sales_agent/";
	const FILES = [A + "js/rsa_ui.js" + V + ".js", A + "css/rsa_ui.css" + V + ".css", A + "css/conv.css" + V + ".css", A + "js/conv/conv_i18n.js" + V + ".js", A + "js/conv/conv_api.js" + V + ".js", A + "js/conv/conv_settings.js" + V + ".js"];
	// One file at a time, in order: loading them side by side let the app script run before the helpers it needs
	// (a blank page with "e is not a function" now and then).
	const inOrderRequire = (files, done) => { const next = (i) => (i >= files.length ? done() : frappe.require(files[i], () => next(i + 1))); next(0); };

	frappe.pages["conversation-settings"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Conversation settings"), single_column: true });
		page.add_inner_button(__("Conversations"), () => frappe.set_route("sales-inbox"));
		page.add_inner_button(__("Reports"), () => frappe.set_route("conversation-reports"));
		const $mount = $('<div class="cv-host"></div>').appendTo(page.main);
		wrapper.cvReady = new Promise((resolve) => inOrderRequire(FILES, () => { wrapper.cvs = new window.rsa_conv.ConvSettings(page, $mount); resolve(wrapper.cvs); }));
	};
	frappe.pages["conversation-settings"].on_page_show = (wrapper) => {
		const route = frappe.get_route();
		const id = route && route[1] ? decodeURIComponent(route[1]) : "inboxes";
		if (wrapper.cvReady) wrapper.cvReady.then((app) => { app.show(id); window.rsa_ui && rsa_ui.focusHeading(app.$root); });
	};
})();
