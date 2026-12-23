// Approval Inbox: everything waiting for a person's decision, in one place. Pictures, videos, pictures brought back from
// Canva, agent runs that paused for approval, and posts waiting to go out. Only admins and managers decide.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const V = "?v=20261223c";
	const ASSETS = "/assets/reckon_sales_agent/";
	frappe.pages["approval-inbox"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Approval Inbox"), single_column: true });
		page.add_inner_button(__("Media Studio"), () => frappe.set_route("media-studio"));
		// One at a time: the helpers after rsa_media.js do nothing if it has not run yet.
		frappe.require(ASSETS + "js/rsa_media.js" + V + ".js", () => frappe.require([ASSETS + "js/rsa_video.js" + V + ".js", ASSETS + "js/rsa_publish.js" + V + ".js", ASSETS + "css/rsa_media.css" + V + ".css"], () => {
			wrapper.inbox = new ApprovalInbox(page);
			wrapper.inbox.load();
		}));
	};
	frappe.pages["approval-inbox"].on_page_show = (wrapper) => wrapper.inbox && wrapper.inbox.load();

	const API = "reckon_sales_agent.api_v1_inbox.";
	const M = () => window.rsa_media;
	const P = () => window.rsa_publish;
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	class ApprovalInbox {
		constructor(page) {
			this.page = page;
			this.$root = $('<div class="rsa-media rsa-inbox"></div>').appendTo(page.main);
			this.$root.on("click", "[data-act]", (ev) => this.act(ev.currentTarget));
			// Pictures and Canva returns use the picture approval window, videos the video one. Both go to the same approval.
			this.$root.on("click", "[data-decide]", (ev) => {
				const $c = $(ev.currentTarget).closest(".rsa-media-card, .rsa-video-card");
				const decide = $c.hasClass("rsa-video-card") ? window.rsa_video.decide : M().decide;
				decide($c.data("asset"), Number($c.data("revision")) || 1, ev.currentTarget.dataset.decide, () => this.load());
			});
			this.state = "loading";
			this.render();
		}

		load() {
			if (!M().canApprove()) {
				this.state = "denied";
				return this.render();
			}
			this.state = this.data ? "ready" : "loading";
			this.render();
			return call("get_inbox").then(
				(data) => {
					this.data = data;
					this.state = "ready";
					this.render();
				},
				() => {
					this.state = "error";
					this.render();
				}
			);
		}

		total() {
			const d = this.data || {};
			return ["pictures", "videos", "canva", "runs", "posts"].reduce((n, k) => n + (d[k] || []).length, 0);
		}

		render() {
			const e = M().e;
			const head = `<div class="rsa-inbox-head"><h2 tabindex="-1" class="rsa-inbox-title">${e(__("Waiting for your decision"))}${this.state === "ready" ? `<span class="rsa-inbox-count" aria-label="${e(__("{0} waiting", [this.total()]))}">${e(this.total())}</span>` : ""}</h2>
				<button class="btn btn-xs btn-default" data-act="refresh">${e(__("Refresh"))}</button></div>`;
			let body = "";
			if (this.state === "denied") body = `<div class="rsa-media-empty">${e(__("Ask a Sales Agent admin or manager to do this."))}</div>`;
			else if (this.state === "loading") body = `<div class="rsa-media-empty" role="status">${e(__("Loading…"))}</div>`;
			else if (this.state === "error") body = `<div class="rsa-inbox-error" role="alert">${e(__("The list could not be loaded."))} <button class="btn btn-xs btn-default" data-act="refresh">${e(__("Try again"))}</button></div>`;
			else if (!this.total()) body = `<div class="rsa-media-empty">${e(__("Nothing is waiting for you. New items appear here when they are ready."))}</div>${this.missing()}`;
			else body = this.missing() + this.sections();
			this.$root.html(head + `<div class="rsa-inbox-body" aria-live="polite">${body}</div>`);
		}

		missing() {
			const e = M().e;
			const names = { runs: __("Agent runs"), posts: __("Posts") };
			const gone = ((this.data || {}).unavailable || []).filter((k) => names[k]);
			return gone.length ? `<div class="rsa-media-note">${e(__("Not shown yet: {0}. They appear here once they are switched on.", [gone.map((k) => names[k]).join(", ")]))}</div>` : "";
		}

		section(title, rows, draw) {
			const e = M().e;
			if (!rows || !rows.length) return "";
			return `<section class="rsa-media-sec" aria-label="${e(title)}"><h3>${e(title)} <span class="rsa-media-muted">${e(rows.length)}</span></h3>${draw(rows)}</section>`;
		}

		sections() {
			const d = this.data;
			const grid = (rows, card) => `<div class="rsa-media-grid">${rows.map(card).join("")}</div>`;
			const e = M().e;
			return [
				this.section(__("Pictures"), d.pictures, (rows) => grid(rows, (a) => M().card(a, { decide: true }))),
				this.section(__("Videos"), d.videos, (rows) => grid(rows, (a) => window.rsa_video.card(a, { decide: true }))),
				this.section(__("Brought back from Canva"), d.canva, (rows) => `<div class="rsa-media-muted">${e(__("These are new versions made in Canva. Your original is untouched."))}</div>` + grid(rows, (a) => M().card(a, { decide: true }))),
				this.section(__("Agent runs"), d.runs, (rows) => rows.map((r) => this.runRow(r)).join("")),
				this.section(__("Posts"), d.posts, (rows) => rows.map((p) => this.postRow(p)).join("")),
			].join("");
		}

		runRow(r) {
			const e = M().e;
			return `<div class="rsa-inbox-item" data-run="${e(r.name)}">
				<div class="grow"><b>${e((r.objective || __("An agent run")).slice(0, 120))}</b>
					<div class="rsa-media-muted">${e(r.approval_action || __("Waiting for your approval"))}${r.estimated_cost ? " · " + e(window.rsa_media.money(r.estimated_cost)) : ""}</div></div>
				<div class="rsa-media-actions">
					<button class="btn btn-xs btn-primary" data-act="run-approve">${e(__("Approve"))}</button>
					<button class="btn btn-xs btn-default" data-act="run-reject">${e(__("Reject"))}</button>
				</div></div>`;
		}

		postRow(p) {
			const e = M().e;
			return `<div class="rsa-inbox-item" data-post="${e(p.name)}">
				<img alt="" loading="lazy" width="72" height="72" style="object-fit:cover;border-radius:8px" src="${e(M().fileUrl(p.asset))}">
				<div class="grow"><b>${e((p.caption || "").slice(0, 160))}</b>
					<div class="rsa-media-muted">${P().badge(p.status)} ${e(p.channel || "")} · ${e(__("Requested by {0}", [p.requested_by || ""]))}</div></div>
				<div class="rsa-media-actions">
					<button class="btn btn-xs btn-primary" data-act="post-now">${e(__("Approve and post now"))}</button>
					<button class="btn btn-xs btn-default" data-act="post-later">${e(__("Approve for later"))}</button>
					<button class="btn btn-xs btn-default" data-act="post-reject">${e(__("Reject"))}</button>
				</div></div>`;
		}

		act(el) {
			const kind = el.dataset.act;
			if (kind === "refresh") return Promise.resolve(this.load()).then(() => frappe.show_alert({ message: __("Up to date."), indicator: "green" }, 2));
			if (kind === "run-approve" || kind === "run-reject") return this.decideRun($(el).closest("[data-run]").data("run"), kind === "run-approve");
			if (kind.startsWith("post-")) return this.decidePost($(el).closest("[data-post]").data("post"), kind);
		}

		decideRun(run, approve) {
			const d = new frappe.ui.Dialog({
				title: approve ? __("Approve this step?") : __("Reject this step?"),
				fields: [{ fieldtype: "Small Text", fieldname: "comment", label: approve ? __("Comment (optional)") : __("Why not? (the next try will use this)"), reqd: approve ? 0 : 1 }],
				primary_action_label: approve ? __("Approve") : __("Reject"),
				primary_action: (v) => {
					d.disable_primary_action();
					call("decide_run", { execution_id: run, decision: approve ? "approve" : "reject", comment: v.comment || "" }, "POST")
						.then(() => {
							d.hide();
							frappe.show_alert({ message: approve ? __("Approved. The agent continues.") : __("Saved. The agent stops here."), indicator: approve ? "green" : "orange" });
							this.load();
						})
						.catch(() => d.enable_primary_action());
				},
			});
			d.show();
		}

		decidePost(post, kind) {
			const finish = (args, text) =>
				call("decide_publication", { publication: post, ...args }, "POST").then(() => {
					frappe.show_alert({ message: text, indicator: "green" });
					this.load();
				});
			if (kind === "post-reject") return frappe.confirm(M().e(__("Reject this post? It will not be sent.")), () => finish({ decision: "reject" }, __("Saved. This post will not be sent.")));
			if (kind === "post-now") return frappe.confirm(M().e(__("Approve this post and send it now?")), () => finish({ decision: "approve" }, __("Approved. It is being posted.")));
			const d = new frappe.ui.Dialog({
				title: __("Choose when to post"),
				fields: [{ fieldtype: "Datetime", fieldname: "when", label: __("Date and time"), reqd: 1 }],
				primary_action_label: __("Approve for this time"),
				primary_action: (v) => {
					d.disable_primary_action();
					finish({ decision: "approve", scheduled_for: v.when }, __("Approved. It will go out at the time you chose.")).then(() => d.hide()).catch(() => d.enable_primary_action());
				},
			});
			d.show();
		}
	}
})();
