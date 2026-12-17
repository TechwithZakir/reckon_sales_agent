// The list opens with the same name the sidebar uses, not the technical record type.
frappe.listview_settings["Sales Campaign Member"] = {
	onload(listview) {
		listview.page.set_title(__("People in campaigns"));
	},
	refresh(listview) {
		listview.page.set_title(__("People in campaigns"));
	},
};
