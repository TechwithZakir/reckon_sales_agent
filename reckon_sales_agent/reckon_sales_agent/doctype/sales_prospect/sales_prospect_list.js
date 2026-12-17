// The list shows a small coloured pill for the qualification result. A prospect that has not been scored yet has no result:
// show nothing for it (the stock pill drew an empty dark badge).
frappe.listview_settings["Sales Prospect"] = {
	// The list opens with the same name the sidebar uses, not the technical record type.
	onload(listview) {
		listview.page.set_title(__("All leads and contacts"));
	},
	refresh(listview) {
		listview.page.set_title(__("All leads and contacts"));
	},
	formatters: {
		qualification_status(value) {
			if (!value) return "";
			const colour = { Qualified: "green", "Not Qualified": "red", "Needs Review": "orange" }[value] || "gray";
			return `<span class="indicator-pill ${colour} ellipsis"><span class="ellipsis">${frappe.utils.escape_html(__(value))}</span></span>`;
		},
	},
};
