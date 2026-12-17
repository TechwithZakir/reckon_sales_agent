/* Conversation reports: how the team is doing, in plain words. Reads only. No Company is sent: the server decides what
 * this person may see. Bars are drawn with plain boxes (no chart library). Every value from the server is escaped.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const { e, icon, plain } = rc;

	const RANGES = () => [[7, __("Last 7 days")], [30, __("Last 30 days")], [90, __("Last 90 days")]];
	const DIMS = () => [["repAgent", __("By person")], ["repTeam", __("By team")], ["repLabel", __("By label")], ["repChannel", __("By channel")]];
	const COLUMNS = () => [["conversations", __("Conversations"), "n"], ["resolved", __("Resolved"), "n"], ["first_response_median", __("Time to first answer"), "min"],
		["resolution_median", __("Time to finish"), "min"], ["sla_hit_rate", __("Answered in time"), "pct"], ["csat_average", __("Customer rating"), "rate"]];

	const num = (v) => (v == null || v === "" || isNaN(Number(v)) ? null : Number(v));
	const pick = (o, ...keys) => { for (const k of keys) if (o && o[k] != null) return o[k]; return null; };
	const fmt = {
		n: (v) => (num(v) == null ? "–" : String(Math.round(num(v)))),
		min: (v) => (num(v) == null ? "–" : rc.duration(num(v))),
		pct: (v) => { const x = num(v); return x == null ? "–" : `${Math.round(x <= 1 ? x * 100 : x)}%`; },
		rate: (v) => (num(v) == null ? "–" : `${num(v).toFixed(1)} / 5`),
	};
	const dayStart = (d) => { const x = new Date(d); x.setHours(0, 0, 0, 0); return x; };
	function rangeArgs(days, custom) {
		if (custom && custom.start && custom.end) {
			const s = dayStart(custom.start), en = dayStart(custom.end); en.setDate(en.getDate() + 1);
			return { start: s.toISOString(), end: en.toISOString() };
		}
		const en = dayStart(new Date()); en.setDate(en.getDate() + 1);
		const s = new Date(en); s.setDate(s.getDate() - days);
		return { start: s.toISOString(), end: en.toISOString() };
	}

	// The server groups a row with no person, team, label or channel under these plain words.
	const rowName = (k) => (k === "(none)" ? __("Not set") : k === "(no label)" ? __("No label") : k);

	function tiles(o, sla, csat) {
		const t = pick(o, "totals") || o || {};
		const fr = pick(o, "first_response", "first_response_minutes") || {}, rs = pick(o, "resolution", "resolution_minutes") || {};
		const items = [
			[__("Conversations"), fmt.n(pick(t, "conversations", "total", "volume_total")), __("started in this time")],
			[__("Resolved"), fmt.n(pick(t, "resolved")), __("finished")],
			[__("Time to first answer"), fmt.min(pick(fr, "median") != null ? fr.median : pick(o, "first_response_median")), __("typical (middle) value")],
			[__("Time to finish"), fmt.min(pick(rs, "median") != null ? rs.median : pick(o, "resolution_median")), __("typical (middle) value")],
			[__("Answered in time"), fmt.pct(pick(sla || {}, "hit_rate", "sla_hit_rate") != null ? pick(sla, "hit_rate", "sla_hit_rate") : pick(o, "sla_hit_rate")), __("of conversations")],
			[__("Customer rating"), fmt.rate(pick(csat || {}, "average", "avg") != null ? pick(csat, "average", "avg") : pick(o, "csat_average")), (csat && pick(csat, "responses", "count") != null) ? __("{0} ratings", [pick(csat, "responses", "count")]) : ""],
		];
		return `<div class="cvs-tiles">${items.map((i) => `<div class="cvs-tile"><span>${e(i[0])}</span><b>${e(i[1])}</b><span>${e(i[2])}</span></div>`).join("")}</div>`;
	}

	function bars(o) {
		const days = rc.arr(pick(o, "by_day", "volume", "days") || []).map((d) => ({ at: d.date || d.day || d.at, n: num(d.count != null ? d.count : d.conversations != null ? d.conversations : d.n) || 0 }));
		if (!days.length) return `<p class="cv-muted">${e(__("No conversations in this time."))}</p>`;
		const max = Math.max(1, ...days.map((d) => d.n));
		return `<div class="cvs-bars" role="img" aria-label="${e(__("Conversations per day"))}">${days.map((d) => `<div data-h="${Math.max(2, Math.round((d.n / max) * 100))}" data-tip="${e(`${d.at}: ${d.n}`)}"></div>`).join("")}</div>
			<p class="cv-muted">${e(__("Each bar is one day."))}</p>`;
	}

	// 0 to 23, shown as 9 am style hours in the person's own language settings.
	const hourLabel = (h) => `${String(h).padStart(2, "0")}:00`;

	function hours(o) {
		const list = rc.arr(pick(o, "busiest_hours") || []).map((x) => ({ h: Number(x.hour), n: num(x.count) || 0 })).filter((x) => x.h >= 0 && x.h <= 23);
		const total = list.reduce((a, x) => a + x.n, 0);
		if (!total) return `<p class="cv-muted">${e(__("No conversations in this time, so there is no busy hour to show."))}</p>`;
		const top = list.reduce((a, x) => (x.n > a.n ? x : a), list[0]), max = Math.max(1, top.n);
		return `<div class="cvs-bars cvs-hours" role="img" aria-label="${e(__("Conversations by hour of the day. The busiest hour is {0}.", [hourLabel(top.h)]))}">${list.map((x) => `<div data-h="${Math.max(2, Math.round((x.n / max) * 100))}" data-tip="${e(`${hourLabel(x.h)}: ${x.n}`)}"></div>`).join("")}</div>
			<p class="cv-muted">${e(__("Each bar is one hour of the day, from 00:00 to 23:00. Busiest: {0} ({1} conversations).", [hourLabel(top.h), top.n]))}</p>`;
	}

	function ratingTrend(o) {
		const list = rc.arr(pick(o, "csat_trend") || []).map((x) => ({ at: x.day, v: num(x.average), n: num(x.count) || 0 })).filter((x) => x.v != null);
		if (!list.length) return `<p class="cv-muted">${e(__("No customer ratings yet in this time."))}</p>`;
		const last = list[list.length - 1];
		return `<div class="cvs-bars" role="img" aria-label="${e(__("Customer rating per day, out of 5. Latest: {0}.", [last.v.toFixed(1)]))}">${list.map((x) => `<div data-h="${Math.max(4, Math.round((x.v / 5) * 100))}" data-tip="${e(`${x.at}: ${x.v.toFixed(1)} / 5 (${x.n})`)}"></div>`).join("")}</div>
			<p class="cv-muted">${e(__("Each bar is one day. A full bar is 5 out of 5."))}</p>`;
	}

	function table(rows) {
		const list = rc.arr(rows, "rows", "items").map((r) => Object.assign({ conversations: r.total, first_response_median: r.median_first_response_minutes, resolution_median: r.median_resolution_minutes }, r));
		if (!list.length) return `<p class="cv-muted">${e(__("Nothing to show for this time."))}</p>`;
		const cols = COLUMNS().filter((c) => list.some((r) => r[c[0]] != null));
		return `<div class="cvs-tablewrap"><table class="cvs-table"><caption class="cv-sr">${e(__("Results by person, team, label or channel"))}</caption><thead><tr><th scope="col">${e(__("Name"))}</th>${cols.map((c) => `<th scope="col">${e(c[1])}</th>`).join("")}</tr></thead><tbody>${list.map((r) =>
			`<tr><th scope="row">${e(plain(rowName(pick(r, "label", "title", "full_name", "key", "name")), 60))}</th>${cols.map((c) => `<td>${e(fmt[c[2]](r[c[0]]))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
	}

	function assistantHtml(a) {
		if (!a || !Object.keys(a).length) return `<p class="cv-muted">${e(__("The AI assistant has not answered anything in this time."))}</p>`;
		const items = [[__("Answered"), fmt.n(pick(a, "answered", "answers"))], [__("Passed to a person"), fmt.n(pick(a, "handed_off", "handoffs"))], [__("Resolved by itself"), fmt.n(pick(a, "auto_resolved"))],
			[__("Drafts approved"), fmt.pct(pick(a, "drafts_approved_rate"))], [__("Cost"), pick(a, "cost") == null ? "–" : String(pick(a, "cost"))]];
		return `<div class="cvs-tiles">${items.map((i) => `<div class="cvs-tile"><span>${e(i[0])}</span><b>${e(i[1])}</b></div>`).join("")}</div>`;
	}

	function csvOf(rows) {
		if (typeof rows === "string") return rows;
		const cell = (c) => `"${String(c == null ? "" : c).replace(/"/g, '""')}"`;
		return rc.arr(rows, "rows").map((r) => (Array.isArray(r) ? r : Object.values(r)).map(cell).join(",")).join("\r\n");
	}

	class ConvReports {
		constructor(page, $mount) {
			this.days = 30; this.custom = null; this.dim = "repAgent"; this.data = {};
			this.manager = rc.permissions ? rc.permissions().manager : false;
			this.$root = $('<div class="cvs"></div>').appendTo($mount);
			this.bind();
		}
		show() { this.load(); }
		load() {
			const a = rangeArgs(this.days, this.custom);
			this.state = "loading"; this.draw();
			const soft = (key) => rc.api.call(key, a).then((d) => d, () => null);
			rc.api.call("repOverview", a).then((o) => Promise.all([soft("repSla"), soft("repCsat"), soft("repAssistant"), soft(this.dim)]).then(([sla, csat, ai, dimRows]) => {
				this.data = { o: o || {}, sla, csat, ai, dim: dimRows }; this.state = "ok"; this.draw();
			}), (err) => { this.state = "error"; this.error = err.message; this.draw(); });
		}
		draw() {
			const d = this.data, st = this.state;
			const range = `<div class="cvs-range" role="group" aria-label="${e(__("Time"))}">${RANGES().map((r) => `<button type="button" class="cv-btn${!this.custom && this.days === r[0] ? " cv-btn-primary" : ""}" data-days="${r[0]}">${e(r[1])}</button>`).join("")}
				<label class="cvs-datelab" for="cvr-s">${e(__("From"))}</label><input type="date" id="cvr-s" data-role="s" value="${e(this.custom ? this.custom.start : "")}"> <label class="cvs-datelab" for="cvr-e">${e(__("To"))}</label><input type="date" id="cvr-e" data-role="e" value="${e(this.custom ? this.custom.end : "")}"><span class="cv-err" data-role="rerr" role="alert" hidden></span>
				<button type="button" class="cv-btn" data-act="custom">${e(__("Show"))}</button>${this.manager ? `<button type="button" class="cv-btn" data-act="export">${icon("download")}${e(__("Download as a spreadsheet"))}</button>` : ""}</div>`;
			let body;
			if (st === "loading") body = `<div class="cvs-state" role="status">${e(__("Loading"))}</div>`;
			else if (st === "error") body = `<div class="cvs-state cv-state-bad" role="alert"><p>${e(this.error)}</p><button type="button" class="cv-btn" data-act="reload">${e(__("Try again"))}</button></div>`;
			else body = `${tiles(d.o, d.sla, d.csat)}<h3>${e(__("Conversations per day"))}</h3>${bars(d.o)}
				<h3>${e(__("Customer rating over time"))}</h3>${ratingTrend(d.o)}
				<h3>${e(__("Busiest hours"))}</h3>${hours(d.o)}
				<h3>${e(__("Who and what"))}</h3><div class="cvs-tabs" role="tablist">${DIMS().map((x) => `<button type="button" role="tab" class="cv-tab${x[0] === this.dim ? " on" : ""}" data-dim="${x[0]}" aria-selected="${x[0] === this.dim}">${e(x[1])}</button>`).join("")}</div>${table(d.dim)}
				<h3>${e(__("AI assistant"))}</h3>${assistantHtml(d.ai)}`;
			this.$root.html(`<h2 data-focus tabindex="-1">${e(__("Conversation reports"))}</h2><p class="cvs-lead">${e(__("See how quickly your team answers and how happy customers are."))}</p>
				<section class="cvs-main">${range}${body}</section>`);
			this.$root.find("[data-h]").each((i, el) => { el.style.height = el.dataset.h + "%"; });
		}
		bind() {
			const r = this.$root;
			r.on("click", "[data-days]", (ev) => { this.days = Number(ev.currentTarget.dataset.days); this.custom = null; this.load(); });
			r.on("click", "[data-dim]", (ev) => { this.dim = ev.currentTarget.dataset.dim; this.load(); });
			r.on("click", '[data-act="reload"]', () => this.load());
			r.on("click", '[data-act="custom"]', () => {
				const s = r.find('[data-role="s"]').val(), en = r.find('[data-role="e"]').val();
				const $er = r.find('[data-role="rerr"]');
				if (!s || !en || s > en) { const m = !s || !en ? __("Choose both a start date and an end date.") : __("Please choose a start date that is before the end date."); $er.text(m).prop("hidden", false); return frappe.show_alert({ message: e(m), indicator: "red" }, 5); }
				$er.prop("hidden", true);
				this.custom = { start: s, end: en }; this.load();
			});
			r.on("click", '[data-act="export"]', () => {
				rc.api.call("repExport", rangeArgs(this.days, this.custom)).then((d) => {
					const text = csvOf(d && d.csv != null ? d.csv : d && d.rows ? d.rows : d);
					const url = URL.createObjectURL(new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" }));
					const a = document.createElement("a");
					a.href = url; a.download = "conversation-report.csv"; document.body.appendChild(a); a.click(); a.remove();
					setTimeout(() => URL.revokeObjectURL(url), 2000);
				}, (err) => frappe.show_alert({ message: e(err.message), indicator: "red" }, 6));
			});
		}
	}

	rc.reports = { tiles, bars, hours, ratingTrend, table, assistantHtml, rangeArgs, csvOf, fmt };
	rc.ConvReports = ConvReports;
	if (typeof module === "object" && module.exports) module.exports = rc.reports;
})();
