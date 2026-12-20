// Lead Finder Studio: your business & market research -> source -> targeting -> campaign & schedule -> launch.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["lead-finder"].on_page_load = function (wrapper) {
		// Keyboard users must see where they are: every field, link and button gets a clear focus ring.
		if (!document.getElementById("rsa-focus-lead-finder")) {
			$(`<style id="rsa-focus-lead-finder">.page-container[data-page-route="lead-finder"] :is(button, input, select, textarea, a, th[tabindex]):focus-visible { outline: 3px solid var(--aura-accent, var(--primary)); outline-offset: 2px; }</style>`).appendTo(document.head);
		}
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Lead Finder Studio"), single_column: true });
		page.add_inner_button(__("Review new leads"), () => frappe.set_route("sales-review"));
		page.add_inner_button(__("Sales Analytics"), () => frappe.set_route("sales-analytics"));
		wrapper.studio = new LeadFinderStudio(page);
	};

	frappe.pages["lead-finder"].on_page_show = function (wrapper) {
		wrapper.studio && wrapper.studio.load();
	};

	frappe.pages["lead-finder"].on_page_hide = function (wrapper) {
		wrapper.studio && wrapper.studio.stop_polling();
	};

	const LFS_API = "reckon_sales_agent.api_studio.";
	const LFS_ICONS = {
		map: '<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14M15 6v14"/>',
		pin: '<path d="M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z"/><circle cx="12" cy="10" r="2.5"/>',
		browser: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M7 6.5h.01M10 6.5h.01"/>',
		search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
		globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 2.5 15.3 0 18M12 3c-2.5 2.7-2.5 15.3 0 18"/>',
		file: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
		spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 17l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z"/>',
		check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
	};
	const BD_CITIES = ["Dhaka", "Chattogram", "Gazipur", "Narayanganj", "Sylhet", "Khulna", "Rajshahi", "Barishal",
		"Rangpur", "Mymensingh", "Cumilla", "Bogura", "Cox's Bazar", "Jashore"];

	function lfs_icon(name, size = 20) {
		return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
			stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${LFS_ICONS[name] || LFS_ICONS.spark}</svg>`;
	}
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	// "9:30:00" (Frappe Time) -> "09:30"
	const hhmm = (t) => {
		const [h, m] = String(t || "").split(":");
		return h && m ? `${h.padStart(2, "0")}:${m.padStart(2, "0")}` : "";
	};
	const lines = (v) => (v || "").split("\n").map((s) => s.trim()).filter(Boolean);

	class LeadFinderStudio {
		constructor(page) {
			this.page = page;
			this.$root = $('<div class="lfs"></div>').appendTo(page.main);
			this.step = 1;
			this.state = { connector: null, connectorType: null, profile: null, chips: {}, locations: [], job: null };
			this.timer = null;
		}

		call(method, args) {
			return frappe.xcall(LFS_API + method, args || {});
		}

		load() {
			return this.call("bootstrap").then((data) => {
				this.data = data;
				if (!this.started) {
					// First visit: start with the business; once a market brief is approved, start at the sources.
					this.started = true;
					const brief = (data.business || {}).brief;
					this.step = brief && brief.status === "Approved" ? 2 : 1;
				}
				this.render();
			});
		}

		stop_polling() {
			clearTimeout(this.timer);
			this.timer = null;
		}

		// ---------------------------------------------------------------- layout
		render() {
			const w = this.data.workers || {};
			const worker = !w.known
				? `<span class="lfs-pill"><span class="dot"></span>${__("Worker status unknown")}</span>`
				: w.long
					? `<span class="lfs-pill ok"><span class="dot"></span>${__("Background worker online")}</span>`
					: `<span class="lfs-pill bad"><span class="dot"></span>${__("No background worker for jobs")}</span>`;
			const usage = this.data.usage || {};
			const disc = usage["Discovery Result"] || { used: 0, limit: 0 };
			this.$root.html(`
				<div class="lfs-hero">
					<div>
						<h2>${__("Find your next customers")}</h2>
						<p>${__("Pick a source, describe who you sell to, and let the agent find, research and score leads for you.")}</p>
					</div>
					<div class="lfs-pills">
						${worker}
						<span class="lfs-pill"><span class="dot"></span>${__("{0} of {1} leads this month", [disc.used, disc.limit])}</span>
						${this.data.ai_available ? `<span class="lfs-pill ok"><span class="dot"></span>${__("AI assist on")}</span>`
							: (this.data.ai_badge && this.data.ai_badge.label ? `<span class="lfs-pill" title="${e(__("Ask your administrator to check the AI key in Integrations."))}"><span class="dot"></span>${__(this.data.ai_badge.label)}</span>` : "")}
					</div>
				</div>
				<div class="lfs-steps">${[__("Your business"), __("Source"), __("Who to find"), __("Campaign & schedule"), __("Launch")]
					.map((label, i) => `<div class="lfs-step ${i + 1 === this.step ? "active" : i + 1 < this.step ? "done" : ""}" data-step="${i + 1}">
						<span class="num">${i + 1 < this.step ? lfs_icon("check", 14) : i + 1}</span><span class="label">${e(label)}</span></div>`)
					.join("")}</div>
				<div class="lfs-limits"></div>
				<div class="lfs-body"></div>
				<div class="lfs-recent"></div>`);
			if (window.rsa_limits) window.rsa_limits.mount(this.$root.find(".lfs-limits"), ["capture", "ai"]);
			// Any step can be opened at any time; what is still missing is shown on the step itself.
			this.$root.find(".lfs-step").attr({ role: "button", tabindex: 0 })
				.on("click keydown", (ev) => {
					if (ev.type === "keydown" && ev.key !== "Enter" && ev.key !== " ") return;
					ev.preventDefault();
					const to = Number(ev.currentTarget.dataset.step);
					if (to !== this.step) this.go(to);
				});
			const body = this.$root.find(".lfs-body");
			[null, this.render_business, this.render_source, this.render_targeting, this.render_campaign, this.render_launch][this.step].call(this, body);
			this.render_recent(this.$root.find(".lfs-recent"));
			body.children(".lfs-panel").each((i, el) => this.collapsible($(el), `${this.step}_${i}`));
			this.collapsible(this.$root.find(".lfs-recent"), "recent");
		}

		// A section folds away by its heading; whether it was left folded is remembered.
		collapsible($box, key) {
			const $head = $box.children().first();
			if (!$head.length || $box.data("lfs-col")) return;
			$box.data("lfs-col", true).addClass("lfs-collapsible");
			const $body = $('<div class="lfs-sec-body"></div>');
			$head.nextAll().appendTo($body);
			$body.appendTo($box);
			let closed = false;
			try { closed = localStorage.getItem(`lfs_closed_${key}`) === "1"; } catch (err) { /* private window */ }
			$box.toggleClass("closed", closed);
			$head.addClass("lfs-sec-head").attr({ role: "button", tabindex: 0, "aria-expanded": String(!closed) })
				.on("click keydown", (ev) => {
					if (ev.type === "keydown" && ev.key !== "Enter" && ev.key !== " ") return;
					if ($(ev.target).closest("a, input, select, textarea, .lfs-state").length) return;
					ev.preventDefault();
					const shut = !$box.hasClass("closed");
					$box.toggleClass("closed", shut);
					$head.attr("aria-expanded", String(!shut));
					try { localStorage.setItem(`lfs_closed_${key}`, shut ? "1" : "0"); } catch (err) { /* private window */ }
				});
		}

		// Pages for a list of rows: ten at a time. The list is rebuilt now and then (progress polling), so call this after each fill.
		pageify($list, key, size = 10) {
			this.pg = this.pg || {};
			const v = (this.pg[key] = this.pg[key] || { page: 1 });
			let $bar = $list.next(".lfs-pager");
			if (!$bar.length) {
				$bar = $('<div class="lfs-pager"><span class="meta lfs-pg-info"></span><span class="lfs-pg-btns"></span></div>').insertAfter($list);
				$bar.on("click", ".lfs-pg:not([disabled])", (ev) => { v.page = Number(ev.currentTarget.dataset.page); this.pageify($list, key, size); });
			}
			const $rows = $list.children(".lfs-row").not(".meta");
			const pages = Math.max(1, Math.ceil($rows.length / size));
			v.page = Math.min(Math.max(1, v.page), pages);
			const from = (v.page - 1) * size;
			$rows.each((i, el) => $(el).toggle(i >= from && i < from + size));
			$bar.toggle(pages > 1);
			$bar.find(".lfs-pg-info").text(__("{0}–{1} of {2}", [from + 1, Math.min(from + size, $rows.length), $rows.length]));
			const near = [...new Set([1, pages, v.page - 1, v.page, v.page + 1])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
			let last = 0;
			const btn = (label, to, cls = "", off = false) => `<button type="button" class="btn btn-xs btn-default lfs-pg ${cls}" data-page="${to}" ${off ? "disabled" : ""}>${label}</button>`;
			$bar.find(".lfs-pg-btns").html(btn("‹", v.page - 1, "", v.page === 1)
				+ near.map((n) => { const gap = n - last > 1 ? '<span class="lfs-gap">…</span>' : ""; last = n; return gap + btn(n, n, n === v.page ? "btn-primary" : ""); }).join("")
				+ btn("›", v.page + 1, "", v.page === pages));
		}

		go(step) {
			if (step !== 5) this.stop_polling();
			this.step = step;
			this.render();
			window.scrollTo({ top: 0, behavior: "smooth" });
		}

		actions(body, { back, next, nextLabel, nextIcon }) {
			const $a = $(`<div class="lfs-actions">
				${back ? `<button class="btn btn-default btn-sm lfs-back">${__("Back")}</button>` : "<span></span>"}
				<div class="right">${next ? `<button class="btn btn-primary btn-sm lfs-next">${nextIcon ? lfs_icon(nextIcon, 14) + " " : ""}${e(nextLabel || __("Continue"))}</button>` : ""}</div>
			</div>`).appendTo(body);
			$a.find(".lfs-back").on("click", back);
			$a.find(".lfs-next").on("click", next);
			return $a;
		}

		// ---------------------------------------------------------------- 1. your business & market research
		render_business(body) {
			const stored = (this.data.business || {}).profile || {};
			const biz = (this.state.biz = this.state.biz || { business_name: stored.business_name || "", what_we_sell: stored.what_we_sell || "",
				best_customers: stored.best_customers || "" });
			const canManage = this.data.can_manage;
			const panel = $(`<div class="lfs-panel"><h3>${__("Tell the agent about your business")}</h3>
				<p class="lead">${__("The agent researches your market on the web and proposes who to target, with search keywords in English and Bangla.")}</p>
				<div class="lfs-grid2">
					<div class="lfs-field"><label>${__("Business name")}</label>
						<input class="form-control lfs-bname" value="${e(biz.business_name)}"></div>
					<div class="lfs-field"><label>${__("What you sell")}</label>
						<input class="form-control lfs-what" value="${e(biz.what_we_sell)}" placeholder="${__("e.g. Distribution management software for FMCG and pharma distributors")}"></div>
					${this.chip_field("biz_products", __("Products and services"), __("e.g. DMS, van sales app"), stored.products)}
					${this.chip_field("biz_problems_solved", __("Problems you solve"), __("e.g. stock-outs, slow collections"), stored.problems_solved)}
					${this.chip_field("biz_target_industries", __("Target industries"), __("e.g. Pharmaceutical, FMCG"), stored.target_industries)}
					${this.chip_field("biz_business_types", __("Business types you sell to"), __("e.g. distributors, wholesalers, pharmacies"), stored.business_types)}
					${this.chip_field("biz_buyer_roles", __("Buyer roles"), __("e.g. owner, procurement manager"), stored.buyer_roles)}
					${this.chip_field("biz_regions", __("Regions you serve"), __("e.g. Dhaka, Chattogram"), stored.regions)}
					${this.chip_field("biz_size_signals", __("Signs of a good customer"), __("e.g. several branches, own warehouse"), stored.size_signals)}
					${this.chip_field("biz_competitors", __("Competitors (never leads)"), __("Company names"), stored.competitors)}
				</div>
				<div class="lfs-field lfs-mt14"><label>${__("Your best customers (Name | website | industry)")}</label>
					<textarea class="form-control lfs-best" rows="3" placeholder="${__("One per line. The agent looks for businesses like these.")}">${e(biz.best_customers)}</textarea>
					<div class="hint"><button type="button" class="btn btn-xs btn-default lfs-import">${__("Import from won CRM deals")}</button></div></div>
				<div class="lfs-brief"></div></div>`).appendTo(body);
			this.bind_chips(panel);
			panel.find(".lfs-bname").on("input", (ev) => (biz.business_name = ev.target.value));
			panel.find(".lfs-what").on("input", (ev) => (biz.what_we_sell = ev.target.value));
			panel.find(".lfs-best").on("input", (ev) => (biz.best_customers = ev.target.value));
			panel.find(".lfs-import").on("click", () => this.save_business().then(() => this.call("import_customers")).then((r) => {
				biz.best_customers = r.best_customers;
				panel.find(".lfs-best").val(r.best_customers);
				frappe.show_alert({ message: __("{0} customers imported from won deals", [r.added]), indicator: r.added ? "green" : "blue" });
			}));
			if (!canManage) panel.find("input, textarea, .lfs-import").prop("disabled", true);
			const $a = this.actions(body, {
				next: canManage ? () => this.save_business().then(() => this.call("research_market")).then((brief) => {
					this.state.briefName = brief;
					this.state.brief = null;
					return this.call("bootstrap").then((d) => ((this.data = d), this.render()));
				}) : null,
				nextLabel: __("Research my market"), nextIcon: "spark",
			});
			$(`<button class="btn btn-default btn-sm">${__("Skip, I know who to target")}</button>`).prependTo($a.find(".right")).on("click", () => this.go(2));
			if (canManage) {
				$(`<button class="btn btn-default btn-sm">${__("Save")}</button>`).prependTo($a.find(".right")).on("click", () =>
					this.save_business().then(() => frappe.show_alert({ message: __("Business profile saved"), indicator: "green" })));
			}
			const briefName = this.state.briefName || ((this.data.business || {}).brief || {}).name;
			if (briefName) this.load_brief(panel.find(".lfs-brief"), briefName);
		}

		save_business() {
			const biz = this.state.biz || {};
			const data = { business_name: biz.business_name, what_we_sell: biz.what_we_sell, best_customers: biz.best_customers };
			["products", "problems_solved", "target_industries", "business_types", "buyer_roles", "regions", "size_signals", "competitors"]
				.forEach((k) => (data[k] = (this.state.chips[`biz_${k}`] || []).join("\n")));
			return this.call("save_business", { data: JSON.stringify(data) });
		}

		load_brief(el, name) {
			this.call("market_brief", { brief: name }).then((brief) => {
				this.state.brief = brief;
				this.render_brief(el, brief);
				if (brief.status === "Researching" && this.step === 1) {
					clearTimeout(this.briefTimer);
					this.briefTimer = setTimeout(() => this.step === 1 && this.load_brief(el, name), 4000);
				}
			});
		}

		render_brief(el, b) {
			if (b.status === "Researching") {
				el.html(`<div class="lfs-panel lfs-mt16"><h3>${__("Researching your market...")}</h3>
					<p class="lead">${__("Reading the web about your industries, customers and competitors. This usually takes one to two minutes.")}</p>
					<div class="lfs-progress indeterminate"><div></div></div></div>`);
				return;
			}
			if (b.status === "Failed") {
				el.html(`<div class="lfs-note bad lfs-mt16"><b>${__("Market research failed")}</b>: ${e(b.error || "")}</div>`);
				return;
			}
			const host = (url) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch (x) { return url; } };
			const chips = (items, cls = "") => (items || []).map((v) => `<span class="lfs-chip lfs-mini ${cls}">${e(v)}</span>`).join("");
			const approved = b.status === "Approved";
			el.html(`<div class="lfs-panel lfs-mt16">
				<div class="lfs-between">
					<h3>${__("Your market brief")}</h3>
					<span class="lfs-state ${approved ? "Done" : "Running"}">${approved ? __("Approved") : __("Ready to review")}</span></div>
				<p class="lead">${e(b.summary || "")}</p>
				<div class="meta lfs-brief-meta">${b.method === "ai" ? __("AI research on {0} web pages", [b.sources.length]) : __("Built from your profile")}
					${b.providers_used ? " &middot; " + e(b.providers_used) : ""}</div>
				<div class="lfs-segs">${b.segments.map((s) => `
					<label class="lfs-seg-card">
						<div class="lfs-seg-head"><input type="checkbox" class="lfs-keep" value="${e(s.name)}" ${s.include ? "checked" : ""} ${approved ? "disabled" : ""}>
							<b>${e(s.segment_name)}</b><span class="lfs-badge">${__("Priority {0}", [s.priority])}</span></div>
						<div class="lfs-seg-why">${e(s.fit_reason || "")}</div>
						<div class="lfs-seg-row"><span>${__("Search")}</span>${chips(s.keywords)}${chips(s.bangla_keywords, "bn")}</div>
						${s.business_types.length ? `<div class="lfs-seg-row"><span>${__("Buyers")}</span>${chips(s.business_types)}</div>` : ""}
						${s.locations.length ? `<div class="lfs-seg-row"><span>${__("Where")}</span>${chips(s.locations)}</div>` : ""}
						${s.buying_signals.length ? `<div class="lfs-seg-row"><span>${__("Signals")}</span>${chips(s.buying_signals)}</div>` : ""}
						${s.evidence_urls.length ? `<div class="lfs-seg-row"><span>${__("Evidence")}</span>${s.evidence_urls.map((u) =>
							`<a href="${e(u)}" target="_blank" rel="noopener noreferrer">${e(host(u))}</a>`).join(" &middot; ")}</div>` : ""}
					</label>`).join("")}</div>
				${b.unknowns.length ? `<details class="lfs-unknowns"><summary>${__("What the agent could not confirm ({0})", [b.unknowns.length])}</summary>
					<ul>${b.unknowns.map((u) => `<li>${e(u)}</li>`).join("")}</ul></details>` : ""}
				<div class="lfs-actions"><span></span><div class="right">
					${approved ? `<button class="btn btn-primary btn-sm lfs-to-source">${__("Continue to sources")}</button>`
						: `<button class="btn btn-primary btn-sm lfs-approve">${lfs_icon("check", 14)} ${__("Use these segments")}</button>`}</div></div>
			</div>`);
			el.find(".lfs-to-source").on("click", () => this.go(2));
			el.find(".lfs-approve").on("click", (ev) => {
				const keep = el.find(".lfs-keep:checked").map((_, x) => x.value).get();
				if (!keep.length) return frappe.msgprint(__("Keep at least one segment."));
				$(ev.currentTarget).prop("disabled", true);
				this.call("approve_market_brief", { brief: b.name, keep: JSON.stringify(keep) }).then((profiles) => {
					frappe.show_alert({ message: __("{0} targeting profiles created", [profiles.length]), indicator: "green" });
					this.state.profile = profiles[0];
					this.state.chips = {};
					this.state.form = null;
					this.state.locations_loaded = false;
					return this.call("bootstrap").then((d) => ((this.data = d), this.go(2)));
				}).catch(() => $(ev.currentTarget).prop("disabled", false));
			});
		}

		// ---------------------------------------------------------------- 2. source
		render_source(body) {
			const panel = $(`<div class="lfs-panel"><h3>${__("Where should the agent look?")}</h3>
				<p class="lead">${__("The easiest choice is Smart Sources: it searches every source set up for your company at once.")}</p></div>`).appendTo(body);
			const groups = {};
			this.data.catalog.forEach((c) => (groups[c.group] = groups[c.group] || []).push(c));
			// Most people only need the recommended source and their own list; the rest (named after their providers) are one click away.
			const SIMPLE = (group) => ["recommended", "your data"].includes(String(group || "").toLowerCase());
			const picked = this.data.catalog.find((x) => x.type === this.state.connectorType);
			const show_all = this.state.all_sources || (picked && !SIMPLE(picked.group));
			// The recommended source and your own data sit side by side in one row; the advanced groups stack below.
			const $row = $('<div class="lfs-grouprow"></div>').appendTo(panel);
			Object.entries(groups).forEach(([group, items]) => {
				if (!show_all && !SIMPLE(group)) return;
				const $group = $('<div class="lfs-group"></div>').appendTo(SIMPLE(group) ? $row : panel);
				$group.append(`<div class="lfs-group-title">${e(__(group))}</div>`);
				const grid = $('<div class="lfs-cards"></div>').appendTo($group);
				items.forEach((c) => {
					const badge = !c.available ? `<span class="lfs-badge off">${__("Not enabled")}</span>`
						: c.setup_problem ? `<span class="lfs-badge exp">${__("Needs a search key")}</span>`
						: c.ready ? `<span class="lfs-badge ready">${__("Ready")}</span>`
							: c.experimental ? `<span class="lfs-badge exp">${__("Experimental")}</span>` : "";
					const card = $(`<button type="button" class="lfs-card ${c.available ? "" : "disabled"} ${this.state.connectorType === c.type ? "selected" : ""}"
						title="${e(c.available ? __(c.subtitle) : c.reason)}">
						${badge}<div class="icon">${lfs_icon(c.icon)}</div>
						<div class="title">${e(__(c.title))}</div><div class="sub">${e(c.available ? (c.setup_problem || __(c.subtitle)) : c.reason)}</div></button>`).appendTo(grid);
					card.on("click", () => c.available && this.pick_source(c));
				});
			});
			// Smart Sources: show which sources it searches, as icons.
			const smart = this.state.connectorType === "multi_source" ? this.data.catalog.find((x) => x.type === "multi_source") : null;
			if (smart) {
				const inc = smart.includes || [];
				$(`<div class="lfs-includes"><div class="lfs-group-title">${__("Smart Sources searches these for you")}</div>
					${inc.length ? `<div class="lfs-inc-list">${inc.map((s) => `<div class="lfs-inc" title="${e(__(s.subtitle))}"><span class="icon">${lfs_icon(s.icon, 18)}</span>
						<span class="t">${e(__(s.title))}</span></div>`).join("")}</div>`
						: `<div class="lfs-note warn">${__("No lead source is switched on yet. Ask your system provider to enable one.")}</div>`}</div>`).appendTo(panel);
			}
			if (!show_all) {
				$(`<button type="button" class="btn btn-link btn-sm lfs-show-all">${__("Show all lead sources (advanced)")}</button>`).appendTo(panel)
					.on("click", () => { this.state.all_sources = true; this.render(); });
			}
			const setup = $('<div class="lfs-setup"></div>').appendTo(panel);
			if (this.state.connectorType) this.render_source_setup(setup);
			const $act = this.actions(body, { back: () => this.go(1), next: () => this.go(3), nextLabel: __("Continue") });
			// A greyed-out button must say why: tell people what is missing, in words next to the button.
			$act.find(".lfs-next").prop("disabled", !this.state.connector).attr("title", this.state.connector ? "" : __("Choose and set up a source first"));
			if (!this.state.connector) $(`<p class="lfs-hint" role="status"></p>`).text(__("Choose and set up a source first, then press Continue.")).insertAfter($act);
		}

		pick_source(c) {
			this.state.connectorType = c.type;
			this.state.connector = c.ready ? c.connector : null;
			this.render();
		}

		render_source_setup(el) {
			const c = this.data.catalog.find((x) => x.type === this.state.connectorType);
			if (c.ready) {
				el.html(`<div class="lfs-note">${lfs_icon("check", 14)} ${__("{0} is ready to use.", [e(c.title)])}</div>`);
				return;
			}
			if (!this.data.can_manage) {
				el.html(`<div class="lfs-note warn">${__("Ask a Sales Agent admin or manager to set up this source.")}</div>`);
				return;
			}
			const ownData = ["fixture", "manual_import"].includes(c.type);
			el.html(`<div class="lfs-panel lfs-mt14">
				<h3>${__("Set up {0}", [e(c.title)])}</h3>
				${c.needs_urls ? `<div class="lfs-field lfs-my10"><label>${__("Directory start URLs (one per line)")}</label>
					<textarea class="form-control lfs-urls" rows="3" placeholder="https://directory.example/members?q={keyword}&city={location}"></textarea>
					<div class="hint">${__("{keyword} and {location} are filled in for each search.")}</div></div>` : ""}
				${ownData ? "" : `<label class="lfs-toggle lfs-my10"><input type="checkbox" class="lfs-policy">
					<span><span class="t">${__("I confirm we may use this source")}</span><br>
					<span class="d">${__("Data is kept per your provider's retention rules and the source's terms.")}</span></span></label>`}
				<button class="btn btn-primary btn-sm lfs-enable">${__("Enable source")}</button>
				<div class="lfs-setup-result"></div></div>`);
			el.find(".lfs-enable").on("click", () => {
				if (!ownData && !el.find(".lfs-policy").is(":checked")) {
					frappe.msgprint(__("Please confirm you may use this source."));
					return;
				}
				this.call("setup_connector", {
					connector_type: c.type, confirm_policy: 1,
					start_urls: c.needs_urls ? el.find(".lfs-urls").val() : null,
				}).then((r) => {
					if (r.status === "ready") {
						frappe.show_alert({ message: __("Source ready"), indicator: "green" });
						this.state.connector = r.connector;
						this.load();
					} else {
						el.find(".lfs-setup-result").html(`<div class="lfs-note bad">${e(r.error || __("Not ready"))}</div>`);
					}
				});
			});
		}

		// ---------------------------------------------------------------- 2. targeting
		render_targeting(body) {
			const profiles = this.data.profiles || [];
			const p = profiles.find((x) => x.name === this.state.profile) || {};
			// Typed values live in state so any re-render (AI suggestions, loading locations) keeps them.
			const form = (this.state.form = this.state.form || {});
			if (form.pname == null) form.pname = p.profile_name || "";
			if (form.market == null) form.market = p.market || "B2B";
			const panel = $(`<div class="lfs-panel"><h3>${__("Who should the agent find?")}</h3>
				<p class="lead">${__("Type a word and press Enter to add it. Use English or Bangla.")}</p>
				<div class="lfs-grid2">
					<div class="lfs-field"><label>${__("Saved profile")}</label>
						<select class="form-control lfs-profile"><option value="">${__("New profile")}</option>
						${profiles.map((x) => `<option value="${e(x.name)}" ${x.name === this.state.profile ? "selected" : ""}>${e(x.profile_name)}</option>`).join("")}</select></div>
					<div class="lfs-field"><label>${__("Profile name")}</label>
						<input class="form-control lfs-pname" value="${e(form.pname)}" placeholder="${__("e.g. Pharmacies in Dhaka")}"></div>
					<div class="lfs-field"><label>${__("Market")}</label><div class="lfs-seg lfs-market">
						${["B2B", "B2B2C", "B2G"].map((m) => `<button type="button" data-v="${m}" class="${form.market === m ? "on" : ""}">${m}</button>`).join("")}</div></div>
					<div></div>
					${this.chip_field("keywords", __("Search keywords"), __("e.g. pharmacy, medicine shop, ফার্মেসি"), p.keywords)}
					${this.chip_field("b2b_segments", __("Buyer types (B2B segments)"), __("e.g. distributors, wholesalers"), p.b2b_segments)}
					${this.chip_field("industries", __("Industries"), __("e.g. Pharmaceutical"), p.industries)}
					${this.chip_field("interests", __("Needs your offer solves"), __("e.g. route planning, credit control"), p.interests)}
					${this.chip_field("locations", __("Locations"), __("Type Area, City and press Enter"), null)}
					${this.chip_field("exclude_keywords", __("Exclude businesses mentioning"), __("e.g. hospital"), p.exclude_keywords)}
				</div>
				<div class="lfs-terr"></div>
				<datalist id="lfs-cities">${BD_CITIES.map((c) => `<option value="${e(c)}">`).join("")}</datalist>
				<div class="lfs-ai"></div></div>`).appendTo(body);
			this.bind_chips(panel);
			this.render_territory(panel);
			if (this.state.profile && !this.state.locations_loaded) {
				this.call("profile_locations", { profile: this.state.profile }).then((rows) => {
					this.state.locations_loaded = true;
					this.state.chips.locations = rows.map((r) => [r.area, r.city].filter(Boolean).join(", "));
					this.render();
				});
			}
			panel.find(".lfs-profile").on("change", (ev) => {
				this.state.profile = ev.target.value || null;
				this.state.chips = {};
				this.state.form = null;
				this.state.locations_loaded = false;
				this.render();
			});
			panel.find(".lfs-pname").on("input", (ev) => (form.pname = ev.target.value));
			panel.find(".lfs-market button").on("click", (ev) => {
				form.market = ev.currentTarget.dataset.v;
				panel.find(".lfs-market button").removeClass("on");
				$(ev.currentTarget).addClass("on");
			});
			if (this.data.ai_available) {
				const ai = panel.find(".lfs-ai").html(`<div class="lfs-note">${lfs_icon("spark", 14)}
					${__("Let AI suggest more keywords, Bangla variants and buyer types.")}
					<button class="btn btn-xs btn-default lfs-suggest lfs-ml8">${__("Suggest with AI")}</button></div>`);
				ai.find(".lfs-suggest").on("click", () => this.save_profile(panel).then((name) =>
					frappe.xcall("reckon_sales_agent.api.suggest_targeting", { profile: name }).then((s) => {
						if (!s) return;
						["keywords", "b2b_segments", "industries", "exclude_keywords"].forEach((k) => {
							const extra = k === "keywords" ? [...(s.keywords || []), ...(s.bangla_keywords || [])] : s[k] || [];
							this.state.chips[k] = [...new Set([...(this.state.chips[k] || []), ...extra])];
						});
						frappe.show_alert({ message: __("AI suggestions added; remove any you don't want."), indicator: "blue" });
						this.render();
					})));
			}
			this.actions(body, {
				back: () => this.go(2),
				next: () => this.save_profile(panel).then(() => this.go(4)),
				nextLabel: __("Save & continue"),
			});
		}

		// Location and business-type pickers. Choosing adds chips to the same Locations and Search keywords boxes.
		render_territory(panel) {
			const $t = panel.find(".lfs-terr");
			const form = this.state.form;
			const addTo = (key, values) => {
				const list = this.state.chips[key] || (this.state.chips[key] = []);
				values.forEach((v) => !list.some((x) => x.toLowerCase() === v.toLowerCase()) && list.push(v));
				this.draw_chips(panel.find(`.lfs-chips[data-chip="${key}"]`));
				if (this.state.terr_notes) this.state.terr_notes();
			};
			const opt = (value, text, sel) => `<option value="${e(value)}" ${sel ? "selected" : ""}>${e(text)}</option>`;
			const bn = (x) => (x.bn ? `${x.name} (${x.bn})` : x.name);
			const draw = () => {
				const T = this.state.territory;
				if (this.state.territory_error) {
					return $t.html(`<div class="lfs-terr-msg" role="alert"><span>${__("We could not load the places right now. Please try again in a moment.")}</span>
						<button type="button" class="btn btn-default btn-sm lfs-terr-retry">${__("Try again")}</button></div>`)
						.find(".lfs-terr-retry").on("click", load);
				}
				if (!T) return $t.html(`<div class="hint" role="status">${__("Loading places and business types...")}</div>`);
				const code = form.country || "BD";
				const pick = (this.state.pick = this.state.pick || { division: "", district: "" });
				const div = T.bangladesh.find((d) => d.name === pick.division);
				const dist = div && div.districts.find((d) => d.name === pick.district);
				const country = T.countries.find((c) => c.code === code) || T.countries[0];
				const noCities = code !== "BD" && !(country.cities || []).length;
				const wide = code === "BD"
					? `<select class="form-control lfs-pick-div" aria-label="${__("Division")}"><option value="">${__("Division (all Bangladesh)")}</option>
						${T.bangladesh.map((d) => opt(d.name, bn(d), d.name === pick.division)).join("")}</select>
					   <select class="form-control lfs-pick-dist" aria-label="${__("District")}" ${div ? "" : "disabled"}><option value="">${__("District")}</option>
						${(div ? div.districts : []).map((d) => opt(d.name, bn(d), d.name === pick.district)).join("")}</select>
					   <select class="form-control lfs-pick-area" aria-label="${__("Area")}" ${dist && dist.areas.length ? "" : "disabled"}><option value="">${__("Area")}</option>
						${(dist ? dist.areas : []).map((a) => opt(a.label, bn(a))).join("")}</select>`
					: `<select class="form-control lfs-pick-city" aria-label="${__("City")}"><option value="">${__("City")}</option>
						${country.cities.map((c) => opt(c, c)).join("")}</select>`;
				$t.html(`<div class="lfs-grid2">
					<div class="lfs-field"><label>${__("Country to search in")}</label>
						<select class="form-control lfs-pick-country" aria-label="${__("Country to search in")}">${T.countries.map((c) => opt(c.code, bn(c), c.code === code)).join("")}</select>
						<div class="hint">${__("Phone numbers and local-business checks follow this country.")}</div></div>
					<div class="lfs-field"><label>${__("Add a place")}</label>
						<div class="lfs-pickrow">${wide}<button type="button" class="btn btn-default btn-sm lfs-pick-add" aria-label="${__("Add this place")}">${__("Add")}</button></div>
						${noCities ? `<div class="lfs-terr-empty">${__("No cities are listed for this country. Add the whole country to search all of it.")}</div>` : ""}
						<div class="lfs-terr-empty lfs-terr-noplace" role="status"></div>
						<div class="hint">${code === "BD"
							? __("Pick a division, district or area. Add a whole district to search each of its areas.")
							: __("Pick a major city, or add the whole country.")}
							${__("Big places are split into smaller areas automatically when you ask for more than {0} leads from one search.", [T.result_cap])}</div></div>
					<div class="lfs-field lfs-span"><label>${__("Business types (adds English and Bangla search words)")}</label>
						<div class="lfs-cats">${T.categories.map((c) => `<button type="button" class="lfs-cat ${(form.cats || []).includes(c.id) ? "on" : ""}"
							aria-pressed="${(form.cats || []).includes(c.id) ? "true" : "false"}" data-id="${e(c.id)}" title="${e(c.keywords.concat(c.keywords_bn).join(", "))}">${e(c.label)} <span class="bn">${e(c.label_bn)}</span></button>`).join("")}</div>
						<div class="lfs-terr-empty lfs-terr-nocat" role="status"></div></div>
				</div>`);
				const notes = () => {
					const noPlace = !(this.state.chips.locations || []).length;
					$t.find(".lfs-terr-noplace").text(noPlace ? __("No place chosen yet. Pick one above and press Add, or the agent searches your whole market.") : "").toggle(noPlace);
					const noCat = !(form.cats || []).length;
					$t.find(".lfs-terr-nocat").text(noCat ? __("No business type chosen yet. Tap one to add its search words.") : "").toggle(noCat);
				};
				this.state.terr_notes = notes;
				notes();
				$t.find(".lfs-pick-country").on("change", (ev) => {
					form.country = ev.target.value;
					this.state.pick = { division: "", district: "" };
					draw();
				});
				$t.find(".lfs-pick-div").on("change", (ev) => { pick.division = ev.target.value; pick.district = ""; draw(); });
				$t.find(".lfs-pick-dist").on("change", (ev) => { pick.district = ev.target.value; draw(); });
				$t.find(".lfs-pick-add").on("click", () => {
					const area = $t.find(".lfs-pick-area").val();
					const city = $t.find(".lfs-pick-city").val();
					if (code !== "BD") return addTo("locations", [city || country.name]);
					if (area) addTo("locations", [area]);
					else if (pick.district) addTo("locations", [pick.district]);
					else if (pick.division) addTo("locations", [`${pick.division} Division`]);
					else addTo("locations", ["Bangladesh"]);
				});
				$t.find(".lfs-cat").on("click", (ev) => {
					const cat = T.categories.find((c) => c.id === ev.currentTarget.dataset.id);
					const words = cat.keywords.slice(0, 3).concat(cat.keywords_bn.slice(0, 2));
					const cats = (form.cats = form.cats || []);
					const list = this.state.chips.keywords || (this.state.chips.keywords = []);
					if (cats.includes(cat.id)) {
						form.cats = cats.filter((x) => x !== cat.id);
						this.state.chips.keywords = list.filter((k) => !words.some((w) => w.toLowerCase() === k.toLowerCase()));
						this.draw_chips(panel.find('.lfs-chips[data-chip="keywords"]'));
					} else {
						cats.push(cat.id);
						addTo("keywords", words);
					}
					$(ev.currentTarget).toggleClass("on").attr("aria-pressed", $(ev.currentTarget).hasClass("on") ? "true" : "false");
					notes();
				});
			};
			const load = () => {
				this.state.territory_error = false;
				draw();
				frappe.call({ method: "reckon_sales_agent.api_territory.territory_catalog", type: "GET", silent: true })
					.then((r) => {
						if (!r || !r.message) throw new Error("empty");
						this.state.territory = r.message;
						draw();
					})
					.catch(() => {
						this.state.territory_error = true;
						draw();
					});
			};
			if (!this.state.territory) load();
			draw();
		}

		chip_field(key, label, placeholder, stored) {
			if (!this.state.chips[key]) this.state.chips[key] = key === "locations" ? [] : lines(stored);
			return `<div class="lfs-field"><label>${e(label)}</label>
				<div class="lfs-chips" data-chip="${key}" data-placeholder="${e(placeholder)}"></div></div>`;
		}

		bind_chips(panel) {
			panel.find(".lfs-chips").each((_, box) => this.draw_chips($(box)));
		}

		// Redraws one chip box only, so other typed fields on the page are untouched.
		draw_chips($box, focus = false) {
			const key = $box.data("chip");
			if (key === "locations" && this.state.terr_notes) setTimeout(() => this.state.terr_notes(), 0);
			const list = this.state.chips[key] || (this.state.chips[key] = []);
			$box.html(list.map((v, i) =>
				`<span class="lfs-chip">${e(v)}<button type="button" data-i="${i}" aria-label="${__("Remove")}">×</button></span>`).join("")
				+ `<input placeholder="${e($box.data("placeholder"))}" ${key === "locations" ? 'list="lfs-cities"' : ""}>`);
			const add = (raw) => {
				raw.split(key === "locations" ? /;/ : /[,;]/).map((s) => s.trim()).filter(Boolean).forEach((v) => {
					if (!list.some((x) => x.toLowerCase() === v.toLowerCase())) list.push(v);
				});
				this.draw_chips($box, true);
			};
			const $input = $box.find("input");
			$input.on("keydown", (ev) => {
				if ((ev.key === "Enter" || (ev.key === "," && key !== "locations")) && ev.target.value.trim()) {
					ev.preventDefault();
					add(ev.target.value);
				} else if (ev.key === "Backspace" && !ev.target.value && list.length) {
					list.pop();
					this.draw_chips($box, true);
				}
			}).on("blur", (ev) => ev.target.value.trim() && add(ev.target.value));
			$box.find(".lfs-chip button").on("click", (ev) => {
				list.splice(Number(ev.currentTarget.dataset.i), 1);
				this.draw_chips($box, true);
			});
			$box.off("click.lfs").on("click.lfs", (ev) => ev.target === $box[0] && $input.trigger("focus"));
			if (focus) $input.trigger("focus");
		}

		save_profile(panel) {
			const data = {
				name: this.state.profile,
				profile_name: (this.state.form || {}).pname || panel.find(".lfs-pname").val(),
				market: (this.state.form || {}).market || "B2B",
				locations: (this.state.chips.locations || []).map((label) => {
					const parts = label.split(",").map((s) => s.trim()).filter(Boolean);
					const country = ((this.state.territory || {}).countries || []).find((c) => c.code === (this.state.form || {}).country);
					const row = parts.length > 1 ? { area: parts.slice(0, -1).join(", "), city: parts[parts.length - 1] } : { city: parts[0] };
					return country ? { ...row, country: country.name } : row;
				}),
			};
			["keywords", "b2b_segments", "industries", "interests", "exclude_keywords"].forEach((k) => (data[k] = (this.state.chips[k] || []).join("\n")));
			return this.call("save_targeting", { data: JSON.stringify(data) }).then((name) => {
				this.state.profile = name;
				return this.call("bootstrap").then((d) => ((this.data = d), name));
			});
		}

		// ---------------------------------------------------------------- 3. campaign & schedule
		render_campaign(body) {
			const s = (this.state.campaign = this.state.campaign || this.campaign_defaults());
			const panel = $(`<div class="lfs-panel"><h3>${__("How many leads, and when?")}</h3>
				<p class="lead">${__("Run once now, keep it running on a schedule, or both.")}</p>
				<div class="lfs-grid2">
					<div class="lfs-field"><label>${__("Campaign name")}</label><input class="form-control lfs-cname" value="${e(s.campaign_name)}"></div>
					<div class="lfs-field"><label>${__("Leads to find per run")}: <b class="lfs-count-v">${s.target_count}</b></label>
						<input type="range" class="lfs-count" min="5" max="${this.data.max_results_per_job}" step="5" value="${s.target_count}" class="lfs-w100">
						<div class="hint">${__("Your plan allows up to {0} per run.", [this.data.max_results_per_job])}</div></div>
					<div class="lfs-field"><label>${__("When")}</label><div class="lfs-seg lfs-mode">
						${[["now", __("Run now")], ["both", __("Now + repeat")], ["schedule", __("Schedule only")]]
							.map(([v, l]) => `<button type="button" data-v="${v}" class="${s.mode === v ? "on" : ""}">${e(l)}</button>`).join("")}</div></div>
					<div class="lfs-field lfs-sched ${s.mode === "now" ? "lfs-hide" : ""}"><label>${__("Repeat")}</label>
						<div class="lfs-row8"><select class="form-control lfs-freq">
							${["Daily", "Weekly", "Monthly"].map((f) => `<option value="${f}" ${s.schedule === f ? "selected" : ""}>${__(f)}</option>`).join("")}</select>
						<input type="time" class="form-control lfs-time" value="${e(s.run_at_time)}"></div>
						<div class="hint">${__("Runs in the background at this time (server time).")}</div></div>
					<label class="lfs-toggle"><input type="checkbox" class="lfs-research" ${s.auto_research ? "checked" : ""}>
						<span><span class="t">${__("Research websites automatically")}</span><br><span class="d">${__("Find emails, social profiles and buying signals, then score each lead.")}</span></span></label>
					<label class="lfs-toggle ${this.data.ai_available ? "" : "lfs-dim"}"><input type="checkbox" class="lfs-aiplan" ${s.use_ai_planner ? "checked" : ""} ${this.data.ai_available ? "" : "disabled"}>
						<span><span class="t">${__("Widen searches with AI")}</span><br><span class="d">${__("Adds related keywords and Bangla variants each run.")}</span></span></label>
				</div>
				<div class="lfs-preview"></div></div>`).appendTo(body);
			const sync = () => Object.assign(s, {
				campaign_name: panel.find(".lfs-cname").val(), target_count: Number(panel.find(".lfs-count").val()),
				auto_research: panel.find(".lfs-research").is(":checked"), use_ai_planner: panel.find(".lfs-aiplan").is(":checked"),
				schedule: panel.find(".lfs-freq").val(), run_at_time: panel.find(".lfs-time").val(),
			});
			panel.find(".lfs-count").on("input", (ev) => panel.find(".lfs-count-v").text(ev.target.value));
			panel.find(".lfs-mode button").on("click", (ev) => {
				sync();
				s.mode = ev.currentTarget.dataset.v;
				panel.find(".lfs-mode button").removeClass("on");
				$(ev.currentTarget).addClass("on");
				panel.find(".lfs-sched").toggleClass("lfs-hide", s.mode === "now");
			});
			const $a = this.actions(body, { back: () => (sync(), this.go(3)), next: () => (sync(), this.go(5)), nextLabel: __("Review & launch") });
			$('<button class="btn btn-default btn-sm">' + __("Preview searches") + "</button>").prependTo($a.find(".right")).on("click", () => {
				sync();
				frappe.xcall("reckon_sales_agent.api.preview_targeting",
					{ profile: this.state.profile, target_count: s.target_count, per_query_limit: s.per_query_limit }).then((rows) => {
					panel.find(".lfs-preview").html(rows.length
						? `<div class="lfs-group-title">${__("Searches to run: {0}", [rows.length])}</div><div class="lfs-list">${rows.map((r) =>
							`<div class="lfs-row"><div class="main"><div>${e(r.query_text)}</div></div><span class="meta">${__("up to {0}", [r.max_results])}</span></div>`).join("")}</div>`
						: `<div class="lfs-note warn">${__("Add keywords or segments in the previous step.")}</div>`);
				});
			});
		}

		// ---------------------------------------------------------------- 4. launch & progress
		campaign_defaults() {
			return {
				campaign_name: (this.data.profiles.find((p) => p.name === this.state.profile) || {}).profile_name || "",
				target_count: Math.min(50, this.data.max_results_per_job), per_query_limit: 20,
				auto_research: true, use_ai_planner: false, mode: "now", schedule: "Weekly", run_at_time: "09:00",
			};
		}

		render_launch(body) {
			if (this.state.job) return this.render_progress(body);
			const s = (this.state.campaign = this.state.campaign || this.campaign_defaults());
			const src = (this.state.connector && this.data.catalog.find((c) => c.connector === this.state.connector)) || {};
			const prof = this.data.profiles.find((p) => p.name === this.state.profile) || {};
			const when = s.mode === "now" ? __("Once, right now")
				: s.mode === "both" ? __("Now, then {0} at {1}", [__(s.schedule), s.run_at_time]) : __("{0} at {1}", [__(s.schedule), s.run_at_time]);
			$(`<div class="lfs-panel"><h3>${__("Ready to launch")}</h3><p class="lead">${__("Check the summary, then start.")}</p>
				<div class="lfs-list">
					${[[__("Source"), src.title || __("Not chosen yet")], [__("Targeting"), prof.profile_name || __("Not chosen yet")], [__("Campaign"), s.campaign_name || __("Lead discovery")],
						[__("Leads per run"), s.target_count], [__("When"), when],
						[__("Research"), s.auto_research ? __("On") : __("Off")]].map(([k, v]) =>
						`<div class="lfs-row"><span class="meta">${e(k)}</span><div class="main"><div><b>${e(v)}</b></div></div></div>`).join("")}
				</div></div>`).appendTo(body);
			const missing = [!this.state.connector && [__("Source"), 2], !this.state.profile && [__("Who to find"), 3]].filter(Boolean);
			if (missing.length) {
				$(`<div class="lfs-note warn">${__("Before you can start, finish: {0}.", [missing.map(([l]) => e(l)).join(", ")])}
					${missing.map(([l, st]) => `<a href="#" class="lfs-jump" data-step="${st}">${e(l)}</a>`).join(" · ")}</div>`).appendTo(body)
					.find(".lfs-jump").on("click", (ev) => { ev.preventDefault(); this.go(Number(ev.currentTarget.dataset.step)); });
			}
			this.actions(body, {
				back: () => this.go(4), nextIcon: "spark",
				nextLabel: s.mode === "schedule" ? __("Save schedule") : __("Start discovery"),
				next: (ev) => {
					$(ev.currentTarget).prop("disabled", true);
					this.call("launch", { data: JSON.stringify({ ...s, name: this.state.campaign_name_saved, connector: this.state.connector, targeting_profile: this.state.profile }) })
						.then((r) => {
							this.state.campaign_name_saved = r.campaign;
							if (r.job) {
								this.state.job = r.job;
								this.render();
							} else {
								frappe.msgprint({ title: __("Scheduled"), indicator: "green",
									message: __("The agent will run this campaign on {0} at {1}, then repeat.", [e(r.next_run_on), e(hhmm(r.run_at_time))]) });
								this.reset();
							}
						})
						.catch(() => $(ev.currentTarget).prop("disabled", false));
				},
			}).find(".lfs-next").prop("disabled", missing.length > 0);
		}

		render_progress(body) {
			const panel = $(`<div class="lfs-panel"><div class="lfs-between">
				<h3 class="lfs-title">${__("Discovery in progress")}</h3><span class="lfs-state Queued lfs-status">${__("Queued")}</span></div>
				<div class="lfs-progress indeterminate lfs-mt12"><div></div></div>
				<div class="lfs-stats">
					<div class="lfs-stat"><div class="v lfs-s-search">0/0</div><div class="k">${__("Searches done")}</div></div>
					<div class="lfs-stat"><div class="v lfs-s-new">0</div><div class="k">${__("New leads")}</div></div>
					<div class="lfs-stat"><div class="v lfs-s-dup">0</div><div class="k">${__("Duplicates skipped")}</div></div>
					<div class="lfs-stat"><div class="v lfs-s-res">0</div><div class="k">${__("Researched")}</div></div>
				</div><div class="lfs-alert"></div>
				<div class="lfs-two"><div><div class="lfs-group-title">${__("Searches")}</div><div class="lfs-list lfs-searches"></div></div>
					<div><div class="lfs-group-title">${__("Newest leads")}</div><div class="lfs-list lfs-leads"></div></div></div>
			</div>`).appendTo(body);
			panel.find(".lfs-two > div").each((i, el) => this.collapsible($(el), `progress_${i}`));
			const $a = this.actions(body, { back: null, next: () => frappe.set_route("sales-review"), nextLabel: __("Review leads") });
			$(`<button class="btn btn-default btn-sm">${__("New search")}</button>`).prependTo($a.find(".right")).on("click", () => this.reset());
			$(`<button class="btn btn-default btn-sm">${__("Open job")}</button>`).prependTo($a.find(".right"))
				.on("click", () => frappe.set_route("Form", "Sales Discovery Job", this.state.job));
			this.poll(panel);
		}

		poll(panel) {
			this.stop_polling();
			this.call("progress", { job: this.state.job }).then((r) => {
				const j = r.job;
				const total = j.progress_total || 0;
				const pct = total ? Math.round((100 * (j.progress_done || 0)) / total) : 0;
				const running = ["Queued", "Running"].includes(j.status);
				panel.find(".lfs-status").attr("class", `lfs-state ${e(j.status)} lfs-status`).text(__(j.status));
				panel.find(".lfs-title").text({ Completed: __("Discovery complete"), Failed: __("Discovery stopped"),
					Cancelled: __("Discovery cancelled") }[j.status] || __("Discovery in progress"));
				panel.find(".lfs-progress").toggleClass("indeterminate", j.status === "Queued").find("div").css("width", j.status === "Queued" ? "" : `${j.status === "Completed" ? 100 : pct}%`);
				panel.find(".lfs-s-search").text(`${j.progress_done || 0}/${total}`);
				panel.find(".lfs-s-new").text(j.created_count || 0);
				panel.find(".lfs-s-dup").text(j.duplicate_count || 0);
				panel.find(".lfs-s-res").text(r.researched || 0);
				let alert = "";
				if (j.status === "Queued" && r.workers && r.workers.known && !r.workers.long) {
					alert = `<div class="lfs-note bad">${__("No background worker is processing jobs, so this job is waiting. Ask your administrator to start the bench workers (bench doctor / supervisorctl).")}</div>`;
				} else if (j.status === "Failed") {
					alert = `<div class="lfs-note bad"><b>${__("Discovery could not run")}</b>: ${e(j.error_detail || "")}</div>`;
				} else if (j.status === "Completed") {
					alert = j.error_detail ? `<div class="lfs-note warn">${e(j.error_detail)}</div>` : "";
					alert += `<div class="lfs-note">${lfs_icon("check", 14)} ${__("Done. Research and scoring continue in the background; leads appear under Review new leads.")}</div>`;
				}
				panel.find(".lfs-alert").html(alert);
				panel.find(".lfs-searches").html(r.searches.map((q) => `<div class="lfs-row"><div class="main"><div>${e(q.query_text)}</div>
					<div class="meta">${q.results != null && q.status === "Done" ? __("{0} results", [q.results]) : ""}</div></div>
					<span class="lfs-state ${e(q.status)}">${e(__(q.status))}</span></div>`).join("") || `<div class="lfs-row meta">${__("Planning…")}</div>`);
				this.pageify(panel.find(".lfs-searches"), "searches");
				panel.find(".lfs-leads").html(r.prospects.map((p) => `<div class="lfs-row"><div class="main">
					<div><a href="/desk/sales-prospect/${encodeURIComponent(p.name)}">${e(p.business_name)}</a></div>
					<div class="meta">${e([p.city, p.phone].filter(Boolean).join(" · "))}</div></div>
					<span class="meta">${p.deal_probability ? e(Math.round(p.deal_probability)) + "%" : e(__(p.research_status || "New"))}</span>
					<button class="btn btn-xs btn-default lfs-copilot" data-p="${e(p.name)}">${__("Copilot")}</button></div>`).join("")
					|| `<div class="lfs-row meta">${__("Leads will appear here as they are found.")}</div>`);
				this.pageify(panel.find(".lfs-leads"), "leads");
				panel.find(".lfs-copilot").on("click", (ev) => frappe.xcall("reckon_sales_agent.api_conversations.copilot_summary",
					{ prospect: ev.currentTarget.dataset.p }).then((g) => frappe.msgprint({ title: __("Copilot"), indicator: "blue",
						message: `<p>${e(g.summary)}</p><p><b>${e(__("Next step"))}:</b> ${e(g.next_step)}</p>` })));
				if (running || r.prospects.some((p) => p.research_status === "Queued")) {
					this.timer = setTimeout(() => this.poll(panel), 3000);
				}
			});
		}

		reset() {
			this.stop_polling();
			this.state = { connector: this.state.connector, connectorType: this.state.connectorType, profile: this.state.profile, chips: {}, job: null };
			this.load().then(() => this.go(2));
		}

		// ---------------------------------------------------------------- recent campaigns
		render_recent(el) {
			const rows = this.data.campaigns || [];
			if (!rows.length) return;
			el.html(`<div class="lfs-group-title">${__("Your discovery campaigns")}</div><div class="lfs-list">${rows.map((c) => `
				<div class="lfs-row"><div class="main"><div><a href="/desk/sales-discovery-campaign/${encodeURIComponent(c.name)}">${e(c.campaign_name)}</a></div>
				<div class="meta">${c.schedule ? e(__("{0} at {1} · next {2}", [__(c.schedule), hhmm(c.run_at_time) || "—", c.next_run_on || "—"])) : e(__("Manual"))}
				· ${e(__("{0} leads", [c.prospects_found || 0]))}</div></div>
				<div class="lfs-row6"><span class="lfs-state ${e(c.status)}">${e(__(c.status))}</span>
				${c.last_job ? `<button class="btn btn-xs btn-default lfs-watch" data-job="${e(c.last_job)}">${__("Progress")}</button>` : ""}</div></div>`).join("")}</div>`);
			el.find(".lfs-watch").on("click", (ev) => {
				this.state.job = ev.currentTarget.dataset.job;
				this.step = 5;
				this.render();
			});
			this.pageify(el.find(".lfs-list"), "campaigns");
		}
	}
})();
