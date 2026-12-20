// Health check: is the Sales Agent working, and does anything need a person? Managers see their own Company;
// System Managers see the whole site. Read-only: it only shows counts, ages and costs.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["operations-dashboard"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Health check"), single_column: true });
		page.set_secondary_action(__("Refresh"), () => wrapper.ops && wrapper.ops.load(), "refresh");
		wrapper.ops = new OpsDashboard(page);
		wrapper.ops.load();
	};
	frappe.pages["operations-dashboard"].on_page_show = (wrapper) => wrapper.ops && wrapper.ops.load();

	const API = "reckon_sales_agent.api_v1_ops.";
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const n = (v) => (typeof v === "number" ? v.toLocaleString() : e(v));
	const minutes = (s) => (s >= 3600 ? Math.round(s / 360) / 10 + " " + __("hours") : Math.round(s / 60) + " " + __("minutes"));

	// state: "ok" | "warn" | "bad" | "off". Each card says what it measures in plain words.
	const card = (title, state, big, lines, help) => `
		<div class="rsa-ops-card rsa-ops-${state}" title="${e(help || "")}">
			<div class="rsa-ops-title"><span class="rsa-ops-dot"></span>${e(title)}</div>
			<div class="rsa-ops-big">${big}</div>
			<div class="rsa-ops-lines">${lines.map((l) => `<div>${l}</div>`).join("")}</div>
		</div>`;

	class OpsDashboard {
		constructor(page) {
			this.page = page;
			this.$root = $('<div class="rsa-ops"></div>').appendTo(page.main);
			this.$root.html(`<div class="rsa-loading" role="status" aria-live="polite"><div>${__("Loading…")}</div><div class="rsa-loading-bar short"></div><div class="rsa-loading-bar"></div><div class="rsa-loading-bar mid"></div></div>`);
		}

		load() {
			return frappe.call({ method: API + "get_dashboard", type: "GET", freeze: false }).then((r) => {
				this.d = r.message || {};
				this.render();
			}, () => {
				this.$root.html(`<div class="rsa-ops-empty">${e(__("The health check could not be loaded. Try Refresh in a minute."))}</div>`);
			});
		}

		sec(name) {
			const s = ((this.d.snapshot || {}).sections || {})[name];
			return s && s.available ? s.data : null;
		}

		alertCodes() {
			return new Set((this.d.alerts || []).map((a) => a.code));
		}

		render() {
			const d = this.d;
			const bad = this.alertCodes();
			const platform = d.scope === "platform";
			const cards = [];
			const runtime = this.sec("runtime");
			if (runtime) {
				const stuck = runtime.stale_running || 0;
				cards.push(card(__("AI agent runs"), bad.has("stuck_runs") || bad.has("run_failure_rate") ? "bad" : "ok",
					n((runtime.active || {}).running || 0) + " " + e(__("running")),
					[n((runtime.active || {}).waiting_approval || 0) + " " + e(__("waiting for a person")),
						n(stuck) + " " + e(__("look stuck")),
						e(__("Failed recently")) + ": " + Math.round((runtime.failure_rate || 0) * 100) + "%"],
					__("Runs started in the last week.")));
			}
			const drive = this.sec("drive");
			if (drive) {
				cards.push(card(__("Google Drive"), bad.has("drive_revoked") || bad.has("drive_upload_failures") ? "bad" : "ok",
					drive.revoked_connections ? n(drive.revoked_connections) + " " + e(__("need to reconnect")) : e(__("Connected")),
					[e(__("Saves that failed today")) + ": " + e(__("{0} of {1}", [n(drive.upload_failures || 0), n(drive.upload_jobs || 0)])),
						e(__("Nothing is lost while a file waits to be saved."))],
					__("Your pictures and videos are saved only in your own Google Drive.")));
			}
			const pub = this.sec("publishing");
			if (pub) {
				cards.push(card(__("Posting"), bad.has("publish_overdue") || bad.has("publish_failures") ? "bad" : "ok",
					n((pub.by_status || {}).scheduled || 0) + " " + e(__("scheduled")),
					[n(pub.scheduled_overdue || 0) + " " + e(__("late")), n(pub.failed_last_24h || 0) + " " + e(__("failed in the last day")),
						n((pub.by_status || {}).pending_approval || 0) + " " + e(__("waiting for approval"))],
					__("Posts only go out after a person has approved them.")));
			}
			const media = this.sec("media");
			if (media) {
				const spent = ((media.cost || {}).total || 0);
				cards.push(card(__("Pictures and spending"), bad.has("cost_spike") || bad.has("provider_errors") ? "bad" : "ok",
					"$" + spent.toFixed(2),
					[n(media.images_generated || 0) + " " + e(__("pictures made")),
						e(__("Backup provider used")) + ": " + Math.round((media.fallback_rate || 0) * 100) + "%"],
					__("Spending on pictures so far, all time.")));
			}
			const queue = this.sec("queue");
			if (queue) {
				cards.push(card(__("Background work"), bad.has("queue_age") || bad.has("queue_depth") ? "bad" : (bad.has("worker_failed_jobs") ? "warn" : "ok"),
					n(queue.depth || 0) + " " + e(__("waiting")),
					[e(__("Oldest waiting")) + ": " + minutes(queue.oldest_age_seconds || 0), n(queue.failed_jobs || 0) + " " + e(__("failed"))],
					__("Things the system does in the background, such as making pictures.")));
			}
			const db = this.sec("database");
			if (db) {
				cards.push(card(__("Errors in the last hour"), bad.has("database_errors") ? "bad" : (bad.has("worker_failures") ? "warn" : "ok"),
					n(db.errors_last_hour || 0),
					[n(db.database_errors_last_hour || 0) + " " + e(__("database")), n(db.worker_failures_last_hour || 0) + " " + e(__("background"))],
					__("Problems the system wrote down.")));
			}
			const rel = this.sec("release");
			if (rel) {
				cards.push(card(__("Version"), bad.has("release_smoke") ? "bad" : "ok", e(rel.version || ""),
					[rel.manifest ? e(__("Released")) + ": " + e(rel.deployed_at || "") : e(__("No release record on this site.")),
						rel.commit ? e(__("Build")) + ": " + e(String(rel.commit).slice(0, 8)) : "",
						e(__("Last check")) + ": " + e(rel.smoke_status || "unknown")].filter(Boolean),
					__("Which release is running.")));
			}
			// "Everything looks fine" only when nothing failed: failed background jobs or recent errors are problems too.
			const failed_jobs = Number((queue && queue.failed_jobs) || 0);
			const recent_errors = Number((db && db.errors_last_hour) || 0);
			const has_problems = (d.alerts || []).length > 0 || failed_jobs > 0 || recent_errors > 0;
			const problem_note = [
				failed_jobs ? __("{0} background jobs have failed. Ask your administrator to look at the failed jobs.", [failed_jobs]) : "",
				recent_errors ? __("The system wrote down {0} errors in the last hour.", [recent_errors]) : "",
			].filter(Boolean);
			const alerts = (d.alerts || []).map((a) => `
				<div class="rsa-ops-alert ${a.severity === "critical" ? "bad" : "warn"}">
					<b>${e(a.message)}</b><div>${e(a.action)}</div></div>`).join("");
			this.$root.html(`
				<div class="rsa-ops-head">${e(platform ? __("Whole site") : __("Your company"))}${d.company ? ": " + e(d.company) : ""}</div>
				${alerts ? `<div class="rsa-ops-alerts"><h4>${e(__("Needs attention"))}</h4>${alerts}</div>`
					: has_problems ? `<div class="rsa-ops-alerts"><h4>${e(__("Needs attention"))}</h4>${problem_note.map((m) => `<div class="rsa-ops-alert warn"><b>${e(m)}</b></div>`).join("")}</div>`
					: `<div class="rsa-ops-fine">${e(__("Everything looks fine."))}</div>`}
				<div class="rsa-ops-grid">${cards.join("") || `<div class="rsa-ops-empty">${e(__("Nothing to show yet."))}</div>`}</div>
				<div class="rsa-ops-muted">${e(__("Updated"))}: ${e(frappe.datetime.str_to_user(frappe.datetime.now_datetime()))}.
				${e(__("Numbers show counts, times and costs only, never your customers' content."))}</div>`);
		}
	}
})();
