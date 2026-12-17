frappe.pages["sales-review"].on_page_load = function (wrapper) {
	// Keyboard users must see where they are: every field, link and button gets a clear focus ring.
	if (!document.getElementById("rsa-focus-sales-review")) {
		$(`<style id="rsa-focus-sales-review">.page-container[data-page-route="sales-review"] :is(button, input, select, textarea, a, th[tabindex]):focus-visible { outline: 3px solid #2b6cb0; outline-offset: 2px; } @media (max-width: 576px) { .page-container[data-page-route="sales-review"] .row { margin-left: 0; margin-right: 0; } }</style>`).appendTo(document.head);
	}
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Prospect Review"),
		single_column: true,
	});
	wrapper.review = new ProspectReview(page);
};

frappe.pages["sales-review"].on_page_show = function (wrapper) {
	wrapper.review && wrapper.review.load();
};

const RSA_QUEUE_API = "reckon_sales_agent.api_v1_leadqueue.";
const RSA_MERGE_API = "reckon_sales_agent.api_v1_leadmerge.";
const RSA_WORDING_API = "reckon_sales_agent.api_v1_dataprotection.";
const RSA_REVIEW_TABS = ["Pending", "Deferred", "Approved", "Rejected"];
const RSA_SORT_LABELS = {
	best: __("Best chance first"),
	newest: __("Newest first"),
	oldest: __("Oldest first"),
	fit: __("Highest fit"),
	buying: __("Strongest buying signal"),
	evidence: __("Most evidence"),
	identity: __("Surest identity"),
	name: __("Name A to Z"),
	city: __("City A to Z"),
};
const RSA_MAX_SELECTED = 200;

class ProspectReview {
	constructor(page) {
		this.page = page;
		this.filters = { review_status: "Pending" };
		this.sort = "best";
		this.pageNo = 1;
		this.tab = "queue";
		this.selected = new Set();
		this.options = null;
		this.rows = [];
		this.$body = $('<div class="rsa-review" style="padding: 12px 0"></div>').appendTo(page.main);
		this.$body.on("click", "[data-act]", (ev) => this.onAction(ev));
		this.$body.on("change", "input.review-select", (ev) => this.onSelect(ev));
		this.loadOptions().then(() => {
			this.loadViews();
			this.load();
		});
		this.loadWording();
	}

	// A short, collapsible note on what we tell people. If the call fails the note simply does not show.
	loadWording() {
		frappe.call({ method: RSA_WORDING_API + "get_consent_wording", type: "GET" }).then((r) => {
			this.wording = r.message || null;
			this.showWording();
		}, () => {});
	}

	showWording() {
		const w = this.wording;
		const $box = this.$body.find(".rsa-wording");
		if (!w || !w.review_queue) return $box.empty();
		const e = frappe.utils.escape_html;
		$box.html(`<details style="margin-bottom:8px"><summary class="text-muted small" style="cursor:pointer">${e(__("What we tell people when we contact them"))}</summary>
			<p class="text-muted small" style="margin:6px 0 0">${e(w.review_queue)}</p>
			<p class="text-muted small" style="margin:4px 0 0">${e(w.disclaimer || "")}</p></details>`);
	}

	// ---------------------------------------------------------------- loading

	call(method, args) {
		return frappe.call({ method: RSA_QUEUE_API + method, type: /^(get|list)_/.test(method) ? "GET" : "POST", args: args || {} }).then((r) => r.message);
	}

	loadOptions() {
		return this.call("get_filter_options").then((o) => {
			this.options = o;
		});
	}

	loadViews() {
		return this.call("list_views").then((v) => {
			this.views = v || [];
			this.renderViews();
		});
	}

	applyRouteOptions() {
		// Links from the coverage page open the queue already filtered (city, industry, review_status).
		const ro = frappe.route_options;
		if (!ro) return;
		frappe.route_options = null;
		this.filters = { review_status: ro.review_status || "Pending" };
		for (const key of ["city", "industry"]) if (ro[key]) this.filters[key] = String(ro[key]);
		this.tab = "queue";
		this.pageNo = 1;
	}

	load() {
		if (!this.options) return;
		this.applyRouteOptions();
		if (this.tab === "notcrm") return this.loadNotInCrm();
		if (this.tab === "skipped") return this.loadSkipped();
		this.call("get_queue", { filters: this.filters, sort: this.sort, page: this.pageNo }).then((d) => {
			this.data = d;
			this.rows = d.rows || [];
			this.pageNo = d.page;
			this.render();
		});
	}

