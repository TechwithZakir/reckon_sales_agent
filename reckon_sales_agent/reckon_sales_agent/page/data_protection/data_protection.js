frappe.pages["data-protection"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Data Protection"),
		single_column: true,
	});
	wrapper.page = page;
	wrapper.dp = new DataProtectionPage(page);
};

frappe.pages["data-protection"].on_page_show = function (wrapper) {
	wrapper.page && wrapper.page.set_title(__("Data Protection"));
	wrapper.dp && wrapper.dp.load();
};

const RSA_DP_API = "reckon_sales_agent.api_v1_dataprotection.";
const RSA_DP_STATUSES = ["Pending", "Deferred", "Rejected", "Approved", "Merged"];

class DataProtectionPage {
	constructor(page) {
		this.page = page;
		this.$body = $('<div class="rsa-dp"></div>').appendTo(page.main);
		// Keyboard users must see where they are: every field and button here gets a clear focus ring.
		if (!document.getElementById("rsa-dp-focus")) {
			$(`<style id="rsa-dp-focus">
				.rsa-dp { padding: 12px 0; max-width: 820px; }
				.rsa-dp :is(button, input, select, textarea, a):focus-visible { outline: 3px solid var(--aura-accent, var(--primary)); outline-offset: 2px; }
				.rsa-dp .checkbox { margin: 10px 0; }
				.rsa-dp .checkbox label { display: flex; gap: 8px; align-items: flex-start; line-height: 1.4; }
				.rsa-dp .checkbox input[type=checkbox] { margin-top: 3px; flex: none; }
				.rsa-dp .dp-days-grid { display: flex; flex-wrap: wrap; gap: 12px 16px; margin-top: 6px; }
				.rsa-dp .dp-days-grid label { display: flex; flex-direction: column; gap: 4px; margin: 0; font-weight: 400; }
				.rsa-dp .dp-days-grid .form-control { width: 96px; }
				.rsa-dp .dp-out { margin-top: 8px; }
			</style>`).appendTo(document.head);
		}
	}

	call(method, args, type) {
		return frappe.call({ method: RSA_DP_API + method, args: args || {}, type: type || "GET" });
	}

