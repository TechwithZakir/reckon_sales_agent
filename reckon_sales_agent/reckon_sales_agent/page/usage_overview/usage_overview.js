// Costs and Usage: what pictures and videos cost this month, against the monthly limit, in plain money.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	const V = "?v=20261214a";
	const ASSETS = "/assets/reckon_sales_agent/";
	frappe.pages["usage-overview"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Costs and Usage"), single_column: true });
		page.add_inner_button(__("Media Studio"), () => frappe.set_route("media-studio"));
		frappe.require([ASSETS + "js/rsa_ui.js" + V + ".js", ASSETS + "css/rsa_ui.css" + V + ".css"], () => {
			wrapper.usage = new UsageOverview(page);
			wrapper.usage.load();
		});
	};
	frappe.pages["usage-overview"].on_page_show = (wrapper) => wrapper.usage && wrapper.usage.load();

	const API = "reckon_sales_agent.api_v1_media.";
	const U = () => window.rsa_ui;
	const KIND = { image: __("Pictures"), video: __("Videos"), voice: __("Voice"), text: __("Text") };

	class UsageOverview {
		constructor(page) {
			this.page = page;
			this.$root = $('<div class="rsa-ui rsa-usage"></div>').appendTo(page.main);
			this.$root.on("click", "[data-brand]", () => frappe.set_route("media-studio"));
			this.state = "loading";
			this.render();
		}

		load() {
			this.state = this.data ? "ready" : "loading";
			this.render();
			return U().call(API + "get_usage_overview").then(
				(d) => { this.data = d; this.state = "ready"; this.render(); },
				() => { this.state = "error"; this.render(); }
			);
		}

		render() {
			const u = U();
			if (!u) return;
			if (this.state === "loading") return this.$root.html(`<div class="rsa-ui-empty" role="status">${u.e(__("Loading…"))}</div>`);
			if (this.state === "error") return this.$root.html(`<div class="rsa-ui-empty" role="alert">${u.e(__("This could not be shown. Only admins and managers can see costs."))}</div>`);
			const d = this.data || {};
			const limit = Number(d.monthly_limit || 0);
			const pct = limit ? Math.min(100, Math.round((Number(d.spent || 0) / limit) * 100)) : 0;
			const kinds = (d.by_kind || []).filter((k) => k.amount > 0);
			this.$root.html(`<h3 data-focus>${u.e(__("This month ({0})", [d.period || ""]))}</h3>
				<div class="rsa-ui-tiles">
					<div class="rsa-ui-tile"><span class="rsa-ui-muted">${u.e(__("Spent or set aside"))}</span><b>${u.e(u.money(d.spent, d.currency))}</b></div>
					<div class="rsa-ui-tile"><span class="rsa-ui-muted">${u.e(__("Left to use"))}</span><b>${u.e(u.money(d.remaining, d.currency))}</b></div>
					<div class="rsa-ui-tile"><span class="rsa-ui-muted">${u.e(__("Monthly limit"))}</span><b>${u.e(u.money(d.monthly_limit, d.currency))}</b></div>
					<div class="rsa-ui-tile"><span class="rsa-ui-muted">${u.e(__("Pictures and videos made"))}</span><b>${u.e(d.pictures_and_videos || 0)}</b></div>
				</div>
				<div class="rsa-ui-card"><div class="rsa-ui-row"><span>${u.e(__("{0}% of the limit used", [pct]))}</span>
					<button class="btn btn-default btn-sm" data-brand="1">${u.e(__("Change the limit"))}</button></div>
					<div class="rsa-ui-bar ${pct >= 100 ? "over" : ""}" role="img" aria-label="${u.e(__("{0}% of the limit used", [pct]))}"><span style="width:${pct}%"></span></div>
					<div class="rsa-ui-muted">${u.e(__("Set aside means work that has started and is not finished yet."))}</div></div>
				${kinds.length ? `<h3>${u.e(__("Where it went"))}</h3>` + kinds.map((k) => `<div class="rsa-ui-card rsa-ui-row"><span>${u.e(KIND[k.kind] || k.kind)}</span><b>${u.e(u.money(k.amount, d.currency))}</b></div>`).join("")
					: u.empty(__("Nothing has been spent this month."))}`);
		}
	}
})();