	loadNotInCrm() {
		this.call("get_not_in_crm", { page: this.pageNo }).then((d) => {
			this.data = d;
			this.rows = d.rows || [];
			this.pageNo = d.page;
			this.render();
		});
	}

	loadSkipped() {
		this.call("get_skipped_log").then((d) => {
			this.data = d;
			this.rows = [];
			this.render();
		});
	}

	// ---------------------------------------------------------------- rendering

	render() {
		this.$body.html(`
			<div class="rsa-wording"></div>
			${this.tabsHtml()}
			${this.tab === "queue" ? this.filtersHtml() : ""}
			<div class="rsa-bulk"></div>
			<div class="rsa-list"></div>
			<div class="rsa-pager text-muted small" style="margin-top:8px"></div>`);
		if (this.tab === "queue") {
			this.bindFilters();
			this.renderViews();
			this.renderTable();
		} else if (this.tab === "notcrm") {
			this.renderNotInCrm();
		} else {
			this.$body.find(".rsa-list").html(
				`<div class="text-muted" style="padding:16px 0">${frappe.utils.escape_html(this.data.message || "")}</div>`
			);
		}
		this.renderBulk();
		this.renderPager();
		this.showWording();
	}

	tabsHtml() {
		const e = frappe.utils.escape_html;
		const counts = (this.data && this.data.counts) || {};
		const status = this.filters.review_status || "";
		const tab = (key, label, active, n) =>
			`<li class="nav-item"><a class="nav-link ${active ? "active" : ""}" href="#" data-act="tab" data-tab="${e(key)}">${e(label)}${
				n === undefined ? "" : ` <span class="badge badge-light">${e(n)}</span>`
			}</a></li>`;
		const labels = {
			Pending: __("To review"),
			Deferred: __("Put aside"),
			Approved: __("Approved"),
			Rejected: __("Rejected"),
		};
		return `<ul class="nav nav-tabs" style="margin-bottom:12px">
			${RSA_REVIEW_TABS.map((s) =>
				tab("s:" + s, labels[s], this.tab === "queue" && status === s, counts[s])
			).join("")}
			${tab("s:", __("All"), this.tab === "queue" && !status)}
			${tab("notcrm", __("Approved but not in the CRM"), this.tab === "notcrm")}
			${tab("skipped", __("Skipped records"), this.tab === "skipped")}
		</ul>`;
	}

	filtersHtml() {
		const e = frappe.utils.escape_html;
		const o = this.options;
		const f = this.filters;
		const select = (name, choices, label, current) =>
			`<div class="col-sm-3 col-6" style="margin-bottom:6px"><label class="small text-muted">${e(label)}</label>
			<select class="form-control input-sm" data-filter="${name}"><option value="">${e(__("Any"))}</option>${choices
				.map(
					([v, l]) =>
						`<option value="${e(v)}" ${String(current || "") === String(v) ? "selected" : ""}>${e(l)}</option>`
				)
				.join("")}</select></div>`;
		const num = (name, label, current) =>
			`<div class="col-sm-2 col-4" style="margin-bottom:6px"><label class="small text-muted">${e(label)}</label>
			<input type="number" min="0" max="100" class="form-control input-sm" data-filter="${name}" value="${e(
				current === undefined ? "" : current
			)}"></div>`;
		const yesno = (name, label) =>
			select(name, [["yes", __("Yes")], ["no", __("No")]], label, f[name]);
		const same = (list) => list.map((v) => [v, v]);
		return `<div class="rsa-filters" style="margin-bottom:10px">
			<div class="row">
				<div class="col-sm-3 col-6" style="margin-bottom:6px"><label class="small text-muted">${e(__("Search by name"))}</label>
					<input class="form-control input-sm" data-filter="q" value="${e(f.q || "")}" maxlength="80"></div>
				${select("qualification", [["Qualified", __("Qualified")], ["Needs Review", __("Needs review")], ["Not Qualified", __("Not qualified")], ["Not scored", __("Not scored")]], __("Result"), f.qualification)}
				${select("source_type", same(o.source_types), __("Where it came from"), f.source_type)}
				${select("city", same(o.cities), __("City"), f.city)}
				${select("industry", same(o.industries), __("Industry"), f.industry)}
				${select("campaign", o.campaigns.map((c) => [c.name, c.campaign_name || c.name]), __("Campaign"), f.campaign)}
				${yesno("has_email", __("Has an email"))}
				${yesno("has_phone", __("Has a phone"))}
				${select("email_status", o.email_statuses.map((v) => [v, __(v)]), __("Email check"), f.email_status)}
				${select("phone_status", o.phone_statuses.map((v) => [v, __(v)]), __("Phone check"), f.phone_status)}
				${yesno("duplicate", __("Possible duplicate"))}
				${num("score_min", __("Fit from"), f.score_min)}
				${num("score_max", __("Fit up to"), f.score_max)}
				${num("identity_min", __("Identity at least %"), f.identity_min)}
				<div class="col-sm-3 col-6" style="margin-bottom:6px"><label class="small text-muted">${e(__("Sort"))}</label>
					<select class="form-control input-sm" data-sort>${Object.keys(RSA_SORT_LABELS)
						.map((k) => `<option value="${e(k)}" ${this.sort === k ? "selected" : ""}>${e(RSA_SORT_LABELS[k])}</option>`)
						.join("")}</select></div>
			</div>
			<div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
				<button class="btn btn-default btn-xs" data-act="clear">${e(__("Clear filters"))}</button>
				<span class="text-muted small">${e(__("Saved views"))}:</span>
				<select class="form-control input-sm" style="width:auto" data-views></select>
				<button class="btn btn-default btn-xs" data-act="save-view">${e(__("Save this view"))}</button>
				<button class="btn btn-default btn-xs" data-act="delete-view">${e(__("Delete view"))}</button>
			</div></div>`;
	}