	load() {
		this.call("get_policy").then((r) => {
			this.data = r.message;
			this.render();
			this.loadLog();
		});
	}

	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}

	render() {
		const p = this.data.policy;
		const edit = this.data.can_edit;
		const dis = edit ? "" : "disabled";
		const days = RSA_DP_STATUSES.map(
			(s) => `<label>${this.esc(__(s))}
				<input type="number" min="1" max="3650" class="form-control input-sm dp-days" data-status="${s}"
				value="${this.esc(p.retention_days[s])}" ${dis}></label>`
		).join("");
		this.$body.html(`
			<p class="text-muted">${__("These are your own rules for contacting businesses you found. They are not legal advice: ask your lawyer to confirm them.")}</p>
			<h4>${__("Your rules")}</h4>
			<div class="form-group"><label>${__("Countries you may contact (one per line)")}</label>
				<textarea class="form-control dp-countries" rows="3" ${dis}>${this.esc(p.countries.join("\n"))}</textarea></div>
			<div class="form-group"><label>${__("Reason for contacting")}</label>
				<select class="form-control dp-basis" ${dis}>
					<option value="legitimate_interest">${__("Legitimate business interest")}</option>
					<option value="consent">${__("Only with their consent")}</option></select></div>
			<div class="form-group"><label>${__("When the contact looks like a person, not a company")}</label>
				<select class="form-control dp-route" ${dis}>
					<option value="allow">${__("Allow")}</option>
					<option value="review">${__("Warn me and ask for a check")}</option>
					<option value="block">${__("Do not allow")}</option></select></div>
			<div class="checkbox"><label><input type="checkbox" class="dp-block" ${dis}> ${__("Do not allow contact outside these countries")}</label></div>
			<div class="checkbox"><label><input type="checkbox" class="dp-notice" ${dis}> ${__("Remind me that the first message must say where we found their details and how to stop")}</label></div>
			<div class="form-group"><label>${__("How long to keep a prospect (days) before their contact details are erased")}</label><div class="dp-days-grid">${days}</div></div>
			<div class="form-group"><label>${__("First message notice (English)")}</label>
				<textarea class="form-control dp-nen" rows="3" ${dis}>${this.esc(p.notice_en)}</textarea></div>
			<div class="form-group"><label>${__("First message notice (Bangla)")}</label>
				<textarea class="form-control dp-nbn" rows="3" ${dis}>${this.esc(p.notice_bn)}</textarea></div>
			${edit ? `<button class="btn btn-primary btn-sm dp-save">${__("Save rules")}</button>` : `<p class="text-muted">${__("Only admins and managers can change these rules.")}</p>`}
			<hr>
			<h4>${__("Erase a person's data")}</h4>
			<p class="text-muted">${__("Removes the contact details from a prospect and keeps only a scrambled fingerprint so they are not added again. This cannot be undone.")}</p>
			<div class="form-group"><label>${__("Prospect ID")}</label><input class="form-control dp-id" ${dis}></div>
			<div class="form-group"><label>${__("Reason")}</label><input class="form-control dp-reason" maxlength="140" ${dis}></div>
			<div class="checkbox"><label><input type="checkbox" class="dp-full" ${dis}> ${__("The business is a person: also remove the name, website and address")}</label></div>
			<div class="form-group"><label>${__("Type the prospect ID again to confirm")}</label><input class="form-control dp-confirm" ${dis}></div>
			${edit ? `<button class="btn btn-danger btn-sm dp-erase">${__("Erase data")}</button>` : ""}
			<hr>
			<h4>${__("Delete a person's data")}</h4>
			<p class="text-muted">${__("Fill in one or more. We look only in your company and show how many records match, never their details.")}</p>
			<div class="form-group"><label>${__("Email")}</label><input class="form-control dp-p-email" ${dis}></div>
			<div class="form-group"><label>${__("Phone")}</label><input class="form-control dp-p-phone" ${dis}></div>
			<div class="form-group"><label>${__("Prospect ID")}</label><input class="form-control dp-p-id" ${dis}></div>
			<div class="form-group"><label>${__("Reason")}</label>
				<select class="form-control dp-p-reason" ${dis}>
					<option value="requested">${__("The person asked us to delete their data")}</option>
					<option value="wrong_person">${__("We kept the details by mistake")}</option>
					<option value="other">${__("Other")}</option></select></div>
			${edit ? `<button class="btn btn-default btn-sm dp-p-preview">${__("See what will be deleted")}</button>` : ""}
			<div class="dp-p-out dp-out" aria-live="polite"></div>
			<hr>
			<h4>${__("Check a prospect before contacting")}</h4>
			<div class="form-inline"><input class="form-control input-sm dp-check-id" placeholder="${__("Prospect ID")}">
				<button class="btn btn-default btn-sm dp-check">${__("Check")}</button></div>
			<div class="dp-check-out dp-out" aria-live="polite"></div>
			<hr>
			<h4>${__("Erasure log")}</h4>
			<div class="dp-log"></div>`);
		this.$body.find(".dp-basis").val(p.default_basis);
		this.$body.find(".dp-route").val(p.sole_trader_route);
		this.$body.find(".dp-block").prop("checked", !!p.block_out_of_scope);
		this.$body.find(".dp-notice").prop("checked", p.require_notice !== false);
		this.$body.find(".dp-save").on("click", () => this.save());
		this.$body.find(".dp-erase").on("click", () => this.erase());
		this.$body.find(".dp-check").on("click", () => this.check());
		this.$body.find(".dp-p-preview").on("click", () => this.personPreview());
	}

	personArgs() {
		const b = this.$body;
		return { email: b.find(".dp-p-email").val().trim(), phone: b.find(".dp-p-phone").val().trim(), prospect: b.find(".dp-p-id").val().trim() };
	}

	personPreview() {
		const args = this.personArgs();
		if (!args.email && !args.phone && !args.prospect) return frappe.show_alert({ message: __("Give an email address, a phone number or a prospect ID."), indicator: "orange" });
		this.call("get_person_erasure_preview", args).then((r) => {
			const m = r.message;
			const out = this.$body.find(".dp-p-out");
			if (!m.found) return out.html(`<p class="text-muted">${__("Nothing found for this person.")}</p>`);
			out.html(`<ul><li>${__("Prospects")}: ${m.prospects}</li><li>${__("Campaign members")}: ${m.campaign_members}</li>
				<li>${__("Research notes")}: ${m.research_notes}</li></ul>
				${m.in_crm ? `<p class="text-muted">${__("{0} of them are also in your CRM. Delete those there too.", [m.in_crm])}</p>` : ""}
				<p>${__("Only a scrambled fingerprint of the email and phone is kept, so this person is not added again. This cannot be undone.")}</p>
				<div class="form-inline"><input class="form-control input-sm dp-p-confirm" placeholder="${__("Type ERASE to confirm")}">
				<button class="btn btn-danger btn-sm dp-p-erase">${__("Delete this person's data")}</button></div>`);
			out.find(".dp-p-erase").on("click", () => {
				this.call("erase_person", { ...args, reason: this.$body.find(".dp-p-reason").val(), confirm: out.find(".dp-p-confirm").val().trim() }, "POST").then(() => {
					frappe.show_alert({ message: __("The data was deleted."), indicator: "green" });
					out.empty();
					this.$body.find(".dp-p-email, .dp-p-phone, .dp-p-id").val("");
					this.loadLog();
				});
			});
		});
	}

	save() {
		const b = this.$body;
		const retention = {};
		b.find(".dp-days").each(function () {
			retention[$(this).data("status")] = parseInt($(this).val(), 10) || 0;
		});
		const policy = {
			countries: b.find(".dp-countries").val().split("\n").map((x) => x.trim()).filter(Boolean),
			default_basis: b.find(".dp-basis").val(),
			sole_trader_route: b.find(".dp-route").val(),
			block_out_of_scope: b.find(".dp-block").is(":checked"),
			require_notice: b.find(".dp-notice").is(":checked"),
			retention_days: retention,
			notice_en: b.find(".dp-nen").val(),
			notice_bn: b.find(".dp-nbn").val(),
		};
		this.call("save_policy", { policy: JSON.stringify(policy) }, "POST").then(() => {
			frappe.show_alert({ message: __("Your rules are saved."), indicator: "green" });
			this.load();
		});
	}

	erase() {
		const b = this.$body;
		const id = b.find(".dp-id").val().trim();
		if (!id) return frappe.show_alert({ message: __("Enter the prospect ID."), indicator: "orange" });
		frappe.confirm(__("Erase the data of {0}? This cannot be undone.", [this.esc(id)]), () => {
			this.call(
				"erase_prospect",
				{
					prospect: id,
					reason: b.find(".dp-reason").val(),
					full: b.find(".dp-full").is(":checked") ? 1 : 0,
					confirm: b.find(".dp-confirm").val().trim(),
				},
				"POST"
			).then(() => {
				frappe.show_alert({ message: __("The data was erased."), indicator: "green" });
				b.find(".dp-id, .dp-reason, .dp-confirm").val("");
				this.loadLog();
			});
		});
	}

	check() {
		const id = this.$body.find(".dp-check-id").val().trim();
		if (!id) return frappe.show_alert({ message: __("Enter the prospect ID."), indicator: "orange" });
		this.call("get_outreach_check", { prospect: id, notice_ready: 0 }).then((r) => {
			const m = r.message;
			const label = { allow: __("OK to contact"), warn: __("Check before contacting"), block: __("Do not contact") }[m.action];
			const reasons = (m.reasons || []).concat(m.classification.reasons || []);
			this.$body.find(".dp-check-out").html(
				`<strong>${this.esc(label)}</strong><ul>${reasons.map((x) => `<li>${this.esc(__(x))}</li>`).join("")}</ul>`
			);
		});
	}

	loadLog() {
		this.call("get_erasure_log").then((r) => {
			const rows = r.message || [];
			const html = rows.length
				? `<table class="table table-bordered table-sm"><thead><tr><th>${__("When")}</th><th>${__("Kept (scrambled)")}</th><th>${__("Reason")}</th></tr></thead><tbody>` +
				  rows.map((x) => `<tr><td>${this.esc(frappe.datetime.str_to_user(String(x.when || "").slice(0, 19)))}</td><td>${this.esc(x.shown)}</td><td>${this.esc(x.reason)}</td></tr>`).join("") +
				  "</tbody></table>"
				: `<p class="text-muted">${__("No erasures yet.")}</p>`;
			this.$body.find(".dp-log").html(html);
		});
	}
}
