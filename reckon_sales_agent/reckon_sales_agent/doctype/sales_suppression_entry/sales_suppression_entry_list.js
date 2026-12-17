// The list opens with the same name the sidebar uses, not the technical record type.
// This adds to the shared list settings from rsa_lists.js (intro line, hidden ID column); it never replaces them.
(function () {
	const settings = (frappe.listview_settings["Sales Suppression Entry"] = frappe.listview_settings["Sales Suppression Entry"] || {});
	const previousOnload = settings.onload;
	settings.onload = function (listview) {
		if (previousOnload) previousOnload.call(this, listview);
		listview.page.set_title(__("Do-not-contact list"));
	};
	settings.refresh = function (listview) {
		listview.page.set_title(__("Do-not-contact list"));
	};
})();