	bindFilters() {
		this.$body.find("[data-filter]").on("change", (ev) => {
			const el = ev.target;
			const name = el.dataset.filter;
			if (el.value === "") delete this.filters[name];
			else this.filters[name] = el.type === "number" ? Number(el.value) : el.value;
			this.pageNo = 1;
			this.load();
		});
		this.$body.find("[data-sort]").on("change", (ev) => {
			this.sort = ev.target.value;
			this.pageNo = 1;
			this.load();
		});
		this.$body.find("[data-views]").on("change", (ev) => {
			const view = (this.views || []).find((v) => v.name === ev.target.value);
			if (!view) return;
			this.filters = Object.assign({}, view.filters);
			this.sort = view.sort || "best";
			this.pageNo = 1;
			this.tab = "queue";
			this.load();
		});
	}

	renderViews() {
		const e = frappe.utils.escape_html;
		const $sel = this.$body.find("[data-views]");
		if (!$sel.length) return;
		$sel.html(
			`<option value="">${e(__("Choose a view"))}</option>` +
				(this.views || []).map((v) => `<option value="${e(v.name)}">${e(v.name)}</option>`).join("")
		);
	}

	scoreText(v) {
		return v === null || v === undefined || v === "" ? "–" : Math.round(v);
	}

	renderTable() {
		const e = frappe.utils.escape_html;
		// Plain-language contact check: green when the number or address looks usable, red when it does not.
		const tone = (v) =>
			["Mobile", "Landline", "Valid", "Company address", "Role address (company)"].includes(v)
				? "text-success"
				: v === "Invalid" || v === "Check number"
				? "text-danger"
				: "text-muted";
		const contact = (p) =>
			[
				p.phone ? `${e(p.phone)} <span class="${tone(p.phone_status)}">(${e(__(p.phone_status || ""))})</span>` : "",
				p.email ? `${e(p.email)} <span class="${tone(p.email_status)}">(${e(__(p.email_status || ""))})</span>` : "",
			]
				.filter(Boolean)
				.join("<br>") || "–";
		const s = (v) => this.scoreText(v);
		const body = this.rows
			.map(
				(p) => `<tr>
				<td><input type="checkbox" class="review-select" data-name="${e(p.name)}" ${this.selected.has(p.name) ? "checked" : ""}></td>
				<td><a href="/app/sales-prospect/${encodeURIComponent(p.name)}">${e(p.business_name)}</a>
					${p.possible_duplicate_of ? `<div class="small text-warning">${e(__("Possible duplicate of"))} ${e(p.possible_duplicate_of)}
						<a href="#" data-act="duplicate" data-name="${e(p.name)}">${e(__("Compare"))}</a></div>` : ""}
					<div class="small text-muted">${e(p.industry || "")} · ${e(p.city || "")} ${p.source_type ? "· " + e(p.source_type) : ""}</div>
					${p.tags ? `<div class="small text-muted">${e(p.tags)}</div>` : ""}
					${p.identity_confidence ? `<div class="small ${p.identity_confidence >= 60 ? "text-success" : "text-muted"}" title="${e(p.identity_notes || "")}">
						${e(__("Identity {0}% · {1} source(s)", [s(p.identity_confidence), (p.sources_seen || "").split("\n").filter(Boolean).length || 1]))}</div>` : ""}</td>
				<td>${/^https?:\/\//i.test(p.website || "") ? `<a href="${e(p.website)}" target="_blank" rel="noopener noreferrer">${e(p.website)}</a>` : e(p.website || "–")}
					<div><a href="#" class="small" data-act="origins" data-name="${e(p.name)}">${e(__("Where this came from"))}</a></div></td>
				<td>${e(__(p.qualification_status || "Not scored"))}</td>
				<td><b>${p.deal_probability ? s(p.deal_probability) + "%" : "–"}</b>
					<div><a href="#" class="small" data-act="explain" data-name="${e(p.name)}">${e(__("Why this score"))}</a></div></td>
				<td>${s(p.fit_score)}${p.ai_fit_score ? ` <span class="text-muted small">(AI ${s(p.ai_fit_score)})</span>` : ""}</td>
				<td>${s(p.buying_signal_score)}</td>
				<td>${s(p.evidence_confidence)}</td>
				<td>${e(__(p.contactability || ""))}</td>
				<td class="small">${contact(p)}</td>
				<td>${p.latest_research ? `<a href="/app/sales-research-report/${encodeURIComponent(p.latest_research)}">${e(__("Evidence"))}</a>` : e(__(p.research_status || ""))}</td>
			</tr>`
			)
			.join("");
		this.$body.find(".rsa-list").html(`<div style="overflow-x:auto"><table class="table table-hover">
			<thead><tr>
				<th><input type="checkbox" class="review-all" data-act="all" title="${e(__("Select this page"))}"></th>
				<th>${e(__("Business"))}</th><th>${e(__("Website"))}</th><th>${e(__("Result"))}</th>
				<th>${e(__("Deal probability"))}</th><th>${e(__("Fit"))}</th><th>${e(__("Buying signal"))}</th><th>${e(__("Evidence"))}</th>
				<th>${e(__("Contact"))}</th><th>${e(__("Phone and email check"))}</th><th>${e(__("Research"))}</th>
			</tr></thead>
			<tbody>${body || `<tr><td colspan="11" class="text-muted">${e(__("Nothing to review"))}</td></tr>`}</tbody>
		</table></div>`);
	}

