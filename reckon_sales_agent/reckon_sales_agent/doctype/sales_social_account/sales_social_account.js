frappe.ui.form.on("Sales Social Account", {
	refresh(frm) {
		frm.set_intro(__("Connect your Facebook Page, Instagram account or LinkedIn page here. The easy way is the Connect button on the Integrations page. If you enter the details yourself, you need the account\u2019s ID number and its access key. The key is kept safe and is never shown again."), "blue");
		if (frm.doc.last_error && !frm.is_new()) frm.set_df_property("last_error", "description", __("This is the platform's own message, so it can sound technical. Press Check Connection, or connect the account again."));
		if (frm.doc.last_error && !frm.is_new()) frm.dashboard.set_headline_alert(__("This account could not be reached. Press Check Connection, or connect it again from the Integrations page."), "red");
		if (frm.is_new()) return;
		frm.add_custom_button(__("Check Connection"), () =>
			frappe.call({ method: "reckon_sales_agent.api.check_social_account", args: { account: frm.doc.name }, freeze: true })
				.then((r) => { frappe.show_alert({ message: __("Connected: {0}", [r.message]), indicator: "green" }); frm.reload_doc(); }));
	},
});
