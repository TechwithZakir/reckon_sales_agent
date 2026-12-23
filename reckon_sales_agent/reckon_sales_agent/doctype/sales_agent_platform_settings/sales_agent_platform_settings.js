// Show the exact address Google needs, so nobody has to build it by hand.
frappe.ui.form.on("Sales Agent Platform Settings", {
	refresh(frm) {
		const address = frappe.urllib.get_full_url("/api/method/reckon_sales_agent.api_v1_drive.oauth_callback");
		frm.set_df_property(
			"google_client_id",
			"description",
			__("In Google Cloud, add this under Authorised redirect URIs: {0}", [
				`<code>${frappe.utils.escape_html(address)}</code>`,
			])
		);
	},
});
