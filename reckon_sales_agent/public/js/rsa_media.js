/* Media Studio helpers shared by the Media Studio page and the Approval Inbox section.
 *
 * Plain words only. No business identifier is sent from here: the server works it out from the signed-in person.
 * Pictures are shown through the server (asset_file), which reads them from the customer's Google Drive. Nothing in
 * this file holds a token, a Drive address or the picture itself.
 */
(function () {
	"use strict";
	if (!window.frappe) return;

	const API = "reckon_sales_agent.api_v1_media.";
	const FILE_URL = "/api/method/" + API + "asset_file";
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

	const APPROVAL = {
		draft: [__("Draft"), "muted"],
		pending_approval: [__("Waiting for approval"), "warn"],
		approved: [__("Approved"), "ok"],
		rejected: [__("Not approved"), "bad"],
	};
	const JOB = {
		queued: __("Waiting to start"),
		generating: __("Creating"),
		quality_check: __("Checking quality"),
		needs_review: __("Ready for your review"),
		uploading: __("Saving to Google Drive"),
		completed: __("Done"),
		failed: __("Did not work"),
		cancelled: __("Stopped"),
	};
	const FINISHED = ["needs_review", "completed", "failed", "cancelled"];
	const MANAGER_ROLES = ["Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser", "System Manager"];

	const canApprove = () => frappe.session.user === "Administrator" || MANAGER_ROLES.some((r) => frappe.user.has_role(r));
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	function badge(status) {
		const [label, tone] = APPROVAL[status] || [status || "", "muted"];
		return `<span class="rsa-media-badge ${e(tone)}">${e(label)}</span>`;
	}

	function fileUrl(asset, download) {
		return FILE_URL + "?asset=" + encodeURIComponent(asset) + (download ? "&download=1" : "");
	}

	function card(a, opts) {
		opts = opts || {};
		const notes = (a.quality_notes || []).slice(0, 3).map((n) => `<li>${e(n)}</li>`).join("");
		const decide = opts.decide && canApprove() && a.approval_status === "pending_approval";
		return `<div class="rsa-media-card" data-asset="${e(a.name)}" data-revision="${e(a.revision || 1)}">
			<a class="rsa-media-thumb" href="${e(fileUrl(a.name))}" target="_blank" rel="noopener noreferrer"
				title="${e(__("Open the full picture"))}">
				<img loading="lazy" alt="${e(a.filename || __("Generated picture"))}" src="${e(fileUrl(a.name))}">
			</a>
			<div class="rsa-media-meta">
				<div>${badge(a.approval_status)} <span class="rsa-media-muted">${e(__("Version {0}", [a.revision || 1]))}</span></div>
				<div class="rsa-media-name">${e(a.filename || "")}</div>
				${a.campaign ? `<div class="rsa-media-muted">${e(__("Campaign"))}: ${e(a.campaign)}</div>` : ""}
				${notes ? `<ul class="rsa-media-notes">${notes}</ul>` : ""}
				<div class="rsa-media-actions">
					<a class="btn btn-xs btn-default" href="${e(fileUrl(a.name, true))}">${e(__("Download"))}</a>
					${decide ? `<button class="btn btn-xs btn-primary" data-decide="approve">${e(__("Approve"))}</button>
						<button class="btn btn-xs btn-default" data-decide="reject">${e(__("Do not approve"))}</button>` : ""}
				</div>
			</div>
		</div>`;
	}

	// Approve or reject one version, with a comment. Rejecting needs a reason so the next try can be better.
	function decide(asset, revision, decision, done) {
		const approving = decision === "approve";
		const d = new frappe.ui.Dialog({
			title: approving ? __("Approve this picture?") : __("Do not approve this picture?"),
			fields: [
				{ fieldtype: "HTML", fieldname: "preview", options: `<img alt="" style="max-width:100%;max-height:260px;border-radius:8px" src="${e(fileUrl(asset))}">` },
				{ fieldtype: "Small Text", fieldname: "comment", label: approving ? __("Comment (optional)") : __("Why not? (the next try will use this)"), reqd: approving ? 0 : 1 },
			],
			primary_action_label: approving ? __("Approve") : __("Do not approve"),
			primary_action: (values) => {
				d.disable_primary_action();
				call("decide_approval", { asset, revision, decision, comment: values.comment || "" }, "POST")
					.then(() => {
						d.hide();
						frappe.show_alert({ message: approving ? __("Approved.") : __("Saved. This picture will not be used."), indicator: approving ? "green" : "orange" });
						if (done) done();
					})
					.catch(() => d.enable_primary_action());
			},
		});
		d.show();
	}

	// The "waiting for approval" list. Used inside Media Studio and, unchanged, inside the Approval Inbox.
	function mountApprovals($el, onChange) {
		const load = () =>
			call("approval_inbox").then((rows) => {
				rows = rows || [];
				$el.html(
					rows.length
						? `<div class="rsa-media-grid">${rows.map((a) => card(a, { decide: true })).join("")}</div>`
						: `<div class="rsa-media-empty">${e(__("Nothing is waiting for your approval."))}</div>`
				);
			});
		$el.off("click.rsamedia").on("click.rsamedia", "[data-decide]", (ev) => {
			const $c = $(ev.currentTarget).closest(".rsa-media-card");
			decide($c.data("asset"), Number($c.data("revision")) || 1, ev.currentTarget.dataset.decide, () => {
				load();
				if (onChange) onChange();
			});
		});
		return load();
	}

	window.rsa_media = { API, e, JOB, FINISHED, APPROVAL, badge, card, decide, call, canApprove, fileUrl, mountApprovals };
})();
