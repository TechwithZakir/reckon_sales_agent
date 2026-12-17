// Content Hub: today at a glance, and one button that makes a week of draft posts. Part of the Social Content Agent.
// The ?v= number changes with every release so a browser never keeps an old copy.
(() => {
	const V = "?v=20261217c";
	const B = "/assets/reckon_sales_agent/";
	frappe.pages["content-hub"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Content Hub"), single_column: true });
		frappe.require([B + "js/content/content_rules.js" + V + ".js", B + "js/content/content_core.js" + V + ".js", B + "js/content/content_cal.js" + V + ".js", B + "js/content/content_views.js" + V + ".js", B + "css/content.css" + V + ".css"], () => {
			window.rsa_content.addNav(page, "content-hub");
			wrapper.screen = new Hub(page);
			wrapper.screen.load();
		});
	};
	frappe.pages["content-hub"].on_page_show = (wrapper) => wrapper.screen && wrapper.screen.load();

	const C = () => window.rsa_content;
	const Vw = () => window.rsa_content_views;
	const e = (v) => C().e(v);
	const list = (r) => (Array.isArray(r) ? r : (r && (r.items || r.rows)) || []);

	// The Monday after today (or today, when it is Monday).
	function nextMonday() {
		const d = new Date();
		d.setHours(0, 0, 0, 0);
		d.setDate(d.getDate() + ((8 - d.getDay()) % 7));
		return C().ymd(d);
	}

	class Hub {
		constructor(page) {
			this.page = page;
			this.aiOff = false;
			this.$root = $('<div class="rsa-ct"></div>').appendTo(page.main);
			this.$root.on("click", "[data-go]", (ev) => C().go(ev.currentTarget.dataset.go, ev.currentTarget.dataset.status ? { status: ev.currentTarget.dataset.status } : null));
			this.$root.on("click", "[data-plan]", () => this.askPlan());
			this.$root.on("click", "[data-retry]", () => this.load());
			this.$root.on("click", "[data-open]", (ev) => frappe.set_route("content-studio", ev.currentTarget.dataset.open));
		}

		load() {
			this.$root.html(C().loading());
			return C().api("hub_summary").then((s) => this.draw(s || {})).catch((err) => this.$root.html(C().failure(err)));
		}

		draw(s) {
			const counts = s.counts || {};
			const n = (k) => Number(counts[k] || 0);
			const best = s.best_last_week;
			const channels = s.channels || [];
			this.$root.html(`
				<div class="rsa-ct-card">
					<h3 data-focus tabindex="-1" style="margin-top:0">${e(__("Your posts this week"))}</h3>
					<p class="rsa-ct-muted">${e(__("The agent writes drafts. Nothing goes out until a person approves it."))}</p>
					<div class="rsa-ct-bar"><button class="btn btn-primary" data-plan="1" ${this.aiOff ? "disabled" : ""}>${e(__("Give me this week’s plan"))}</button>
					<button class="btn btn-default" data-go="content-studio">${e(__("Write one post"))}</button></div>
					<div class="rsa-ct-plan" aria-live="polite">${this.aiOff ? C().aiLimitHtml() : ""}</div>
				</div>
				<div class="rsa-ct-tiles">
					${Vw().tile(__("Waiting for approval"), n("pending_approval"), 'data-go="approval-inbox"', n("pending_approval") > 0)}
					${Vw().tile(__("Going out this week"), n("scheduled_next_7_days"), 'data-go="content-calendar"')}
					${Vw().tile(__("Did not go out"), n("failed"), 'data-go="content-calendar"', n("failed") > 0, __("Open the calendar to see which posts need another try"))}
					${Vw().tile(__("Ideas waiting"), n("ideas_new"), 'data-go="content-ideas"')}
				</div>
				<h3>${e(__("Last week’s best post"))}</h3>
				${best ? `<div class="rsa-ct-card"><b>${e(best.title || __("Untitled post"))}</b>
					<div class="rsa-ct-muted">${e(C().channelLabel(best.channel))}${best.summary ? " · " + e(best.summary) : ""}</div>
					${best.item ? `<button class="btn btn-xs btn-default" data-open="${e(best.item)}">${e(__("Open"))}</button>` : ""}</div>`
					: C().empty(__("Nothing to compare yet. Once your posts are out and their results are in, the best one shows here."))}
				<h3>${e(__("Your channels"))}</h3>
				${channels.length ? `<ul class="rsa-ct-list">${channels.map((c) => `<li><span>${e(C().channelLabel(c.channel))}${(c.accounts || []).length ? " · " + e(c.accounts.map((a) => a.label).join(", ")) : ""}</span>
					<span class="rsa-ct-badge ${c.state === "connected" ? "ok" : "warn"}">${e(c.state === "connected" ? __("Connected") : c.state === "by_hand" ? __("You post this one by hand") : c.state === "needs_reconnect" ? __("Reconnect needed") : __("Not connected"))}</span></li>`).join("")}</ul>`
					: C().empty(__("No channel is connected yet."), __("Connect a channel"), 'data-go="sales-channels"')}`);
			const f = this.$root.find("[data-focus]")[0];
			if (f) f.focus({ preventScroll: true });
		}

		askPlan() {
			const d = new frappe.ui.Dialog({
				title: __("Make a plan for the week"),
				fields: [
					{ fieldtype: "HTML", fieldname: "m", options: `<p>${e(__("The agent will write about ten draft posts for the week you choose. They are drafts only. You look at each one, change it, and approve it."))}</p>` },
					{ fieldtype: "Date", fieldname: "start", label: __("The week starts on"), default: nextMonday(), reqd: 1 },
				],
				primary_action_label: __("Write the drafts"),
				primary_action: (v) => {
					d.disable_primary_action();
					this.$root.find(".rsa-ct-plan").html(`<div class="rsa-ct-note">${e(__("Writing your drafts. This can take a minute."))}</div>`);
					C().api("weekly_plan", { start: v.start }).then((r) => {
						d.hide();
						const items = list(r && (r.items || r.created));
						this.$root.find(".rsa-ct-plan").html(items.length
							? `<div class="rsa-ct-note ok"><b>${e(__("{0} drafts are ready.", [items.length]))}</b> ${e(__("Open each one, change what you like, then send it for approval."))}</div><ul class="rsa-ct-list">${items.map(Vw().itemRow).join("")}</ul>`
							: `<div class="rsa-ct-note">${e(__("No drafts were made. Try again, or write one post by hand."))}</div>`);
					}).catch((err) => {
						d.hide();
						if (C().isAiLimit(err)) { this.aiOff = true; this.load(); return; }
						this.$root.find(".rsa-ct-plan").html(C().failure(err));
					});
				},
			});
			d.show();
		}
	}
})();
