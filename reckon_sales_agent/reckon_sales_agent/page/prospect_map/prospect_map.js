frappe.pages["prospect-map"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Coverage Map"),
		single_column: true,
	});
	wrapper.coverage = new CoveragePage(page);
};

frappe.pages["prospect-map"].on_page_show = function (wrapper) {
	wrapper.coverage && wrapper.coverage.load();
};

const RSA_MAP_API = "reckon_sales_agent.api_v1_prospectmap.";
// One hue, light to dark: readable by colour-blind people, and every cell also shows its number.
const RSA_HEAT = ["#f4f6f8", "#d6e6f5", "#9cc4e8", "#5a9bd5", "#2b6cb0"];

class CoveragePage {
	constructor(page) {
		this.page = page;
		this.status = "";
		this.$body = $('<div class="rsa-coverage" style="padding: 12px 0"></div>').appendTo(page.main);
		this.$body.on("click", "[data-city]", (ev) => this.openQueue($(ev.currentTarget)));
		this.$body.on("change", ".cov-status", (ev) => {
			this.status = $(ev.currentTarget).val();
			this.load();
		});
		this.$body.on("click", ".cov-csv", () => this.downloadCsv());
	}

	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}

	load() {
		frappe.call({ method: RSA_MAP_API + "get_coverage", type: "GET", args: { review_status: this.status || null } }).then((r) => {
			this.data = r.message;
			this.render();
		});
	}

	render() {
		const d = this.data;
		const statuses = ["", "Pending", "Approved", "Deferred", "Rejected"];
		const label = { "": __("All prospects"), Pending: __("Waiting for review"), Approved: __("Approved"), Deferred: __("Deferred"), Rejected: __("Rejected") };
		const select = `<select class="form-control input-sm cov-status" style="width:auto;display:inline-block" aria-label="${__("Show")}">${statuses
			.map((s) => `<option value="${s}" ${s === this.status ? "selected" : ""}>${this.esc(label[s])}</option>`)
			.join("")}</select>`;
		if (!d.total) {
			this.$body.html(`<div>${select}</div><p class="text-muted" style="margin-top:12px">${__("No prospects yet. Run a search from Who to find, and they will appear here by city and business type.")}</p>`);
			return;
		}
		const head = d.categories.map((c) => `<th scope="col" style="font-weight:600;max-width:120px">${this.esc(c)}</th>`).join("");
		const rows = d.cities
			.map((line) => {
				const cells = line.cells
					.map((c) => {
						const dark = c.level >= 3;
						const style = `background:${RSA_HEAT[c.level]};color:${dark ? "#fff" : "#1a202c"};text-align:center;min-width:56px`;
						if (!c.total) return `<td style="${style}"><span class="text-muted">0</span></td>`;
						const tip = `${line.city} / ${c.category}: ${c.total}`;
						return `<td style="${style}"><button type="button" class="btn btn-link btn-sm" style="color:inherit;font-weight:600"
							data-city="${this.esc(line.city)}" data-cat="${this.esc(c.category)}" title="${this.esc(tip)}"
							aria-label="${this.esc(tip + ". " + __("Open these prospects"))}">${c.total}</button></td>`;
					})
					.join("");
				return `<tr><th scope="row" style="white-space:nowrap">${this.esc(line.city)} <span class="text-muted">(${line.total})</span></th>${cells}</tr>`;
			})
			.join("");
		const gaps = d.gaps.length
			? `<h4 style="margin-top:20px">${__("Cities you search with few prospects")}</h4><ul>${d.gaps
					.map((g) => `<li>${this.esc(g.place)}: ${g.count}</li>`)
					.join("")}</ul>`
			: "";
		const notes = [];
		if (d.hidden_cities) notes.push(__("{0} smaller cities are not shown.", [d.hidden_cities]));
		if (d.capped) notes.push(__("Only the first 20,000 prospects were counted."));
		this.$body.html(`
			<div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">${select}
				<button class="btn btn-default btn-sm cov-csv">${__("Download as CSV")}</button>
				<span class="text-muted">${__("{0} prospects", [d.total])}</span></div>
			<p class="text-muted" style="margin:8px 0">${__("Each number is how many prospects you have in that city and business type. Darker means more. Click a number to open them.")}</p>
			<div style="overflow:auto"><table class="table table-bordered table-sm" style="width:auto"><caption class="sr-only">${__("Prospects by city and business type")}</caption>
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
		frappe.call({ method: RSA_MAP_API + "get_coverage_csv", type: "GET", args: { review_status: this.status || null } }).then((r) => {
			const blob = new Blob(["﻿" + (r.message || "")], { type: "text/csv;charset=utf-8" });
			const a = document.createElement("a");
			a.href = URL.createObjectURL(blob);
			a.download = "coverage.csv";
			document.body.appendChild(a);
			a.click();
			a.remove();
			URL.revokeObjectURL(a.href);
		});
	}
}