	renderNotInCrm() {
		const e = frappe.utils.escape_html;
		const next = { research: __("Research again"), sync: __("Try the CRM sync again"), none: "" };
		const body = this.rows
			.map(
				(p) => `<tr>
				<td><input type="checkbox" class="review-select" data-name="${e(p.name)}" ${this.selected.has(p.name) ? "checked" : ""}></td>
				<td><a href="/app/sales-prospect/${encodeURIComponent(p.name)}">${e(p.business_name || p.name)}</a>
					<div class="small text-muted">${e(p.city || "")} ${p.source_type ? "· " + e(p.source_type) : ""}</div></td>
				<td>${e(p.reason.text)}</td>
				<td>${p.reason.action !== "none" ? `<button class="btn btn-default btn-xs" data-act="fix" data-name="${e(p.name)}" data-fix="${e(p.reason.action)}">${e(next[p.reason.action] || "")}</button>` : ""}</td>
			</tr>`
			)
			.join("");
		this.$body.find(".rsa-list").html(`<p class="text-muted">${e(
			__("These are approved, but no CRM lead has been made. Some sources only let us keep a business name for a short time until the website confirms it.")
		)}</p><div style="overflow-x:auto"><table class="table table-hover"><thead><tr>
			<th></th><th>${e(__("Business"))}</th><th>${e(__("Why it is not in the CRM"))}</th><th>${e(__("What to do"))}</th>
			</tr></thead><tbody>${body || `<tr><td colspan="4" class="text-muted">${e(__("Everything approved is in the CRM."))}</td></tr>`}</tbody></table></div>`);
	}

