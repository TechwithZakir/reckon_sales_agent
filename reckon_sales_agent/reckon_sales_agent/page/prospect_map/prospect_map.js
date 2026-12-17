frappe.pages["prospect-map"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Coverage Map"),
		single_column: true,
	});
	wrapper.coverage = new CoveragePage(page);
};

frappe.pages["prospect-map"].on_page_show = function (wrapper) {
	// The tab title must follow the page when it is reached from a link that carries filters.
	wrapper.page && wrapper.page.set_title(__("Coverage Map"));
	wrapper.coverage && wrapper.coverage.load();
};

const RSA_MAP_API = "reckon_sales_agent.api_v1_prospectmap.";
// One hue (the theme accent), light to dark: readable by colour-blind people, and every cell also shows its number.
// The shades are mixed from the theme's own colours (see the .cov-l0 to .cov-l4 rules), so light, dark and any accent follow the theme.

const RSA_MAP_CSS = `
.rsa-coverage { padding: 12px 0; max-width: 100%; }
.rsa-coverage .cov-bar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.rsa-coverage .cov-bar .form-control { width: auto; max-width: 100%; min-height: 40px; }
.rsa-coverage .btn { min-height: 40px; min-width: 40px; }
.rsa-coverage .cov-scroll { overflow-x: auto; max-width: 100%; -webkit-overflow-scrolling: touch; }
.rsa-coverage .cov-scroll table { width: auto; }
.rsa-coverage .cov-cell-btn { min-height: 40px; min-width: 48px; color: inherit; font-weight: 600; }
.rsa-coverage button:focus-visible, .rsa-coverage select:focus-visible { outline: 3px solid var(--aura-accent, var(--primary)); outline-offset: 2px; }
.rsa-coverage { --cov-accent: var(--aura-accent, var(--primary)); --cov-base: var(--aura-solid, var(--card-bg)); --cov-text: var(--aura-text, var(--text-color)); --cov-ink: var(--aura-accent-ink, var(--white)); }
.rsa-coverage td.cov-cell { text-align: center; min-width: 56px; color: var(--cov-text); }
.rsa-coverage td.cov-l0 { background: var(--aura-hover, var(--control-bg)); }
.rsa-coverage td.cov-l1 { background: color-mix(in srgb, var(--cov-accent) 18%, var(--cov-base)); }
.rsa-coverage td.cov-l2 { background: color-mix(in srgb, var(--cov-accent) 38%, var(--cov-base)); }
.rsa-coverage td.cov-l3 { background: color-mix(in srgb, var(--cov-accent) 68%, var(--cov-base)); color: var(--cov-ink); }
.rsa-coverage td.cov-l4 { background: var(--cov-accent); color: var(--cov-ink); }
.rsa-coverage th.cov-head { font-weight: 600; max-width: 120px; }
.rsa-coverage th.cov-city { white-space: nowrap; }
.rsa-coverage .cov-h4 { margin-top: 20px; }
.rsa-coverage .cov-gap { margin-top: 16px; }
.rsa-coverage .cov-note { margin: 8px 0; }
.rsa-coverage .cov-empty { padding: 24px 12px; text-align: center; }
.rsa-coverage .cov-empty p { max-width: 460px; margin: 0 auto 12px; }
`;

