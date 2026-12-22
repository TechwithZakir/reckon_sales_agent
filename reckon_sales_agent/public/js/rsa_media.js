/* Media Studio helpers shared by the Media Studio page, the Video Studio and the Approval Inbox.
 *
 * Plain words only. No business identifier is sent from here: the server works it out from the signed-in person.
 * Pictures are shown through the server (asset_file), which reads them from the customer's Google Drive. Nothing in
 * this file holds a key, a Drive address or the picture itself.
 */
(function () {
	"use strict";
	if (!window.frappe) return;

	const API = "reckon_sales_agent.api_v1_media.";
	const FILE_URL = "/api/method/" + API + "asset_file";
	const VIDEO_URL = "/api/method/reckon_sales_agent.api_v1_video.video_file";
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
	// Where it will be used -> the shape that fits. The person can still change the shape by hand.
	const PRESETS = [
		["", __("Choose where you will use it (optional)"), ""],
		["feed_square", __("Facebook or Instagram post (square)"), "1:1"],
		["feed_tall", __("Facebook or Instagram post (tall)"), "4:5"],
		["story", __("Story, reel or WhatsApp status"), "9:16"],
		["linkedin", __("LinkedIn post or link preview"), "1.91:1"],
		["website", __("Website banner or video cover"), "16:9"],
	];
	const SHAPES = [
		["1:1", __("Square (feed post)")], ["4:5", __("Tall (feed post)")], ["9:16", __("Story or reel (full screen)")],
		["16:9", __("Wide (video cover, website)")], ["1.91:1", __("Link preview")],
	];

	const canApprove = () => frappe.session.user === "Administrator" || MANAGER_ROLES.some((r) => frappe.user.has_role(r));
	// Reads go as GET and writes as POST. frappe.xcall always posts, so it is never used for a read.
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	function badge(status) {
		const [label, tone] = APPROVAL[status] || [status || "", "muted"];
		return `<span class="rsa-media-badge ${e(tone)}">${e(label)}</span>`;
	}

	// A video is told by its type or file name, never only by the asset type, so it is never drawn as a picture.
	const isVideo = (a) => !!a && (a.asset_type === "video" || String(a.mime_type || "").indexOf("video/") === 0 || /\.(mp4|mov|webm)$/i.test(a.filename || ""));
	const isImage = (a) => !!a && !isVideo(a) && (a.asset_type === "image" || String(a.mime_type || "").indexOf("image/") === 0 || !a.mime_type);

	// revision is optional: without it the newest version is sent.
	function fileUrl(asset, download, revision, video) {
		return (video ? VIDEO_URL : FILE_URL) + "?asset=" + encodeURIComponent(asset) + (download ? "&download=1" : "") +
			(revision ? "&revision=" + encodeURIComponent(revision) : "");
	}

	// Shows older versions of one picture or video, each with Open and Download.
	function showVersions(asset, video) {
		return call("get_versions", { asset }).then((r) => {
			const rows = (r && r.versions) || [];
			const list = rows.map((v) => `<div class="rsa-media-version"><b>${e(__("Version {0}", [v.revision]))}</b>
				${Number(v.revision) === Number(r.current) ? `<span class="rsa-media-muted"> · ${e(__("Newest"))}</span>` : ""}
				${v.approval_status ? " " + badge(v.approval_status) : ""}
				<a class="btn btn-xs btn-default" target="_blank" rel="noopener noreferrer" href="${e(fileUrl(asset, false, v.revision, video))}">${e(__("Open"))}</a>
				<a class="btn btn-xs btn-default" href="${e(fileUrl(asset, true, v.revision, video))}">${e(__("Download"))}</a></div>`).join("");
			const d = new frappe.ui.Dialog({ title: __("All versions"), fields: [{ fieldtype: "HTML", fieldname: "list",
				options: list || `<div class="rsa-media-muted">${e(__("There is only one version."))}</div>` }] });
			d.show();
		});
	}

	function card(a, opts) {
		opts = opts || {};
		const notes = (a.quality_notes || []).slice(0, 3).map((n) => `<li>${e(n)}</li>`).join("");
		const decide = opts.decide && canApprove() && a.approval_status === "pending_approval";
		const approved = a.approval_status === "approved";
		return `<div class="rsa-media-card" data-asset="${e(a.name)}" data-revision="${e(a.revision || 1)}">
			${isVideo(a)
				? `<div class="rsa-media-thumb rsa-media-videotile"><video preload="metadata" muted playsinline controls
					aria-label="${e(__("Preview of your video"))}" src="${e(fileUrl(a.name, false, null, true))}#t=0.1"></video><span class="rsa-media-tag">${e(__("Video"))}</span></div>`
				: `<a class="rsa-media-thumb" href="${e(fileUrl(a.name))}" target="_blank" rel="noopener noreferrer"
				title="${e(__("Open the full picture"))}">
				<img data-rsa-img loading="lazy" alt="${e(a.filename || __("Generated picture"))}" src="${e(fileUrl(a.name))}">
			</a>`}
			<div class="rsa-media-meta">
				<div>${badge(a.approval_status)} <span class="rsa-media-muted">${e(__("Version {0}", [a.revision || 1]))}</span></div>
				<div class="rsa-media-name">${e(a.filename || "")}</div>
				${a.campaign ? `<div class="rsa-media-muted">${e(__("Campaign"))}: ${e(a.campaign)}</div>` : ""}
				${notes ? `<ul class="rsa-media-notes">${notes}</ul>` : ""}
				<div class="rsa-media-actions">
					<a class="btn btn-xs btn-default" href="${e(fileUrl(a.name, true, null, isVideo(a)))}">${e(__("Download"))}</a>
					${Number(a.revision || 1) > 1 ? `<button class="btn btn-xs btn-default" data-versions="1">${e(__("Versions"))}</button>` : ""}
					${decide ? `<button class="btn btn-xs btn-primary" data-decide="approve">${e(__("Approve"))}</button>
						<button class="btn btn-xs btn-default" data-decide="reject">${e(__("Reject"))}</button>` : ""}
					${opts.studio && !isVideo(a) ? `<button class="btn btn-xs btn-default" data-vary="1">${e(__("Make variations"))}</button>` : ""}
					${opts.studio && approved && !isVideo(a) ? `<button class="btn btn-xs btn-default" data-post="1">${e(__("Post it"))}</button>` : ""}
				</div>
			</div>
		</div>`;
	}

	// Approve or reject one version, with a comment. Rejecting needs a reason so the next try can be better.
	function decide(asset, revision, decision, done) {
		const approving = decision === "approve";
		const d = new frappe.ui.Dialog({
			title: approving ? __("Approve this picture?") : __("Reject this picture?"),
			fields: [
				{ fieldtype: "HTML", fieldname: "preview", options: `<img alt="" style="max-width:100%;max-height:260px;border-radius:8px" src="${e(fileUrl(asset))}">` },
				{ fieldtype: "Small Text", fieldname: "comment", label: approving ? __("Comment (optional)") : __("Why not? (the next try will use this)"), reqd: approving ? 0 : 1 },
			],
			primary_action_label: approving ? __("Approve") : __("Reject"),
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

	// The "waiting for approval" list. Used inside Media Studio.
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
		$el.on("click.rsaversions", "[data-versions]", (ev) => {
			const $c = $(ev.currentTarget).closest(".rsa-media-card");
			showVersions($c.data("asset"), $c.find("video").length > 0);
		});
		return load();
	}

	// Money in US dollars, written the same way everywhere ("$0.00", no stray space).
	const money = (n) => new Intl.NumberFormat(frappe.boot.lang || "en", { style: "currency", currency: "USD" }).format(Number(n) || 0);

	// A plain error shown right under the field that needs fixing; an empty message clears it.
	function fieldError($root, selector, message) {
		$root.find(".rsa-media-fielderr").remove();
		const $f = $root.find(selector).attr("aria-invalid", message ? "true" : "false");
		if (!message) return false;
		$f.after(`<div class="rsa-media-fielderr" role="alert">${e(message)}</div>`);
		$f.trigger("focus");
		return true;
	}

	// A picture that cannot be loaded (a test file, a file removed from Drive) shows a plain note with its name, not a
	// broken-image icon. Error events do not bubble, so one listener on the page catches them while still on the way down.
	if (!window.__rsaImgGuard) {
		window.__rsaImgGuard = true;
		document.addEventListener("error", (ev) => {
			const img = ev.target;
			if (!img || img.tagName !== "IMG" || !img.hasAttribute("data-rsa-img")) return;
			const note = document.createElement("div");
			note.className = "rsa-media-missing";
			const name = img.getAttribute("alt") || "";
			note.textContent = __("Picture cannot be shown") + (name ? ": " + name : "");
			img.replaceWith(note);
		}, true);
	}

	window.rsa_media = { money, fieldError, API, e, JOB, FINISHED, APPROVAL, PRESETS, SHAPES, badge, card, decide, call, canApprove, fileUrl, isVideo, isImage, showVersions, mountApprovals };
})();
