// Conversation reports: volume, answer times, rating, and the AI assistant, in plain words. Built from public/js/conv/conv_reports.js.
// Wrapped in a closure: Desk evaluates page scripts in the global scope. The ?v= number changes with every release.
(() => {
	const V = "?v=20261217g";
	const A = "/assets/reckon_sales_agent/";
	const FILES = [A + "js/rsa_ui.js" + V + ".js", A + "css/rsa_ui.css" + V + ".css", A + "css/conv.css" + V + ".css", A + "js/conv/conv_i18n.js" + V + ".js", A + "js/conv/conv_api.js" + V + ".js", A + "js/conv/conv_reports.js" + V + ".js"];
	// One file at a time, in order: loading them side by side let the app script run before the helpers it needs
	// (a blank page with "e is not a function" now and then).
	const inOrderRequire = (files, done) => { const next = (i) => (i >= files.length ? done() : frappe.require(files[i], () => next(i + 1))); next(0); };

	frappe.pages["conversation-reports"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Conversation reports"), single_column: true });
		page.add_inner_button(__("Conversations"), () => frappe.set_route("sales-inbox"));
		const $mount = $('<div class="cv-host"></div>').appendTo(page.main);
		wrapper.cvReady = new Promise((resolve) => inOrderRequire(FILES, () => { wrapper.cvr = new window.rsa_conv.ConvReports(page, $mount); resolve(wrapper.cvr); }));
	};
	frappe.pages["conversation-reports"].on_page_show = (wrapper) => {
		if (wrapper.cvReady) wrapper.cvReady.then((app) => { app.show(); window.rsa_ui && rsa_ui.focusHeading(app.$root); });
	};
})();
