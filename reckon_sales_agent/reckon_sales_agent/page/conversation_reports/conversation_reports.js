// Conversation reports: volume, answer times, rating, and the AI assistant, in plain words. Built from public/js/conv/conv_reports.js.
// Wrapped in a closure: Desk evaluates page scripts in the global scope. The ?v= number changes with every release.
(() => {
	const V = "?v=20261216a";
	const A = "/assets/reckon_sales_agent/";
	const FILES = [A + "js/rsa_ui.js" + V + ".js", A + "css/rsa_ui.css" + V + ".css", A + "css/conv.css" + V + ".css", A + "js/conv/conv_i18n.js" + V + ".js", A + "js/conv/conv_api.js" + V + ".js", A + "js/conv/conv_reports.js" + V + ".js"];
	frappe.pages["conversation-reports"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Conversation reports"), single_column: true });
		page.add_inner_button(__("Conversations"), () => frappe.set_route("sales-inbox"));
		const $mount = $('<div class="cv-host"></div>').appendTo(page.main);
		wrapper.cvReady = new Promise((resolve) => frappe.require(FILES, () => { wrapper.cvr = new window.rsa_conv.ConvReports(page, $mount); resolve(wrapper.cvr); }));
	};
	frappe.pages["conversation-reports"].on_page_show = (wrapper) => {
		if (wrapper.cvReady) wrapper.cvReady.then((app) => { app.show(); window.rsa_ui && rsa_ui.focusHeading(app.$root); });
	};
})();
