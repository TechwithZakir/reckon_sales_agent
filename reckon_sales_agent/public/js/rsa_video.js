/* Video Studio helpers. Builds on rsa_media.js (escaping, approval rules, badges) and adds the video endpoints.
 *
 * Plain words only. Nothing that identifies the business is sent from here: the server works it out from the signed-in
 * person. Videos play through the server (video_file), which reads them from the customer's Google Drive. Nothing in
 * this file holds a key, a Drive address or the video itself.
 */
(function () {
	"use strict";
	if (!window.frappe || !window.rsa_media) return;

	const M = window.rsa_media;
	const API = "reckon_sales_agent.api_v1_video.";
	const FILE_URL = "/api/method/" + API + "video_file";
	const e = M.e;

	const JOB = {
		queued: __("Waiting to start"),
		storyboard_review: __("Plan ready for your review"),
		generating_scenes: __("Creating the scenes"),
		voice: __("Recording the voiceover"),
		assembling: __("Putting the video together"),
		quality_check: __("Checking quality"),
		needs_review: __("Ready for your review"),
		uploading: __("Saving to Google Drive"),
		completed: __("Done"),
		failed: __("Did not work"),
		cancelled: __("Stopped"),
	};
	const SCENE = {
		pending: __("Waiting"),
		queued: __("Waiting"),
		generating: __("Creating"),
		running: __("Creating"),
		done: __("Ready"),
		completed: __("Ready"),
		failed: __("Did not work"),
	};
	const FINISHED = ["needs_review", "completed", "failed", "cancelled"];

	// Video calls go to the video endpoints; approving a finished video goes through the existing media approval.
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	function fileUrl(asset, download) {
		return FILE_URL + "?asset=" + encodeURIComponent(asset) + (download ? "&download=1" : "");
	}

	function seconds(n) {
		return __("{0} seconds", [Math.round((Number(n) || 0) * 10) / 10]);
	}

	// The video asset a finished job points to (the server sends its name only, never a Drive address).
	function assetOf(job) {
		const a = (job && (job.asset || (job.assets && job.assets[0]))) || null;
		return a && typeof a === "object" ? a.name : a;
	}

	function player(asset) {
		return `<video class="rsa-video-player" controls preload="metadata" playsinline
			aria-label="${e(__("Preview of your video"))}" src="${e(fileUrl(asset))}"></video>`;
	}

	// Approve or reject a finished video, through the existing approval (a manager decides).
	function decide(asset, revision, decision, done) {
		const approving = decision === "approve";
		const d = new frappe.ui.Dialog({
			title: approving ? __("Approve this video?") : __("Do not approve this video?"),
			fields: [
				{ fieldtype: "HTML", fieldname: "preview", options: player(asset) },
				{ fieldtype: "Small Text", fieldname: "comment", label: approving ? __("Comment (optional)") : __("Why not? (the next try will use this)"), reqd: approving ? 0 : 1 },
			],
			primary_action_label: approving ? __("Approve") : __("Do not approve"),
			primary_action: (values) => {
				d.disable_primary_action();
				M.call("decide_approval", { asset, revision, decision, comment: values.comment || "" }, "POST")
					.then(() => {
						d.hide();
						frappe.show_alert({ message: approving ? __("Approved. Nothing is posted until you choose to.") : __("Saved. This video will not be used."), indicator: approving ? "green" : "orange" });
						if (done) done();
					})
					.catch(() => d.enable_primary_action());
			},
		});
		d.show();
	}

	function card(a, opts) {
		opts = opts || {};
		const can = opts.decide && M.canApprove() && a.approval_status === "pending_approval";
		return `<div class="rsa-video-card" data-asset="${e(a.name)}" data-revision="${e(a.revision || 1)}">
			${player(a.name)}
			<div class="rsa-media-meta">
				<div>${M.badge(a.approval_status)} <span class="rsa-media-muted">${e(__("Version {0}", [a.revision || 1]))}</span></div>
				<div class="rsa-media-name">${e(a.filename || "")}</div>
				${a.campaign ? `<div class="rsa-media-muted">${e(__("Campaign"))}: ${e(a.campaign)}</div>` : ""}
				<div class="rsa-media-actions">
					<a class="btn btn-xs btn-default" href="${e(fileUrl(a.name, true))}">${e(__("Download"))}</a>
					${can ? `<button class="btn btn-xs btn-primary" data-decide="approve">${e(__("Approve"))}</button>
						<button class="btn btn-xs btn-default" data-decide="reject">${e(__("Do not approve"))}</button>` : ""}
					${opts.studio && a.approval_status === "approved" ? `<button class="btn btn-xs btn-default" data-size="1">${e(__("Make another size"))}</button>` : ""}
				</div>
			</div>
		</div>`;
	}

	window.rsa_video = { API, JOB, SCENE, FINISHED, call, fileUrl, seconds, assetOf, player, decide, card };
})();
