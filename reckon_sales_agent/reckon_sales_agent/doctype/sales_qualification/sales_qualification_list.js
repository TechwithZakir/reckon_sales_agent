// The list opens with the same name the sidebar uses, not the technical record type.
frappe.listview_settings["Sales Qualification"] = {
	onload(listview) {
		listview.page.set_title(__("Lead scores"));
	},
	refresh(listview) {
		listview.page.set_title(__("Lead scores"));
	},
};