class CoveragePage {
	constructor(page) {
		this.page = page;
		this.status = "";
		if (!document.getElementById("rsa-map-css")) {
			$('<style id="rsa-map-css"></style>').text(RSA_MAP_CSS).appendTo(document.head);
		}
		this.$body = $('<div class="rsa-coverage" aria-live="polite"></div>').appendTo(page.main);
		this.$body.on("click", "[data-city]", (ev) => this.openQueue($(ev.currentTarget)));
		this.$body.on("change", ".cov-status", (ev) => {
			this.status = $(ev.currentTarget).val();
			this.load();
		});
		this.$body.on("click", ".cov-csv", () => this.downloadCsv());
		this.$body.on("click", ".cov-find", () => frappe.set_route("lead-finder"));
		this.$body.on("click", ".cov-all", () => {
			this.status = "";
			this.load();
		});
		this.$body.on("click", ".cov-retry", () => this.load());
	}

	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}

	load() {
		this.$body.html(`<p class="text-muted" role="status">${__("Loading your prospects...")}</p>`);
		frappe
			.call({ method: RSA_MAP_API + "get_coverage", type: "GET", args: { review_status: this.status || null }, silent: true })
			.then((r) => {
				this.data = r.message || { total: 0, cities: [], categories: [], gaps: [] };
				this.render();
			})
			.catch(() => this.renderError());
	}

	renderError() {
		this.$body.html(`<div class="cov-empty" role="alert"><p>${__("We could not load the map right now. Please try again in a moment.")}</p>
			<button type="button" class="btn btn-primary cov-retry">${__("Try again")}</button></div>`);
	}

	selectHtml() {
		const statuses = ["", "Pending", "Approved", "Deferred", "Rejected"];
		const label = { "": __("All prospects"), Pending: __("Waiting for review"), Approved: __("Approved"), Deferred: __("Deferred"), Rejected: __("Rejected") };
		return `<select class="form-control input-sm cov-status" aria-label="${this.esc(__("Show"))}">${statuses
			.map((s) => `<option value="${s}" ${s === this.status ? "selected" : ""}>${this.esc(label[s])}</option>`)
			.join("")}</select>`;
	}

	render() {
		const d = this.data;
		const select = this.selectHtml();
		if (!d.total) {
			const filtered = !!this.status;
			const text = filtered
				? __("No prospects match this filter. Show all prospects to see everything you have.")
				: __("No prospects yet. Run a search to find customers, and they will appear here by city and business type.");
			const button = filtered
				? `<button type="button" class="btn btn-primary cov-all">${__("Show all prospects")}</button>`
				: `<button type="button" class="btn btn-primary cov-find">${__("Find customers")}</button>`;
			this.$body.html(`<div class="cov-bar">${select}</div><div class="cov-empty"><p class="text-muted">${text}</p>${button}</div>`);
			return;
		}
		const head = d.categories.map((c) => `<th scope="col" class="cov-head">${this.esc(c)}</th>`).join("");
		const rows = d.cities
			.map((line) => {
				const cells = line.cells
					.map((c) => {
						const level = Math.max(0, Math.min(4, c.level | 0));
							const cls = `cov-cell cov-l${level}`;
							if (!c.total) return `<td class="${cls}"><span class="${level >= 3 ? "" : "text-muted"}">0</span></td>`;
						const tip = `${line.city} / ${c.category}: ${c.total}`;
						return `<td class="${cls}"><button type="button" class="btn btn-link btn-sm cov-cell-btn"
							data-city="${this.esc(line.city)}" data-cat="${this.esc(c.category)}" title="${this.esc(tip)}"
							aria-label="${this.esc(tip + ". " + __("Open these prospects"))}">${c.total}</button></td>`;
					})
					.join("");
				return `<tr><th scope="row" class="cov-city">${this.esc(line.city)} <span class="text-muted">(${line.total})</span></th>${cells}</tr>`;
			})
			.join("");
		const gaps = d.gaps.length
			? `<h4 class="cov-h4">${__("Cities you search with few prospects")}</h4><ul>${d.gaps
					.map((g) => `<li>${this.esc(g.place)}: ${g.count}</li>`)
					.join("")}</ul>`
			: `<p class="text-muted cov-gap">${__("You have not named the cities you want to cover yet. Choose your cities in Find customers to see where you are thin.")}
				<button type="button" class="btn btn-default btn-sm cov-find">${__("Choose cities")}</button></p>`;
		const notes = [];
		if (d.hidden_cities) notes.push(__("{0} smaller cities are not shown.", [d.hidden_cities]));
		if (d.capped) notes.push(__("Only the first 20,000 prospects were counted."));
		this.$body.html(`
			<div class="cov-bar">${select}
				<button type="button" class="btn btn-default btn-sm cov-csv">${__("Download as CSV")}</button>
				<span class="text-muted">${__("{0} prospects", [d.total])}</span></div>
			<p class="text-muted cov-note">${__("Each number is how many prospects you have in that city and business type. Darker means more. Click a number to open them.")}</p>
			<div class="cov-scroll" tabindex="0" role="region" aria-label="${this.esc(__("Prospects by city and business type"))}"><table class="table table-bordered table-sm"><caption class="sr-only">${__("Prospects by city and business type")}</caption>
				<thead><tr><th scope="col">${__("City")}</th>${head}</tr></thead><tbody>${rows}</tbody></table></div>
			${notes.length ? `<p class="text-muted">${this.esc(notes.join(" "))}</p>` : ""}${gaps}`);
	}

	openQueue($el) {
		const category = $el.data("cat");
		frappe.route_options = { review_status: this.status || "Pending" };
		if ($el.data("city") !== "No city") frappe.route_options.city = $el.data("city");
		if (category && category !== "Other" && category !== "No type") frappe.route_options.industry = category;
		frappe.set_route("sales-review");
	}

	downloadCsv() {
		frappe
			.call({ method: RSA_MAP_API + "get_coverage_csv", type: "GET", args: { review_status: this.status || null }, silent: true })
			.then((r) => {
				const blob = new Blob(["\ufeff" + (r.message || "")], { type: "text/csv;charset=utf-8" });
				const a = document.createElement("a");
				a.href = URL.createObjectURL(blob);
				a.download = "coverage.csv";
				document.body.appendChild(a);
				a.click();
				a.remove();
				URL.revokeObjectURL(a.href);
			})
			.catch(() => frappe.show_alert({ message: __("We could not prepare the file. Please try again."), indicator: "orange" }));
	}
}
