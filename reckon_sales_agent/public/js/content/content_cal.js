/* Content calendar: the date maths, kept apart from the page so it can be tested without a browser. */
(function (root) {
	"use strict";
	const C = () => root.rsa_content;
	const DAY = 86400000;

	const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
	const addDays = (d, n) => { const x = startOfDay(d); x.setDate(x.getDate() + n); return x; };
	// week_start: 0 = Sunday, 1 = Monday. Dhaka weeks usually start on Saturday (6); the page lets the person choose.
	const weekStart = (d, ws) => addDays(d, -((startOfDay(d).getDay() - ws + 7) % 7));

	function monthGrid(year, month, ws) {
		const first = new Date(year, month, 1);
		const start = weekStart(first, ws);
		const days = [];
		for (let i = 0; i < 42; i++) { const d = addDays(start, i); days.push({ date: C().ymd(d), day: d.getDate(), inMonth: d.getMonth() === month }); }
		const weeks = [];
		for (let i = 0; i < 42; i += 7) weeks.push(days.slice(i, i + 7));
		// Drop a last row that is wholly the next month.
		if (!weeks[5].some((x) => x.inMonth)) weeks.pop();
		return weeks;
	}
	function weekDays(d, ws) {
		const s = weekStart(d, ws);
		return Array.from({ length: 7 }, (_, i) => { const x = addDays(s, i); return { date: C().ymd(x), day: x.getDate(), inMonth: true }; });
	}
	// The visible range as [start, end] (inclusive), to ask the server for.
	function range(view, anchor, ws) {
		if (view === "week") { const s = weekStart(anchor, ws); return [C().ymd(s), C().ymd(addDays(s, 6))]; }
		if (view === "list") return [C().ymd(startOfDay(anchor)), C().ymd(addDays(anchor, 60))];
		const g = monthGrid(anchor.getFullYear(), anchor.getMonth(), ws);
		return [g[0][0].date, g[g.length - 1][6].date];
	}
	function step(view, anchor, dir) {
		if (view === "week") return addDays(anchor, 7 * dir);
		if (view === "list") return addDays(anchor, 30 * dir);
		return new Date(anchor.getFullYear(), anchor.getMonth() + dir, 1);
	}

	// Group items by day, each day's list in time order. An item with no time is left out (it is not on the calendar).
	function byDay(items) {
		const out = {};
		(items || []).forEach((it) => {
			const d = C().parse(it.scheduled_for || it.planned_at);
			if (!d) return;
			(out[C().ymd(d)] = out[C().ymd(d)] || []).push(it);
		});
		Object.keys(out).forEach((k) => out[k].sort((a, b) => String(a.scheduled_for || a.planned_at).localeCompare(String(b.scheduled_for || b.planned_at))));
		return out;
	}

	// Why an item cannot be moved, or "" when it can. Posts from the old Social posts list are read only.
	function lockedReason(it) {
		if (!it) return __("This post was not found.");
		if (it.legacy) return __("This is an older post. It can be looked at here but not moved.");
		if (it.status === "Published" || it.status === "Publishing") return __("A post that is out or going out cannot be moved.");
		if (it.status === "Cancelled") return __("A cancelled post cannot be moved.");
		return "";
	}

	// Dropping on a day keeps the time of day (or 09:00 when there was none). Returns { ok, when, message }.
	function moveTo(it, dateStr, now) {
		const why = lockedReason(it);
		if (why) return { ok: false, message: why };
		const old = C().parse(it.scheduled_for || it.planned_at);
		const day = C().parse(dateStr);
		if (!day) return { ok: false, message: __("Choose a day.") };
		day.setHours(old ? old.getHours() : 9, old ? old.getMinutes() : 0, 0, 0);
		return check(day, now);
	}
	function check(when, now) {
		if (!when || isNaN(when.getTime())) return { ok: false, message: __("Choose a day and a time.") };
		if (when.getTime() < (now || new Date()).getTime()) return { ok: false, message: __("That time has already passed. Choose a time later than now.") };
		return { ok: true, when: C().stamp(when) };
	}
	// "Earlier / later" buttons for people who do not drag.
	const nudge = (it, days, now) => {
		const old = C().parse(it.scheduled_for || it.planned_at);
		if (!old) return { ok: false, message: __("This post has no time yet. Use “Choose a time”.") };
		const d = addDays(old, days); d.setHours(old.getHours(), old.getMinutes(), 0, 0);
		return check(d, now);
	};

	const api = { DAY, startOfDay, addDays, weekStart, monthGrid, weekDays, range, step, byDay, lockedReason, moveTo, check, nudge };
	root.rsa_content_cal = api;
	if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
