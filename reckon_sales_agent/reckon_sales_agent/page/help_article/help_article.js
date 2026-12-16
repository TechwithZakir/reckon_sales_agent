// Old address of the article editor. The editor now lives at #/help-center/article/<id> (the route "help-article" is read by
// Frappe as the Help Article record and opens its raw form). This stub only sends anyone who lands here to the new place.
(() => {
	frappe.pages["help-article"].on_page_load = function (wrapper) {
		frappe.ui.make_app_page({ parent: wrapper, title: __("Help article"), single_column: true });
	};
	frappe.pages["help-article"].on_page_show = function () {
		const route = frappe.get_route();
		frappe.set_route("help-center", "article", route[1] || "new");
	};
})();