	renderPager() {
		const e = frappe.utils.escape_html;
		const d = this.data || {};
		if (!d.total && d.total !== 0) return;
		const pages = Math.max(1, Math.ceil(d.total / (d.page_size || 50)));
		const from = d.total ? (d.page - 1) * d.page_size + 1 : 0;
		const to = Math.min(d.total, d.page * d.page_size);
		this.$body.find(".rsa-pager").html(`
			<span>${e(__("{0}–{1} of {2}", [from, to, d.total]))}${d.capped ? " · " + e(__("Showing the first {0} that match the check.", [3000])) : ""}</span>
			<button class="btn btn-default btn-xs" data-act="prev" ${d.page <= 1 ? "disabled" : ""}>${e(__("Previous"))}</button>
			<span>${e(__("Page {0} of {1}", [d.page, pages]))}</span>
			<button class="btn btn-default btn-xs" data-act="next" ${d.page >= pages ? "disabled" : ""}>${e(__("Next"))}</button>`);
	}

	renderBulk() {
		const e = frappe.utils.escape_html;
		const n = this.selected.size;
		const approver = this.options && this.options.can_approve;
		if (!n) {
			this.$body.find(".rsa-bulk").html(
				`<div class="text-muted small" style="margin-bottom:6px">${e(__("Tick prospects to act on several at once (up to {0}).", [RSA_MAX_SELECTED]))}</div>`
			);
			return;
		}
		const btn = (act, label) => `<button class="btn btn-default btn-xs" data-act="bulk" data-bulk="${act}">${e(label)}</button>`;
		this.$body.find(".rsa-bulk").html(`<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px;padding:8px;background:var(--control-bg,#f4f5f6);border-radius:6px">
			<b>${e(__("{0} selected", [n]))}</b>
			${approver ? btn("approve", __("Approve")) : ""}${btn("defer", __("Defer"))}${approver ? btn("reject", __("Reject")) : ""}
			${btn("research", __("Research again"))}${btn("tag", __("Add tag"))}
			${approver ? btn("assign", __("Assign owner")) + btn("campaign", __("Add to campaign")) + btn("list", __("Add to list")) : ""}
			<button class="btn btn-link btn-xs" data-act="unselect">${e(__("Clear selection"))}</button></div>`);
	}

	// ---------------------------------------------------------------- events

	onSelect(ev) {
		const name = ev.target.dataset.name;
		if (ev.target.checked) {
			if (this.selected.size >= RSA_MAX_SELECTED) {
				ev.target.checked = false;
				return frappe.show_alert({ message: __("You can select up to {0} at a time.", [RSA_MAX_SELECTED]), indicator: "orange" });
			}
			this.selected.add(name);
		} else this.selected.delete(name);
		this.renderBulk();
	}

	onAction(ev) {
		const el = ev.currentTarget;
		const act = el.dataset.act;
		if (el.tagName === "A") ev.preventDefault();
		if (act === "tab") {
			const t = el.dataset.tab;
			this.pageNo = 1;
			this.selected.clear();
			if (t.startsWith("s:")) {
				this.tab = "queue";
				if (t.length > 2) this.filters.review_status = t.slice(2);
				else this.filters.review_status = "";
			} else this.tab = t;
			this.load();
		} else if (act === "clear") {
			this.filters = { review_status: this.filters.review_status || "" };
			this.pageNo = 1;
			this.load();
		} else if (act === "prev" || act === "next") {
			this.pageNo += act === "next" ? 1 : -1;
			this.load();
		} else if (act === "all") {
			const on = el.checked;
			this.$body.find(".review-select").each((_, box) => {
				if (on && this.selected.size >= RSA_MAX_SELECTED) return;
				box.checked = on;
				on ? this.selected.add(box.dataset.name) : this.selected.delete(box.dataset.name);
			});
			this.renderBulk();
		} else if (act === "unselect") {
			this.selected.clear();
			this.$body.find(".review-select").prop("checked", false);
			this.renderBulk();
		} else if (act === "bulk") this.bulk(el.dataset.bulk);
		else if (act === "explain") this.explain(el.dataset.name);
		else if (act === "origins") this.origins(el.dataset.name);
		else if (act === "duplicate") this.duplicate(el.dataset.name);
		else if (act === "save-view") this.saveView();
		else if (act === "delete-view") this.deleteView();
		else if (act === "fix") this.runBulk(el.dataset.fix === "research" ? "research" : "sync", [el.dataset.name], {});
	}

