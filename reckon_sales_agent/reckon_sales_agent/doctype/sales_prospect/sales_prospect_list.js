// The list shows a small coloured pill for the qualification result. A prospect that has not been scored yet has no result:
// show nothing for it (the stock pill drew an empty dark badge).
// The list opens with the same name the sidebar uses, not the technical record type.
// This adds to the shared list settings from rsa_lists.js (intro line, hidden ID column); it never replaces them.
(function () {
	const settings = (frappe.listview_settings["Sales Prospect"] = frappe.listview_settings["Sales Prospect"] || {});
	const previousOnload = settings.onload;
	settings.onload = function (listview) {
		if (previousOnload) previousOnload.call(this, listview);
		listview.page.set_title(__("All leads and contacts"));
	};
	settings.refresh = function (listview) {
		listview.page.set_title(__("All leads and contacts"));
	};
	settings.formatters = Object.assign(settings.formatters || {}, {
		qualification_status(value) {
			if (!value) return "";
			const colour = { Qualified: "green", "Not Qualified": "red", "Needs Review": "orange" }[value] || "gray";
			return `<span class="indicator-pill ${colour} ellipsis"><span class="ellipsis">${frappe.utils.escape_html(__(value))}</span></span>`;
		},
	});

})();
