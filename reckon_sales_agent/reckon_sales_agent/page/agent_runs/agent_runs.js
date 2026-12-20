// Agent Runs: what the Sales Agent is doing for you, step by step, with Stop and Try again.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const V = "?v=20261214a";
	const ASSETS = "/assets/reckon_sales_agent/";
	frappe.pages["agent-runs"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Agent Runs"), single_column: true });
		page.add_inner_button(__("Approval Inbox"), () => frappe.set_route("approval-inbox"));
		frappe.require([ASSETS + "js/rsa_ui.js" + V + ".js", ASSETS + "css/rsa_ui.css" + V + ".css"], () => {
			wrapper.runs = new AgentRuns(page);
			wrapper.runs.load();
		});
	};
	frappe.pages["agent-runs"].on_page_show = (wrapper) => wrapper.runs && wrapper.runs.load();

	const API = "reckon_sales_agent.api_v1_agents.";
	const U = () => window.rsa_ui;
	const STATUS = {
		queued: [__("Waiting to start"), "muted"],
		running: [__("Working"), "info"],
		waiting_approval: [__("Waiting for you"), "warn"],
		completed: [__("Done"), "ok"],
		failed: [__("Did not work"), "bad"],
		cancelled: [__("Stopped"), "muted"],
		timed_out: [__("Took too long"), "bad"],
	};
	const STEP = {
		completed: [__("Done"), "done", "ok"],
		failed: [__("Did not work"), "stopped", "bad"],
		needs_approval: [__("Waiting for you"), "now", "warn"],
		next: [__("Working on it"), "now", "info"],
		blocked: [__("Not started"), "stopped", "muted"],
		pending: [__("Not started"), "next", "muted"],
	};
	const ACTIVE = ["queued", "running", "waiting_approval"];

	class AgentRuns {
		constructor(page) {
			this.page = page;
			this.$root = $('<div class="rsa-ui rsa-runs"></div>').appendTo(page.main);
			this.$root.on("click", "[data-open]", (ev) => this.open(ev.currentTarget.dataset.open));
			this.$root.on("click", "[data-back]", (ev) => { ev.preventDefault(); this.detail = null; this.render(); });
			this.$root.on("click", "[data-stop]", (ev) => this.stop(ev.currentTarget.dataset.stop));
			this.$root.on("click", "[data-retry]", (ev) => this.retry(ev.currentTarget.dataset.retry));
			this.$root.on("click", "[data-inbox]", () => frappe.set_route("approval-inbox"));
			this.state = "loading";
			this.render();
		}

		load() {
			this.state = this.items ? "ready" : "loading";
			this.render();
			return U().call(API + "list_executions", { limit: 30 }).then(
				(r) => {
					this.items = (r && r.items) || [];
					this.state = "ready";
					if (this.detail) return this.open(this.detail.name, true);
					this.render();
				},
				() => { this.state = "error"; this.render(); }
			);
		}

		open(name, quiet) {
			return U().call(API + "get_execution", { execution_id: name }).then((d) => {
				this.detail = d;
				this.render();
				if (!quiet) U().focusHeading(this.$root);
			});
		}

		stop(name) {
			U().confirm(__("Stop this run?"), __("Work that is already done stays. Nothing more will be sent."), __("Stop it"), () =>
				U().call(API + "cancel_execution", { execution_id: name }, "POST").then(() => {
					frappe.show_alert({ message: __("Stopped."), indicator: "orange" });
					this.load();
				}));
		}

		retry(name) {
			U().confirm(__("Try again?"), __("The Sales Agent will start a new run for the steps that did not finish."), __("Try again"), () =>
				U().call(API + "retry_execution", { execution_id: name }, "POST").then((r) => {
					frappe.show_alert({ message: __("Started again."), indicator: "green" });
					this.detail = null;
					this.load();
					return r;
				}));
		}

		badge(status) {
			const s = STATUS[status] || [status || "", "muted"];
			return U().badge(s[0], s[1]);
		}

		render() {
			const u = U();
			if (!u) return;
			if (this.state === "loading") return this.$root.html(`<div class="rsa-ui-empty" role="status">${u.e(__("Loading…"))}</div>`);
			if (this.state === "error") return this.$root.html(`<div class="rsa-ui-empty" role="alert">${u.e(__("This could not be shown. Please refresh the page."))}</div>`);
			if (this.detail) return this.$root.html(this.detailHtml(this.detail));
			const rows = this.items || [];
			this.$root.html(`<h3 data-focus>${u.e(__("What the Sales Agent is doing"))}</h3>` + (rows.length
				? rows.map((r) => `<div class="rsa-ui-card"><div class="rsa-ui-row">
					<div><b>${u.e(r.objective || __("A task"))}</b><div class="rsa-ui-muted">${this.badge(r.status)}
					${r.estimated_cost ? " · " + u.e(__("About {0}", [u.money(r.estimated_cost)])) : ""}</div></div>
					<button class="btn btn-default btn-sm" data-open="${u.e(r.name)}">${u.e(__("See the steps"))}</button></div></div>`).join("")
				: u.empty(__("Nothing has run yet. When the Sales Agent works on a campaign for you, each step shows here."))));
		}

		detailHtml(d) {
			const u = U();
			const active = ACTIVE.includes(d.status);
			const rows = (d.steps || []).map((s) => {
				const m = STEP[s.status] || STEP.pending;
				return { label: __(s.label || s.action || ""), state: m[1], state_label: m[0], tone: m[2], note: s.note || "" };
			});
			const waiting = d.status === "waiting_approval";
			return `<p><a href="#" data-back="1">${u.e(__("← All runs"))}</a></p>
				<h3 data-focus>${u.e(d.objective || __("A task"))} ${this.badge(d.status)}</h3>
				${waiting ? `<div class="rsa-ui-card" role="status"><div class="rsa-ui-row"><div>${u.e(__("This run is waiting for your decision: {0}", [d.approval_action || ""]))}</div>
					<button class="btn btn-primary btn-sm" data-inbox="1">${u.e(__("Go to the Approval Inbox"))}</button></div></div>` : ""}
				${d.error_summary && !active ? `<div class="rsa-ui-card" role="alert">${u.e(d.error_summary)}</div>` : ""}
				${u.steps(rows)}
				<div class="rsa-ui-row">
					${d.actual_cost || d.estimated_cost ? `<span class="rsa-ui-muted">${u.e(__("Cost so far: {0}", [u.money(d.actual_cost || 0)]))}</span>` : "<span></span>"}
					<span>${active ? `<button class="btn btn-default btn-sm" data-stop="${u.e(d.name)}">${u.e(__("Stop this run"))}</button>` : ""}
					${d.status === "failed" || d.status === "timed_out" ? `<button class="btn btn-primary btn-sm" data-retry="${u.e(d.name)}">${u.e(__("Try again"))}</button>` : ""}</span>
				</div>`;
		}
	}
})();
