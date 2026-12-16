// Conversations: the support desk. A left menu, the list, the conversation and the customer's details.
// The screen is built from small files under public/js/conv/ (loaded below, in this order). Wrapped in a closure:
// Desk evaluates page scripts in the global scope. The ?v= number changes with every release so a browser never keeps
// an old copy of a script. The previous page is kept as sales_inbox_classic.js for one release and is not loaded.
(() => {
	const V = "?v=20261217g";
	const A = "/assets/reckon_sales_agent/";
	const FILES = [
		A + "js/rsa_ui.js" + V + ".js", A + "css/rsa_ui.css" + V + ".css", A + "css/conv.css" + V + ".css",
		A + "js/conv/conv_i18n.js" + V + ".js", A + "js/conv/conv_api.js" + V + ".js", A + "js/conv/conv_live.js" + V + ".js",
		A + "js/conv/conv_list.js" + V + ".js", A + "js/conv/conv_thread.js" + V + ".js", A + "js/conv/conv_composer.js" + V + ".js",
		A + "js/conv/conv_contact.js" + V + ".js", A + "js/conv/conv_app.js" + V + ".js",
	];

	// One file at a time, in order: loading them side by side let the app script run before the helpers it needs
	// (a blank page with "e is not a function" now and then).
	const inOrderRequire = (files, done) => { const next = (i) => (i >= files.length ? done() : frappe.require(files[i], () => next(i + 1))); next(0); };

	frappe.pages["sales-inbox"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Conversations"), single_column: true });
		page.add_inner_button(__("Reports"), () => frappe.set_route("conversation-reports"));
		if (frappe.user.has_role("Reckon Sales Agent Manager") || frappe.user.has_role("Reckon Sales Agent Admin") || frappe.user.has_role("System Manager")) {
			page.add_inner_button(__("Settings"), () => frappe.set_route("conversation-settings"));
			page.add_inner_button(__("Chat and channels"), () => frappe.set_route("conversation-inboxes"));
		}
		const $mount = $('<div class="cv-host"></div>').appendTo(page.main);
		$mount.html(`<div class="rsa-ui-empty" role="status"><p>${frappe.utils.escape_html(__("Loading"))}</p></div>`);
		wrapper.cvReady = new Promise((resolve) => {
			inOrderRequire(FILES, () => {
				$mount.empty();
				wrapper.conv = new window.rsa_conv.ConvApp(page, $mount);
				resolve(wrapper.conv);
			});
		});
	};
	// Deep link: /desk/sales-inbox/<conversation>
	frappe.pages["sales-inbox"].on_page_show = (wrapper) => {
		const route = frappe.get_route();
		const id = route && route[1] ? decodeURIComponent(route[1]) : null;
		if (wrapper.cvReady) wrapper.cvReady.then((app) => app.start(id));
	};
	frappe.pages["sales-inbox"].on_page_hide = (wrapper) => wrapper.conv && wrapper.conv.stop();
})();
