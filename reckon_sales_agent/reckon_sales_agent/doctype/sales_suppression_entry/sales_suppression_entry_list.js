// The list opens with the same name the sidebar uses, not the technical record type.
frappe.listview_settings["Sales Suppression Entry"] = {
	onload(listview) {
		listview.page.set_title(__("Do-not-contact list"));
	},
	refresh(listview) {
		listview.page.set_title(__("Do-not-contact list"));
	},
};