	// ---------------------------------------------------------------- bulk actions

	bulk(action) {
		const names = [...this.selected];
		if (!names.length) return frappe.msgprint(__("Select prospects first."));
		const o = this.options;
		const ask = (title, fields, run) =>
			frappe.prompt(fields, (v) => run(v), title, __("Do it"));
		const confirmFirst = (text, run) => frappe.confirm(text, run);
		if (action === "tag") {
			ask(__("Add a tag"), [{ fieldname: "tags", label: __("Tags (separate with commas)"), fieldtype: "Data", reqd: 1 }], (v) =>
				this.runBulk("tag", names, { tags: v.tags })
			);
		} else if (action === "assign") {
			ask(__("Assign an owner"), [
				{ fieldname: "user", label: __("Owner"), fieldtype: "Select", reqd: 1, options: [""].concat(o.owners.map((u) => u.user)).join("\n"), description: o.owners.map((u) => u.name).join(", ") },
			], (v) => this.runBulk("assign", names, { user: v.user }));
		} else if (action === "campaign") {
			const open = o.campaigns.filter((c) => ["Draft", "Pending Approval"].includes(c.status) && !c.pilot_mode);
			if (!open.length) return frappe.msgprint(__("There is no draft campaign to add people to. Make a campaign first (people cannot be added to a campaign that is already approved)."));
			ask(__("Add to a campaign"), [{ fieldname: "campaign", label: __("Campaign"), fieldtype: "Select", reqd: 1, options: [""].concat(open.map((c) => c.name)).join("\n"), description: open.map((c) => c.campaign_name || c.name).join(", ") }], (v) =>
				this.runBulk("campaign", names, { campaign: v.campaign })
			);
		} else if (action === "list") {
			if (!o.lists.length) return frappe.msgprint(__("No list of specific people yet. Make one in Audiences first."));
			ask(__("Add to a list"), [{ fieldname: "list", label: __("List"), fieldtype: "Select", reqd: 1, options: [""].concat(o.lists.map((l) => l.name)).join("\n"), description: o.lists.map((l) => l.audience_name || l.name).join(", ") }], (v) =>
				this.runBulk("list", names, { list: v.list })
			);
		} else if (action === "approve") {
			confirmFirst(__("Approve {0} prospects? Approved leads are copied to the CRM.", [names.length]), () => this.runBulk("approve", names, {}));
		} else if (action === "reject") {
			confirmFirst(__("Reject {0} prospects?", [names.length]), () => this.runBulk("reject", names, {}));
		} else this.runBulk(action, names, {});
	}

	runBulk(action, names, options) {
		this.call("bulk_action", { action, prospects: names, options }).then((d) => {
			this.showResults(d);
			names.forEach((n) => d.results.find((r) => r.name === n && r.ok) && this.selected.delete(n));
			this.load();
		});
	}

	showResults(d) {
		const e = frappe.utils.escape_html;
		const names = {};
		this.rows.forEach((r) => (names[r.name] = r.business_name));
		const dlg = new frappe.ui.Dialog({ title: __("Result"), size: "large" });
		dlg.$body.html(`<p><b class="text-success">${e(__("{0} done", [d.done]))}</b>${
			d.failed ? ` · <b class="text-danger">${e(__("{0} not done", [d.failed]))}</b>` : ""
		}</p><div style="max-height:50vh;overflow:auto"><table class="table table-sm"><tbody>${d.results
			.map(
				(r) => `<tr><td>${e(names[r.name] || r.name)}</td>
				<td class="${r.ok ? "text-success" : "text-danger"}">${e(r.ok ? __("Done") : __("Not done"))}</td><td>${e(r.message)}</td></tr>`
			)
			.join("")}</tbody></table></div>`);
		dlg.show();
	}

	// ---------------------------------------------------------------- score drawer

