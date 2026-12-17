// Performance: top posts, best times, channel comparison, plain-language advice, and a file import for channels that cannot be read directly.
// The ?v= number changes with every release so a browser never keeps an old copy.
(() => {
	const V = "?v=20261217f";
	const B = "/assets/reckon_sales_agent/";
	frappe.pages["content-performance"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Performance"), single_column: true });
		frappe.require([B + "js/content/content_rules.js" + V + ".js", B + "js/content/content_core.js" + V + ".js", B + "js/content/content_cal.js" + V + ".js", B + "js/content/content_views.js" + V + ".js", B + "css/content.css" + V + ".css"], () => {
			window.rsa_content.addNav(page, "content-performance");
			wrapper.screen = new Performance(page);
			wrapper.screen.load();
		});
	};
	// The tab title follows the page on every visit, not only the first one.
	frappe.pages["content-performance"].on_page_show = (wrapper) => { if (!wrapper.screen) return; wrapper.screen.page.set_title(__("Performance")); wrapper.screen.load(); };

	const C = () => window.rsa_content;
	const R = () => window.rsa_content_rules;
	const Vw = () => window.rsa_content_views;
	const e = (v) => C().e(v);
	const rows = (r) => (Array.isArray(r) ? r : (r && (r.items || r.rows || r.ideas)) || []);

	const RANGES = [["7d", __("Last 7 days")], ["30d", __("Last 30 days")], ["90d", __("Last 90 days")]];
	const DAYNAMES = [__("Sunday"), __("Monday"), __("Tuesday"), __("Wednesday"), __("Thursday"), __("Friday"), __("Saturday")];
	const EN_DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
	const dayName = (d) => (EN_DAYS.includes(d) ? DAYNAMES[EN_DAYS.indexOf(d)] : d);
	// The server writes this one line in English; the page says it in the reader's language.
	const NEED_DATA = /^There are only (\d+) posts with numbers so far\./;
	const adviceText = (r) => { const t = typeof r === "string" ? r : r.text; const m = NEED_DATA.exec(t || ""); return m ? __("There are only {0} posts with numbers so far. Publish a few more, or import your numbers from a spreadsheet, and advice will appear here.", [m[1]]) : t; };
	const MAX_FILE = 1024 * 1024;
	const num = (n) => Number(n || 0).toLocaleString();

	class Performance {
		constructor(page) {
			this.page = page; this.range = "30d"; this.channel = ""; this.aiOff = false;
			this.$root = $('<div class="rsa-ct"></div>').appendTo(page.main);
			const $r = this.$root;
			$r.on("change", "[data-f]", (ev) => { this[ev.currentTarget.dataset.f] = ev.currentTarget.value; this.load(); });
			$r.on("click", "[data-import]", () => this.importFile());
			$r.on("click", "[data-retry]", () => this.load());
			$r.on("click", "[data-open]", (ev) => frappe.set_route("content-studio", ev.currentTarget.dataset.open));
		}

		bar() {
			const opt = (v, l, cur) => `<option value="${e(v)}" ${v === cur ? "selected" : ""}>${e(l)}</option>`;
			return `<div class="rsa-ct-bar"><h3 class="grow rsa-ct-h0" data-focus tabindex="-1">${e(__("How your posts did"))}</h3>
				<select class="form-control input-sm" data-f="range" aria-label="${e(__("Time"))}">${RANGES.map(([v, l]) => opt(v, l, this.range)).join("")}</select>
				<select class="form-control input-sm" data-f="channel" aria-label="${e(__("Channel"))}">${opt("", __("All channels"), this.channel)}${R().channels().map((c) => opt(c, C().channelLabel(c), this.channel)).join("")}</select>
				${C().isManager() ? `<button class="btn btn-default btn-sm" data-import="1">${e(__("Add results from a file"))}</button>` : ""}</div>`;
		}

		load() {
			this.$root.html(this.bar() + C().loading());
			const args = { range: this.range, channel: this.channel };
			// The three reads are independent: one failing must not hide the others.
			const safe = (name, a) => C().api(name, a).catch((err) => ({ __error: err }));
			return Promise.all([safe("performance", args), safe("recommendations", args), safe("best_times", { channel: this.channel })]).then(([p, rec, best]) => {
				if (p && p.__error) { this.$root.html(this.bar() + C().failure(p.__error)); return; }
				this.draw(p || {}, rec || {}, best || {});
			});
		}

		draw(p, rec, best) {
			const t = p.summary || p.totals || {};
			const by = p.channels || p.by_channel || [];
			const top = p.top_posts || [];
			const maxImp = Math.max.apply(null, [1].concat(by.map((x) => Number(x.impressions) || 0)));
			const recs = rec.__error ? [] : (rec.items || rec.recommendations || []);
			const slots = best.__error ? [] : (best.channels || []);
			this.$root.html(this.bar() + (!top.length && !by.length
				? C().empty(__("No results yet. Once your posts are out, their results show here. For channels we cannot read directly, add the results from a file."), C().isManager() ? __("Add results from a file") : "", 'data-import="1"')
				: `<div class="rsa-ct-tiles">${[["impressions", __("Times seen")], ["reach", __("People reached")], ["engagement", __("Likes, comments and shares")], ["video_views", __("Video views")]]
					.map(([k, l]) => Vw().tile(l, num(t[k]), 'tabindex="-1"')).join("")}</div>
				${Vw().freshness(p.freshness)}${Vw().notes(p.notes)}
				<h3>${e(__("Your best posts"))}</h3>
				${top.length ? `<ul class="rsa-ct-list">${top.map((x) => `<li><div><b>${e(x.title || __("Untitled post"))}</b><div class="rsa-ct-muted">${e(C().channelLabel(x.channel))} · ${e(__("{0} times seen, {1} likes, comments and shares", [num(x.impressions), num(x.engagement)]))}${x.rate_known === false ? ` · ${e(__("reaction rate not reported"))}` : ""}</div></div>
					${x.item ? `<button class="btn btn-xs btn-default" data-open="${e(x.item)}">${e(__("Open"))}</button>` : ""}</li>`).join("")}</ul>` : C().empty(__("No post has results yet."))}
				<h3>${e(__("Channels side by side"))}</h3>
				${by.map((x) => Vw().bar(C().channelLabel(x.channel) + " · " + __("{0} posts", [num(x.posts)]) + (x.rate_known === false ? " · " + __("reaction rate not reported") : ""), x.impressions, maxImp, num(x.impressions))).join("")}
				${Vw().weekly(p.weekly) ? `<h3>${e(__("Week by week"))}</h3>${Vw().weekly(p.weekly)}` : ""}`)
				+ `<h3>${e(__("When to post"))}</h3>${this.bestHtml(best, slots)}
				<h3>${e(__("What to do next"))}</h3>${this.recHtml(rec, recs)}`);
		}

		bestHtml(best, list) {
			if (best.__error) return C().failure(best.__error);
			if (!list.length) return C().empty(__("No suggestion yet."));
			return list.map((c) => `<div class="rsa-ct-card"><b>${e(C().channelLabel(c.channel))}</b>
				<ul class="rsa-ct-list">${(c.slots || []).map((s) => `<li><span>${e(dayName(s.day || ""))}</span><span>${e(s.time || "")}</span></li>`).join("")}</ul>
				<div class="rsa-ct-note ${c.basis === "own" ? "ok" : "warn"}">${e(c.basis === "own" ? __("Based on your own posts.") : __("Based on general patterns, not your own results. It gets better once you have posted for a few weeks."))}</div></div>`).join("");
		}

		recHtml(rec, recs) {
			if (rec.__error) return C().isAiLimit(rec.__error) ? C().aiLimitHtml() : C().failure(rec.__error);
			if (rec.ai_limit) return C().aiLimitHtml();
			return recs.length ? `<ul class="rsa-ct-list">${recs.map((r) => `<li><div>${e(adviceText(r))}${r.why ? `<div class="rsa-ct-muted">${e(r.why)}</div>` : ""}</div></li>`).join("")}</ul>`
				: C().empty(__("No advice yet. It needs a few posts with results."));
		}

		// A results file (CSV) for channels we cannot read directly. The server checks every row; here we only check size.
		importFile() {
			const d = new frappe.ui.Dialog({
				title: __("Add results from a file"),
				fields: [
					{ fieldtype: "HTML", fieldname: "m", options: `<p>${e(__("Choose a CSV file with one row per post per day. The first row names the columns: variant, captured_at, posted_at, impressions, reach, likes, comments, shares, clicks, saves, video_views. Adding the same file twice does no harm."))}</p><p>${e(__("The variant column is the code shown under each channel's pictures in the Post Composer, once the post is saved."))}</p><input type="file" accept=".csv,text/csv" data-file="1" aria-label="${e(__("Results file"))}"><div class="rsa-ct-muted" data-msg="1"></div>` },
				],
				primary_action_label: __("Add the results"),
				primary_action: () => {
					const file = d.$wrapper.find("[data-file]")[0].files[0];
					const $m = d.$wrapper.find("[data-msg]");
					if (!file) { $m.text(__("Choose a file first.")); return; }
					if (file.size > MAX_FILE) { $m.text(__("That file is too big. Split it into smaller files of under 1 MB.")); return; }
					d.disable_primary_action();
					const rd = new FileReader();
					rd.onload = () => C().api("import_metrics", { csv_text: String(rd.result || "") }).then((r) => {
						d.hide();
						const bad = (r && r.errors) || [];
						const ok = r && r.imported;
						frappe.msgprint({ title: ok ? __("Results added") : __("Nothing was added"), indicator: ok ? "green" : "orange",
							message: (ok ? e(__("{0} new rows and {1} updated rows saved.", [num(r.created), num(r.updated)]))
								: e(__("Nothing was added. Fix these problems and try again.")) + "<br>" + bad.slice(0, 8).map((x) => e(__("Row {0}: {1}", [x.line, x.message]))).join("<br>")) });
						this.load();
					}).catch(() => d.enable_primary_action());
					rd.onerror = () => { $m.text(__("That file could not be read.")); d.enable_primary_action(); };
					rd.readAsText(file);
				},
			});
			d.show();
		}
	}
})();
