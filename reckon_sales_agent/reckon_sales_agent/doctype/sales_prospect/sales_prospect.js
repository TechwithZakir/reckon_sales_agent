// The CRM change menu shows plain words; the app still sends the technical action names.
const CRM_CHANGES = {
	set_stage: __("Move to another stage"),
	set_deal_value: __("Set the deal value"),
	set_probability: __("Set the chance of winning"),
	set_close_date: __("Set the expected close date"),
	reassign: __("Give it to another person"),
	create_task: __("Add a task"),
	add_note: __("Add a note"),
};

frappe.ui.form.on("Sales Prospect", {
	refresh(frm) {
		if (frm.is_new()) return;
		const call = (method, args, message) =>
			frappe.call({ method: `reckon_sales_agent.api.${method}`, args, freeze: true }).then(() => {
				if (message) frappe.show_alert({ message, indicator: "green" });
				frm.reload_doc();
			});
		const frame_call = (v, key) => frappe.call({
			method: "reckon_sales_agent.api_crm.propose_for_prospect",
			args: { prospect: frm.doc.name, action: v.action, payload: JSON.stringify({ [key]: v.value }) }, freeze: true,
		}).then((r) => {
			const out = r.message || {};
			frappe.show_alert({ message: out.status === "Pending" ? __("Sent for approval") : __("Done"), indicator: "green" });
			frm.reload_doc();
		});
		const review = (action) =>
			call("review_prospects", { prospects: [frm.doc.name], action }, __("Prospect updated"));

		if (frm.doc.review_status !== "Approved") {
			frm.add_custom_button(__("Approve"), () => review("approve"), __("Review"));
		}
		frm.add_custom_button(__("CRM copilot"), () => frappe.call({ method: "reckon_sales_agent.api_conversations.copilot_summary", args: { prospect: frm.doc.name } })
			.then((r) => frappe.msgprint({ title: __("CRM copilot"), indicator: "blue", message: `<p>${frappe.utils.escape_html(r.message.summary)}</p><p><b>${__("Next step")}:</b> ${frappe.utils.escape_html(r.message.next_step)}</p>` })));
		frm.add_custom_button(__("Campaign history"), () => frappe.xcall("reckon_sales_agent.api_campaign_studio.recipient_timeline",
			{ prospect: frm.doc.name }).then((t) => {
			const e = frappe.utils.escape_html;
			frappe.msgprint({ title: __("Campaign history"), wide: true, indicator: t.temperature === "Hot" ? "red" : t.temperature === "Warm" ? "orange" : "blue",
				message: `<p><b>${e(__(t.temperature))}</b> · ${__("score")} ${t.score} · ${t.counts.sent} ${__("sent")}, ${t.counts.opened} ${__("opened")},
					${t.counts.clicked} ${__("clicked")}, ${t.counts.replied} ${__("replied")}</p>
					${t.timeline.slice().reverse().map((ev) => `<div>${e(ev.at.slice(0, 16))} · <b>${e(ev.label)}</b> · ${e(ev.channel)} ${ev.campaign ? "· " + e(ev.campaign) : ""}</div>`).join("")
					|| `<p>${__("This person has not been in a campaign yet.")}</p>`}` });
		}), __("CRM"));
		frm.add_custom_button(__("Propose CRM change"), () => frappe.prompt([
			{ fieldname: "action", fieldtype: "Select", label: __("Change"), reqd: 1,
			  options: Object.values(CRM_CHANGES).join("\n") },
			{ fieldname: "value", fieldtype: "Data", label: __("Value: stage, number, date, user email, task title or note text"), reqd: 1 },
		], (v) => {
			const action = Object.keys(CRM_CHANGES).find((k) => CRM_CHANGES[k] === v.action) || v.action;
			const key = { set_stage: "stage", set_deal_value: "value", set_probability: "probability", set_close_date: "date",
				reassign: "user", create_task: "title", add_note: "text" }[action];
			frame_call({ ...v, action }, key);
		}, __("Propose a CRM change"), __("Propose")), __("CRM"));
		frm.add_custom_button(__("Defer"), () => review("defer"), __("Review"));
		frm.add_custom_button(__("Reject"), () => review("reject"), __("Review"));
		frm.add_custom_button(
			__("Merge Into..."),
			() =>
				frappe.prompt(
					[{ fieldname: "target", label: __("Keep this prospect"), fieldtype: "Link",
					   options: "Sales Prospect", reqd: 1, default: frm.doc.possible_duplicate_of }],
					(v) =>
						call("review_prospects",
							{ prospects: [frm.doc.name], action: "merge", merge_into: v.target },
							__("Merged")),
					__("Merge duplicate")
				),
			__("Review")
		);

		if (frm.doc.website) {
			frm.add_custom_button(__("Research Website"), () =>
				call("research", { prospects: [frm.doc.name] }, __("Research queued"))
			);
		}
		frm.add_custom_button(__("Score Again"), () => call("qualify", { prospect: frm.doc.name }, __("Scored")));

		if (frm.doc.review_status === "Approved" && !frm.doc.crm_lead) {
			frm.add_custom_button(__("Create CRM Lead"), () =>
				call("sync_prospect", { prospect: frm.doc.name }, __("Synced to CRM"))
			).addClass("btn-primary");
		}
		if (frm.doc.crm_lead) {
			frm.add_custom_button(__("Open in CRM"), () =>
				window.open(`/crm/leads/${encodeURIComponent(frm.doc.crm_lead)}`, "_blank", "noopener")
			);
		}
		if (frm.doc.retention_until) {
			frm.dashboard.add_comment(
				__("Some fields came from a source that only allows keeping them until {0}. Research the website to confirm them.",
					[frappe.datetime.str_to_user(frm.doc.retention_until)]),
				"yellow",
				true
			);
		}
		if (frm.doc.possible_duplicate_of) {
			frm.dashboard.add_comment(
				__("Possible duplicate of {0}.", [frappe.utils.escape_html(frm.doc.possible_duplicate_of)]),
				"orange",
				true
			);
		}
	},
});