	explain(name) {
		this.call("get_score_explanation", { prospect: name }).then((d) => {
			const e = frappe.utils.escape_html;
			const s = (v) => this.scoreText(v);
			const list = (items) => (items.length ? `<ul>${items.map((i) => `<li>${e(i)}</li>`).join("")}</ul>` : `<p class="text-muted">–</p>`);
			const dlg = new frappe.ui.Dialog({ title: e(d.business_name || d.prospect), size: "large" });
			dlg.$body.html(`
				<p><b>${e(__("Result"))}:</b> ${e(__(d.result || "Not scored"))}${d.overridden ? ` <span class="text-muted">(${e(__("changed by a person"))}${d.override_reason ? ": " + e(d.override_reason) : ""})</span>` : ""}</p>
				<table class="table table-sm" style="max-width:420px"><tbody>
					<tr><td>${e(__("Fit"))}</td><td>${s(d.scores.fit)}</td></tr>
					<tr><td>${e(__("Buying signal"))}</td><td>${s(d.scores.buying_signal)}</td></tr>
					<tr><td>${e(__("Evidence"))}</td><td>${s(d.scores.evidence)}</td></tr>
					<tr><td>${e(__("Chance of a deal"))}</td><td>${d.scores.deal_probability ? s(d.scores.deal_probability) + "%" : "–"}</td></tr>
					<tr><td>${e(__("How reachable"))}</td><td>${e(__(d.contactability || "–"))}</td></tr>
					${d.parts.map((p) => `<tr class="text-muted"><td>${e(__(p.label))}</td><td>${s(p.value)}</td></tr>`).join("")}
				</tbody></table>
				<h6>${e(__("Why it scored this way"))}</h6>${d.has_score ? list(d.why) : `<p class="text-muted">${e(__("Not scored yet. Research it first."))}</p>`}
				<h6>${e(__("What we do not know yet"))}</h6>${list(d.unknowns)}
				${d.ai_reasoning ? `<h6>${e(__("The AI's view"))}</h6><p>${e(d.ai_reasoning)}</p>${list(d.ai_risks)}` : ""}
				${d.identity_confidence ? `<p class="small text-muted">${e(__("Identity {0}%", [s(d.identity_confidence)]))} ${e(d.identity_notes)}</p>` : ""}
				${d.evidence_report ? `<p><a href="/app/sales-research-report/${encodeURIComponent(d.evidence_report)}">${e(__("Open the evidence"))}</a></p>` : ""}`);
			dlg.show();
		});
	}

	// ---------------------------------------------------------------- duplicates

	origins(name) {
		frappe.call({ method: "reckon_sales_agent.api_v1_provenance.get_field_origins", type: "GET", args: { prospect: name } }).then((r) => {
			const e = frappe.utils.escape_html;
			const rows = (r.message && r.message.rows) || [];
			const level = { high: __("High"), medium: __("Medium"), low: __("Low"), unknown: __("Not recorded") };
			const line = (x) => `<tr><td class="text-muted">${e(__(x.label))}</td><td>${e(x.value || "–")}</td>
				<td>${e(__("From {0}", [x.source]))}${x.restricted ? ` <span class="text-muted">(${e(__("limited keeping time"))})</span>` : ""}</td>
				<td>${e(level[x.confidence])}${x.percent != null ? ` ${e(x.percent)}%` : ""}</td>
				<td>${x.other_value ? e(__("Another value seen: {0}", [x.other_value])) : ""}</td></tr>`;
			const dlg = new frappe.ui.Dialog({ title: __("Where this came from"), size: "large" });
			dlg.$body.html(rows.length ? `<table class="table table-sm"><thead><tr><th></th><th>${e(__("Value"))}</th><th>${e(__("Source"))}</th>
				<th>${e(__("How sure"))}</th><th></th></tr></thead><tbody>${rows.map(line).join("")}</tbody></table>`
				: `<p class="text-muted">${e(__("Nothing recorded yet. Research this prospect to see where its details come from."))}</p>`);
			dlg.show();
		});
	}

