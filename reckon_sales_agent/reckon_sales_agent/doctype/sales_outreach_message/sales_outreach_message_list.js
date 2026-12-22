frappe.listview_settings["Sales Outreach Message"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		const colors = { Draft: "orange", Approved: "blue", Sent: "green", "Dry Run": "gray", Failed: "red", Cancelled: "darkgrey" };
		return [__(doc.status), colors[doc.status] || "gray", `status,=,${doc.status}`];
	},
	// Messages are written by campaigns and automations, never by hand (manual bug C-04): no Add button, also not on an empty list.
	refresh(listview) {
		hide_add_button(listview);
	},
	onload(listview) {
		hide_add_button(listview);
		listview.page.add_action_item(__("Approve"), () => {
			const messages = listview.get_checked_items(true);
			if (!messages.length) return;
			frappe
				.call("reckon_sales_agent.api.approve_messages", { messages })
				.then(() => listview.refresh());
		});
	},
};

function hide_add_button(listview) {
	listview.can_create = false;
	if (listview.page && listview.page.btn_primary) listview.page.btn_primary.hide();
}
