// Content Calendar: month, week and list. Drag a post to another day to move it, or use the buttons or the keyboard.
// The ?v= number changes with every release so a browser never keeps an old copy.
(() => {
	const V = "?v=20261217g";
	const B = "/assets/reckon_sales_agent/";
	frappe.pages["content-calendar"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Content Calendar"), single_column: true });
		frappe.require([B + "js/content/content_rules.js" + V + ".js", B + "js/content/content_core.js" + V + ".js", B + "js/content/content_cal.js" + V + ".js", B + "js/content/content_views.js" + V + ".js", B + "css/content.css" + V + ".css"], () => {
			window.rsa_content.addNav(page, "content-calendar");
			wrapper.screen = new Calendar(page);
			wrapper.screen.load();
		});
	};
	// The tab title follows the page on every visit, not only the first one.
	frappe.pages["content-calendar"].on_page_show = (wrapper) => { if (!wrapper.screen) return; wrapper.screen.page.set_title(__("Content Calendar")); wrapper.screen.load(); };

	const C = () => window.rsa_content;
	const K = () => window.rsa_content_cal;
	const Vw = () => window.rsa_content_views;
	const R = () => window.rsa_content_rules;
	const e = (v) => C().e(v);
	// The server sends one entry per post per channel ({item, when in UTC, when_kind, can_reschedule}). The page works with one
	// entry per post, with the time in the person's own clock.
	const rows = (r) => {
		if (Array.isArray(r)) return r;
		if (!r) return [];
		if (!r.entries) return r.items || r.rows || [];
		const by = {}, out = [];
		r.entries.forEach((x) => {
			const key = x.kind + ":" + x.item;
			let it = by[key];
			if (!it) {
				const d = x.when ? new Date(x.when) : null;
				const local = d && !isNaN(d.getTime()) ? C().stamp(d) : "";
				it = by[key] = { name: x.item, title: x.title, status: x.status, channels: [], legacy: x.kind === "legacy", campaign: x.campaign, can_reschedule: x.can_reschedule, revision: x.revision, modified: x.modified, no_account: [],
					planned_at: x.when_kind === "planned" ? local : "", scheduled_for: x.when_kind === "planned" ? "" : local, last_error: x.last_error || "" };
				out.push(it);
			}
			if (x.channel && !it.channels.includes(x.channel)) it.channels.push(x.channel);
			if (x.can_reschedule === false) it.can_reschedule = false;
			// A channel that posts by itself and has no page or account chosen.
			if (x.kind !== "legacy" && x.channel && !x.account_label && !window.rsa_content_rules.ruleFor(x.channel).by_hand && !it.no_account.includes(x.channel)) it.no_account.push(x.channel);
		});
		return out;
	};
	const DAYS = [__("Sun"), __("Mon"), __("Tue"), __("Wed"), __("Thu"), __("Fri"), __("Sat")];

	class Calendar {
		constructor(page) {
			this.page = page;
			this.view = "month";
			this.anchor = new Date();
			this.ws = Number(localStorage.getItem("rsa_ct_weekstart") || 1);
			this.channel = "";
			this.campaign = "";
			this.items = [];
			this.notice = "";
			this.$root = $('<div class="rsa-ct"></div>').appendTo(page.main);
			this.bind();
		}

		bind() {
			const $r = this.$root;
			$r.on("click", "[data-step]", (ev) => { this.anchor = K().step(this.view, this.anchor, Number(ev.currentTarget.dataset.step)); this.load(); });
			$r.on("click", "[data-today]", () => { this.anchor = new Date(); this.load(); });
			$r.on("change", "[data-f]", (ev) => {
				const f = ev.currentTarget.dataset.f, v = ev.currentTarget.value;
				if (f === "ws") { this.ws = Number(v); localStorage.setItem("rsa_ct_weekstart", v); } else this[f] = v;
				this.load();
			});
			$r.on("click", "[data-retry]", () => this.load());
			$r.on("click", "[data-dismiss]", () => { this.notice = ""; this.draw(); });
			$r.on("click", "[data-add]", (ev) => C().go("content-studio", { planned_date: ev.currentTarget.dataset.add }));
			$r.on("click", "[data-chip]", (ev) => this.choices(ev.currentTarget.dataset.chip));
			$r.on("click", "[data-open]", (ev) => frappe.set_route("content-studio", ev.currentTarget.dataset.open));
			$r.on("click", "[data-move]", (ev) => this.choices(ev.currentTarget.dataset.move));
			// Keyboard: Alt + arrows move the focused post one day (left, right) or one week (up, down).
			$r.on("keydown", "[data-chip]", (ev) => {
				if (!ev.altKey) return;
				const days = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[ev.key];
				if (!days) return;
				ev.preventDefault();
				this.move(ev.currentTarget.dataset.chip, K().nudge(this.find(ev.currentTarget.dataset.chip), days));
			});
			// Mouse: drag a post onto a day.
			$r.on("dragstart", "[data-chip][draggable=true]", (ev) => { ev.originalEvent.dataTransfer.setData("text/plain", ev.currentTarget.dataset.chip); ev.originalEvent.dataTransfer.effectAllowed = "move"; });
			$r.on("dragover", "[data-day]", (ev) => { ev.preventDefault(); $(ev.currentTarget).addClass("over"); });
			$r.on("dragleave", "[data-day]", (ev) => $(ev.currentTarget).removeClass("over"));
			$r.on("drop", "[data-day]", (ev) => {
				ev.preventDefault();
				$(ev.currentTarget).removeClass("over");
				const name = ev.originalEvent.dataTransfer.getData("text/plain");
				const it = this.find(name);
				if (it) this.move(name, K().moveTo(it, ev.currentTarget.dataset.day));
			});
		}

		find(name) { return this.items.find((x) => x.name === name); }

		load() {
			const [start, end] = K().range(this.view, this.anchor, this.ws);
			this.$root.html(this.toolbar() + C().loading());
			return C().api("calendar", { start, end, channel: this.channel, campaign: this.campaign })
				.then((r) => { this.items = rows(r); this.draw(); })
				.catch((err) => this.$root.html(this.toolbar() + C().failure(err)));
		}

		toolbar() {
			const opt = (v, l, cur) => `<option value="${e(v)}" ${String(v) === String(cur) ? "selected" : ""}>${e(l)}</option>`;
			const title = this.view === "week" ? __("Week of {0}", [K().range("week", this.anchor, this.ws)[0]]) : this.anchor.toLocaleDateString(C().localeTag(), { month: "long", year: "numeric" });
			return `<div class="rsa-ct-bar" role="toolbar" aria-label="${e(__("Calendar controls"))}">
				<button class="btn btn-default btn-sm" data-step="-1" aria-label="${e(__("Earlier"))}">‹</button>
				<button class="btn btn-default btn-sm" data-today="1">${e(__("Today"))}</button>
				<button class="btn btn-default btn-sm" data-step="1" aria-label="${e(__("Later"))}">›</button>
				<b class="grow" data-focus tabindex="-1" aria-live="polite">${e(title)}</b>
				<select class="form-control input-sm" data-f="view" aria-label="${e(__("How to show it"))}">${opt("month", __("Month"), this.view)}${opt("week", __("Week"), this.view)}${opt("list", __("List"), this.view)}</select>
				<select class="form-control input-sm" data-f="channel" aria-label="${e(__("Channel"))}">${opt("", __("All channels"), this.channel)}${R().channels().map((c) => opt(c, C().channelLabel(c), this.channel)).join("")}</select>
				<input class="form-control input-sm" data-f="campaign" value="${e(this.campaign)}" placeholder="${e(__("Campaign"))}" aria-label="${e(__("Campaign"))}">
				<select class="form-control input-sm" data-f="ws" aria-label="${e(__("The week starts on"))}">${[6, 0, 1].map((d) => opt(d, __("Week starts {0}", [DAYS[d]]), this.ws)).join("")}</select>
			</div>`;
		}

		draw() {
			const by = K().byDay(this.items);
			const today = C().ymd(new Date());
			const unscheduled = this.items.filter((x) => !(x.scheduled_for || x.planned_at));
			let body;
			if (this.view === "list") {
				const dated = this.items.filter((x) => x.scheduled_for || x.planned_at).sort((a, b) => String(a.scheduled_for || a.planned_at).localeCompare(String(b.scheduled_for || b.planned_at)));
				body = dated.length ? `<ul class="rsa-ct-list">${dated.map((it) => Vw().itemRow(it).replace("</li>", `<button class="btn btn-xs btn-default" data-move="${e(it.name)}">${e(__("Move"))}</button></li>`)).join("")}</ul>`
					: C().empty(__("No posts in this time. Pick a day on the calendar to start one."), __("Write a post"), 'data-add=""');
			} else {
				const weeks = this.view === "week" ? [K().weekDays(this.anchor, this.ws)] : K().monthGrid(this.anchor.getFullYear(), this.anchor.getMonth(), this.ws);
				const head = Array.from({ length: 7 }, (_, i) => `<div class="head">${e(DAYS[(this.ws + i) % 7])}</div>`).join("");
				const cells = weeks.map((w) => w.map((d) => {
					const list = by[d.date] || [];
					return `<div class="rsa-ct-day ${d.inMonth ? "" : "off"} ${d.date === today ? "today" : ""}" data-day="${e(d.date)}" tabindex="-1">
						<div class="n"><span>${e(d.day)}</span><button type="button" data-add="${e(d.date)}" aria-label="${e(__("Write a post for {0}", [d.date]))}">+</button></div>
						${list.map((it) => Vw().chip(it, !!K().lockedReason(it))).join("")}</div>`;
				}).join("")).join("");
				body = `<div class="rsa-ct-cal" role="grid" aria-label="${e(__("Your posts by day"))}">${head}${cells}</div>
					<p class="rsa-ct-muted">${e(__("Drag a post to another day to move it. Keyboard: choose a post, then hold Alt and press an arrow key. Or press Enter on a post for choices."))}</p>
					${this.items.length ? "" : C().empty(__("Nothing is planned in this time yet. Press + on a day to write a post, or ask for a weekly plan on the Content Hub."))}`;
			}
			const legacy = this.items.some((x) => x.legacy);
			this.$root.html(this.toolbar() + this.noticeHtml() + body
				+ (legacy ? `<p class="rsa-ct-muted">${e(__("Grey posts are older posts from the Social posts list. You can look at them here, but not move them."))}</p>` : "")
				+ (unscheduled.length ? `<h3>${e(__("Not scheduled yet"))}</h3><ul class="rsa-ct-list">${unscheduled.map(Vw().itemRow).join("")}</ul>` : ""));
			if (this.focusAfter) { this.focusAfter = false; const f = this.focusTarget(); if (f) f.focus({ preventScroll: true }); }
		}

		// After a move, focus goes back to the post that moved, else its day, else the heading, so a keyboard user keeps their place.
		focusTarget() {
			const name = this.focusName;
			this.focusName = "";
			const root = this.$root[0];
			const chips = Array.from(root.querySelectorAll("[data-chip]"));
			const chip = name && chips.find((c) => c.dataset.chip === name);
			if (chip) return chip;
			const it = name && this.find(name);
			const day = it && C().ymd(C().parse(it.scheduled_for || it.planned_at));
			const cell = day && Array.from(root.querySelectorAll("[data-day]")).find((c) => c.dataset.day === day);
			return cell || root.querySelector("[data-focus]");
		}

		// The reason a move did not happen, in plain words, with a way to open the post when that is what fixes it.
		noticeHtml() {
			const n = this.notice;
			if (!n) return "";
			return `<div class="rsa-ct-note warn" role="alert">${e(n.text)}
				${n.item ? `<button class="btn btn-xs btn-default" data-open="${e(n.item)}">${e(__("Open the post"))}</button>` : ""}
				<button class="btn btn-xs btn-default" data-dismiss="1">${e(__("Close"))}</button></div>`;
		}

		// What can be done with one post: look, choose a time, move a day earlier or later.
		choices(name) {
			const it = this.find(name);
			if (!it) return;
			const locked = K().lockedReason(it);
			const d = new frappe.ui.Dialog({
				title: it.title || __("Untitled post"),
				fields: [
					{ fieldtype: "HTML", fieldname: "m", options: `<p>${C().badge(it.status)} ${e(Vw().channelNames(Vw().itemChannels(it)))}<br>${e(C().whenText(it.scheduled_for || it.planned_at))}</p>${locked ? `<div class="rsa-ct-note">${e(locked)}</div>` : ""}` },
					...(locked ? [] : [{ fieldtype: "Data", fieldname: "when", label: __("Choose a time"), description: __("Year-month-day hour:minute, for example 2026-12-20 09:00"), default: (it.scheduled_for || it.planned_at || "").slice(0, 16) }]),
				],
				primary_action_label: locked ? __("Close") : __("Move it"),
				primary_action: (v) => {
					if (locked) { d.hide(); return; }
					const res = K().check(C().parse(v.when));
					if (!res.ok) { frappe.msgprint(res.message); return; }
					if (K().missingAccount(it)) { d.hide(); this.move(name, K().missingAccount(it)); return; }
					d.hide();
					this.move(name, res);
				},
				secondary_action_label: it.legacy ? "" : __("Open the post"),
				secondary_action: () => { d.hide(); frappe.set_route("content-studio", name); },
			});
			if (!locked) {
				d.add_custom_action(__("A day earlier"), () => { d.hide(); this.move(name, K().nudge(it, -1)); });
				d.add_custom_action(__("A day later"), () => { d.hide(); this.move(name, K().nudge(it, 1)); });
			}
			d.show();
		}

		// A move. The server has the last word: it re-checks the time, the approval and who changed the post last.
		move(name, res) {
			const it = this.find(name);
			const stop = res.ok ? K().missingAccount(it) : res;
			if (stop) { this.notice = { text: stop.message, item: stop === res ? "" : name }; this.draw(); C().toast(stop.message, "orange"); return Promise.resolve(); }
			if (this.moving) return Promise.resolve(); // one move at a time: a second drop while the first is saving is ignored
			this.moving = true;
			this.focusAfter = true;
			this.focusName = name;
			this.notice = "";
			// Send what this screen last saw: the server refuses the move if the post changed since.
			const seen = {};
			if (it && it.revision) seen.revision = it.revision;
			if (it && it.modified) seen.modified = it.modified;
			return C().api("reschedule", Object.assign({ item: name, when: res.iso || res.when }, seen)).then((r) => {
				C().toast(r && r.approval_current === false && it && ["Approved", "Scheduled"].indexOf(it.status) >= 0 ? __("Moved. The approval was cleared, so it needs approving again.") : __("Moved."));
			}).catch((err) => {
				const code = C().errorCode(err);
				this.notice = { text: C().plainError(err), item: code === "content_account_invalid" || C().STALE.indexOf(code) >= 0 ? name : "" };
			}).then(() => { this.moving = false; return this.load(); }); // always show the true state afterwards
		}
	}
})();
