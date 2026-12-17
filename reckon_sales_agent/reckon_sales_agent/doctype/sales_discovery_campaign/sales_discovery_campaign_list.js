// The list opens with the same name the sidebar uses, not the technical record type.
frappe.listview_settings["Sales Discovery Campaign"] = {
	onload(listview) {
		listview.page.set_title(__("Lead searches"));
	},
	refresh(listview) {
		listview.page.set_title(__("Lead searches"));
	},
};