	duplicate(name) {
		this.call("get_duplicate_pair", { prospect: name }).then((pair) => {
			const e = frappe.utils.escape_html;
			const fields = [
				["business_name", __("Business")], ["city", __("City")], ["address", __("Address")], ["website", __("Website")],
				["phone", __("Phone")], ["email", __("Email")], ["industry", __("Industry")], ["source_type", __("Where it came from")],
				["review_status", __("Review status")], ["fit_score", __("Fit")], ["tags", __("Tags")],
			];
			const row = ([key, label]) =>
				`<tr class="${pair.same.includes(key) ? "text-success" : ""}"><td class="text-muted">${e(label)}</td><td>${e(pair.a[key] ?? "")}</td><td>${e(pair.b[key] ?? "")}</td></tr>`;
			const dlg = new frappe.ui.Dialog({ title: __("Possible duplicate"), size: "extra-large" });
			dlg.$body.html(`<table class="table table-sm"><thead><tr><th></th>
				<th>${e(__("This one"))} (${e(pair.a.name)})</th><th>${e(__("Possible match"))} (${e(pair.b.name)})</th></tr></thead>
				<tbody>${fields.map(row).join("")}</tbody></table>
				<div class="rsa-merge-preview"></div><div class="rsa-merge-buttons" style="display:flex;gap:8px;flex-wrap:wrap"></div>`);
			dlg.show();
			const $btns = dlg.$body.find(".rsa-merge-buttons");
			const add = (label, fn) => $('<button class="btn btn-default btn-sm"></button>').text(label).on("click", fn).appendTo($btns);
			if (pair.can_merge) {
				add(__("Preview the merge into the match"), () => this.mergePreview(dlg, pair.a.name, pair.b.name));
				add(__("Preview the merge into this one"), () => this.mergePreview(dlg, pair.b.name, pair.a.name));
			} else $btns.append($("<span class='text-muted'></span>").text(__("One of these was already merged.")));
			frappe.call({ method: RSA_MERGE_API + "get_last_merge", type: "GET", args: { prospect: pair.a.name } }).then((r) => {
				if (r.message) add(__("Undo the last merge into this one"), () => this.undo(dlg, pair.a.name));
			});
			frappe.call({ method: RSA_MERGE_API + "get_last_merge", type: "GET", args: { prospect: pair.b.name } }).then((r) => {
				if (r.message) add(__("Undo the last merge into the match"), () => this.undo(dlg, pair.b.name));
			});
		});
	}

	mergePreview(dlg, duplicate, keep) {
		frappe.call({ method: RSA_MERGE_API + "get_merge_preview", type: "GET", args: { prospect: duplicate, merge_into: keep } }).then((r) => {
			const e = frappe.utils.escape_html;
			const p = r.message || {};
			const set = p.fields_changed || [];
			const moved = p.records_moved || {};
			dlg.$body.find(".rsa-merge-preview").html(`<div class="alert alert-info" style="margin-top:8px">
				<b>${e(__("Merge {0} into {1}", [duplicate, keep]))}</b>
				${p.match ? `<div>${e(__("Match {0}%", [Math.round((p.match.confidence || 0) * 100)]))} ${(p.match.reasons || []).map(e).join(" · ")}</div>` : ""}
				<div>${e(__("Fields filled in: {0}", [set.join(", ") || "–"]))}</div>
				<div>${e(__("Records moved: {0}", [Object.keys(moved).map((k) => k + " " + moved[k]).join(", ") || "–"]))}</div>
				<div class="small">${e(__("Nothing is deleted. You can undo the last merge."))}</div>
				<button class="btn btn-primary btn-sm rsa-do-merge" style="margin-top:6px">${e(__("Merge"))}</button></div>`);
			dlg.$body.find(".rsa-do-merge").on("click", () =>
				frappe.call({ method: RSA_MERGE_API + "merge_prospect", args: { prospect: duplicate, merge_into: keep } }).then(() => {
					frappe.show_alert({ message: __("Merged"), indicator: "green" });
					dlg.hide();
					this.load();
				})
			);
		});
	}

	undo(dlg, keep) {
		frappe.confirm(__("Undo the last merge into {0}?", [keep]), () =>
			frappe.call({ method: RSA_MERGE_API + "undo_merge", args: { prospect: keep } }).then(() => {
				frappe.show_alert({ message: __("Merge undone"), indicator: "green" });
				dlg.hide();
				this.load();
			})
		);
	}

	// ---------------------------------------------------------------- saved views

	saveView() {
		frappe.prompt([{ fieldname: "name", label: __("Name"), fieldtype: "Data", reqd: 1 }], (v) =>
			this.call("save_view", { name: v.name, filters: this.filters, sort: this.sort }).then((views) => {
				this.views = views;
				this.renderViews();
				frappe.show_alert({ message: __("View saved"), indicator: "green" });
			}), __("Save this view"), __("Save"));
	}

	deleteView() {
		const name = this.$body.find("[data-views]").val();
		if (!name) return frappe.msgprint(__("Choose a view first."));
		this.call("delete_view", { name }).then((views) => {
			this.views = views;
			this.renderViews();
		});
	}
}
