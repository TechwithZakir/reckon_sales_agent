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
		fitColumns(listview);
		addReadinessActions(listview);
		refreshNumbers(listview);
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
		crm_readiness(value, df, doc) {
			if (!value) return "";
			const colour = { "Ready for CRM": "green", "Follow up": "orange", "Already in CRM": "blue", "Do not contact": "red" }[value] || "gray";
			const why = doc && doc.readiness_reason ? __(doc.readiness_reason) : "";
			return `<span class="indicator-pill ${colour} ellipsis" title="${frappe.utils.escape_html(why)}"><span class="ellipsis">${frappe.utils.escape_html(__(value))}</span></span>`;
		},
	});
	settings.add_fields = [...new Set([...(settings.add_fields || []), "readiness_reason"])];

	// With this many columns the stock equal widths cut names and pills off: give text more room than numbers.
	function fitColumns(listview) {
		listview.page.wrapper.addClass("rsa-prospect-list");
		if (document.getElementById("rsa-prospect-list-style")) return;
		const row = ".rsa-prospect-list :is(.list-row-head, .list-row) .level-left > .list-row-col";
		$("<style id='rsa-prospect-list-style'>")
			.text(`${row} { flex: 1.3 1 0%; } ${row}.text-right { flex: 0.75 1 0%; } ${row}.list-subject { flex: 2.4 1 0%; }`)
			.appendTo(document.head);
	}

	// Recalculate the campaign numbers when the page opens; reload the rows only if something changed.
	function refreshNumbers(listview) {
		frappe.call({ method: "reckon_sales_agent.api_v1_readiness.refresh", type: "POST" }).then((r) => {
			if (r.message && r.message.changed) listview.refresh();
		});
	}

	function addReadinessActions(listview) {
		const e = (value) => frappe.utils.escape_html(String(value || ""));

		listview.page.add_inner_button(__("Ready for CRM"), () => {
			listview.filter_area.add([["Sales Prospect", "crm_readiness", "=", "Ready for CRM"]]);
		});

		listview.page.add_actions_menu_item(__("Move to CRM"), () => {
			const chosen = listview.get_checked_items();
			if (!chosen.length) return;
			const notReady = chosen.filter((row) => row.crm_readiness !== "Ready for CRM").length;
			let question = __("Add {0} selected to the CRM?", [chosen.length]);
			if (notReady) question += "<br><br>" + __("{0} of them are not marked Ready for CRM.", [notReady]);
			frappe.confirm(question, () => {
				frappe.call({
					method: "reckon_sales_agent.api_v1_readiness.move_to_crm",
					args: { prospects: chosen.map((row) => row.name) }, freeze: true,
				}).then((r) => {
					const out = r.message || { moved: [], skipped: [] };
					const left = out.skipped.map((row) => `<li>${e(row.business_name)}: ${e(row.reason)}</li>`).join("");
					frappe.msgprint({
						title: __("Move to CRM"), indicator: out.moved.length ? "green" : "orange",
						message: `<p>${__("{0} added to the CRM.", [out.moved.length])}</p>` + (left ? `<p>${__("Not added:")}</p><ul>${left}</ul>` : ""),
					});
					listview.clear_checked_items();
					listview.refresh();
				});
			});
		});

		listview.page.add_menu_item(__("Show possible duplicates"), () => {
			frappe.call({ method: "reckon_sales_agent.api_v1_readiness.list_duplicates", type: "GET", freeze: true }).then((r) => {
				const groups = r.message || [];
				const same = { email: __("Same email"), "phone number": __("Same phone number"), name: __("Same name") };
				const body = groups.map((group) => `<p><b>${e(same[group.same])}</b><br>` + group.records.map((row) =>
					`<a href="/desk/sales-prospect/${encodeURIComponent(row.name)}">${e(row.business_name)}</a>`).join("<br>") + "</p>").join("");
				frappe.msgprint({
					title: __("Possible duplicates"), wide: true,
					message: body ? `<p class="text-muted">${__("Nothing has been changed. Open a record to merge or reject it.")}</p>${body}`
						: __("No possible duplicates found."),
				});
			});
		});
	}
})();
