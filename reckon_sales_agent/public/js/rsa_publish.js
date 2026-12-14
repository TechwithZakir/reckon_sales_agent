/* Posting an approved picture: the "Post it" window and the list of posts.
 *
 * The rules are explained on screen in plain words. Nothing goes out from here by itself: a post is only prepared, and a
 * manager approves it. The exact text, channel and account that were approved are the only ones that can go out.
 */
(function () {
	"use strict";
	if (!window.frappe || !window.rsa_media) return;

	const M = window.rsa_media;
	const e = M.e;
	const API = "reckon_sales_agent.api_v1_inbox.";
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	const STATUS = {
		draft: [__("Draft"), "muted"],
		pending_approval: [__("Waiting for approval"), "warn"],
		approved: [__("Approved"), "ok"],
		scheduled: [__("Scheduled"), "ok"],
		publishing: [__("Being posted"), "warn"],
		published: [__("Posted"), "ok"],
		failed: [__("Did not work"), "bad"],
		cancelled: [__("Cancelled"), "muted"],
	};
	const CHANNELS = ["Facebook Page", "LinkedIn", "Instagram"];

	function badge(status) {
		const [label, tone] = STATUS[status] || [status || "", "muted"];
		return `<span class="rsa-media-badge ${e(tone)}">${e(label)}</span>`;
	}

	function rules(manager) {
		const lines = [
			__("Only an approved picture can be posted."),
			manager
				? __("You are a manager, so your choice here approves the post. It goes out at the time you choose.")
				: __("A manager has to approve the post first. It waits in the Approval Inbox and nothing goes out before that."),
			__("Only the exact text, place and account approved here can go out. If you change any of them, it needs approving again."),
			__("You can cancel a post at any time before it is posted."),
		];
		return `<ul class="rsa-media-notes" aria-label="${e(__("How posting works"))}">${lines.map((l) => `<li>${e(l)}</li>`).join("")}</ul>`;
	}

	// Opens the window for one approved picture version.
	function openPost(asset, revision, done) {
		const manager = M.canApprove();
		const d = new frappe.ui.Dialog({
			title: __("Post this picture"),
			fields: [
				{ fieldtype: "HTML", fieldname: "preview", options: `<img alt="" style="max-width:100%;max-height:200px;border-radius:8px" src="${e(M.fileUrl(asset))}">` },
				{ fieldtype: "HTML", fieldname: "rules", options: rules(manager) },
				{ fieldtype: "Select", fieldname: "channel", label: __("Where to post"), options: CHANNELS.join("\n"), default: CHANNELS[0], reqd: 1 },
				{ fieldtype: "Link", fieldname: "account", label: __("Which account"), options: "Sales Social Account", description: __("One of your connected accounts.") },
				{ fieldtype: "Small Text", fieldname: "caption", label: __("Post text"), reqd: 1 },
				{ fieldtype: "Data", fieldname: "link_url", label: __("Link to add (optional)") },
				{ fieldtype: "Data", fieldname: "alt_text", label: __("Describe the picture for people who cannot see it (optional)") },
			].concat(manager ? [
				{ fieldtype: "Select", fieldname: "when", label: __("When"), options: [__("As soon as possible"), __("At a time I choose")].join("\n"), default: __("As soon as possible") },
				{ fieldtype: "Datetime", fieldname: "scheduled_for", label: __("Date and time"), depends_on: "eval:doc.when==='" + __("At a time I choose") + "'" },
			] : []),
			primary_action_label: manager ? __("Approve and post") : __("Send for approval"),
			primary_action: (v) => {
				const later = manager && v.when === __("At a time I choose");
				if (later && !v.scheduled_for) {
					frappe.msgprint(__("Choose a date and time first."));
					return;
				}
				d.disable_primary_action();
				call("publish_asset", {
					asset, revision, channel: v.channel, account: v.account || "", caption: v.caption, link_url: v.link_url || "",
					alt_text: v.alt_text || "", scheduled_for: later ? v.scheduled_for : "",
				}, "POST").then((row) => {
					d.hide();
					const waiting = row && row.status === "pending_approval";
					frappe.show_alert({ message: waiting ? __("Sent for approval. Nothing is posted until a manager approves it.") : __("Done. You can follow it under “Posts”."), indicator: "green" });
					if (done) done(row);
				}).catch(() => d.enable_primary_action());
			},
		});
		d.show();
	}

	function row(p, manager) {
		return `<div class="rsa-media-job" data-post="${e(p.name)}">
			<div class="grow"><b>${e((p.caption || "").slice(0, 90))}</b>
				<div class="rsa-media-muted">${badge(p.status)} ${e(p.channel || "")}${p.scheduled_for ? " · " + e(frappe.datetime.str_to_user(p.scheduled_for)) : ""}${p.error ? " · " + e(p.error) : ""}</div></div>
			${manager && ["pending_approval", "approved", "scheduled", "draft"].includes(p.status) ? `<button class="btn btn-xs btn-default" data-cancel-post="${e(p.name)}">${e(__("Cancel"))}</button>` : ""}
		</div>`;
	}

	// The list of posts for the "Posts" tab.
	function mountPosts($el) {
		const manager = M.canApprove();
		const load = () =>
			call("list_posts", { limit: 30 }).then((r) => {
				if (!r || !r.available) {
					$el.html(`<div class="rsa-media-empty">${e(__("Posting is not switched on yet. Ask your Sales Agent administrator."))}</div>`);
					return;
				}
				$el.html(r.posts.length
					? `<div class="rsa-media-sec">${r.posts.map((p) => row(p, manager)).join("")}</div>`
					: `<div class="rsa-media-empty">${e(__("Nothing has been posted yet. Approve a picture, then use “Post it”."))}</div>`);
			});
		$el.off("click.rsapost").on("click.rsapost", "[data-cancel-post]", (ev) => {
			const name = ev.currentTarget.dataset.cancelPost;
			frappe.confirm(e(__("Cancel this post? It will not be sent.")), () =>
				call("decide_publication", { publication: name, decision: "reject" }, "POST").then(load));
		});
		return load();
	}

	window.rsa_publish = { API, STATUS, badge, openPost, mountPosts, row };
})();
