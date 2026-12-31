/* Conversations: the page controller. Three panes plus a rail, wired to the server through rc.api.
 *
 * Everything on screen is built by the pure builders in conv_list.js / conv_thread.js / conv_contact.js (they escape
 * server text). This file only decides what to ask the server, keeps the state, and handles clicks and keys.
 * The browser never sends a Company; the server works it out.
 */
(function () {
	"use strict";
	// The server groups the contact's own fields under `contact` and `consent`; the screens read them flat.
	function flatPanel(d) {
		d = d || {};
		const c = d.contact || {};
		return Object.assign({}, d, c, { prospect: d.prospect || c.id, consent_state: d.consent_state || (d.consent && d.consent.state) || "Unknown" });
	}
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const { e, icon, plain } = rc;
	const PREFS = "rsa_conv_layout";
	const SORT_DEFAULT = "";

	const permissions = () => rc.permissions();
	const isPhone = () => !!(window.matchMedia && matchMedia("(max-width: 767px)").matches);

	// Phones: where the open chat sits, in screen pixels. `barBottom` and `navTop` are the edges of the theme's top bar
	// and bottom navigation (null when there is none); the visual viewport already leaves out the on-screen keyboard.
	function phoneBox({ screen, vvTop, vvHeight, barBottom, navTop }) {
		const top = Math.max(vvTop || 0, barBottom || 0);
		const bottom = Math.min((vvTop || 0) + vvHeight, navTop == null ? screen : navTop);
		return { top: Math.round(top), height: Math.max(0, Math.round(bottom - top)) };
	}

	// The theme owns the top bar and the bottom navigation, so they are found on screen rather than assumed.
	function chromeEdges(own) {
		const W = window.innerWidth, H = window.innerHeight;
		const pinned = (y) => {
			const found = [];
			for (let n of document.elementsFromPoint ? document.elementsFromPoint(W / 2, y) : []) {
				if (own.contains(n)) continue;
				for (; n && n !== document.body && n !== document.documentElement && !n.contains(own); n = n.parentElement) {
					const pos = getComputedStyle(n).position;
					if ((pos === "fixed" || pos === "sticky") && !n.closest(".page-head")) { found.push(n.getBoundingClientRect()); break; }
				}
			}
			return found;
		};
		const tops = pinned(2).filter((r) => r.bottom < H / 3).map((r) => r.bottom);
		const bar = document.querySelector(".navbar"); // a top bar that is not pinned
		if (bar) { const r = bar.getBoundingClientRect(); if (r.height && r.top <= 8 && r.bottom < H / 3) tops.push(r.bottom); }
		const navs = [2, 20, 40].flatMap((d) => pinned(H - d)).filter((r) => r.top > H / 2).map((r) => r.top);
		return { barBottom: tops.length ? Math.max(...tops) : null, navTop: navs.length ? Math.min(...navs) : null };
	}

	class ConvApp {
		constructor(page, $mount) {
			this.page = page;
			this.perm = permissions();
			this.f = { view: "my", status: "Open", tab: "mine", text: "", sort: SORT_DEFAULT, extra: {}, counts: {}, model: null };
			this.model = { inboxes: [], teams: [], labels: [], views: [], agents: [], macros: [], counts: {}, me: {}, companyName: "" };
			this.rows = []; this.cursor = null; this.more = false; this.loading = false; this.error = "";
			this.conv = null; this.panel = null; this.messages = []; this.hasMore = false; this.info = {}; this.wa = null; this.orders = null;
			this.current = null;
			this.ui = Object.assign({ listHidden: false, detailsHidden: false, railFolded: false, open: {}, closedGroups: {} }, rc.pref.get(PREFS, {}));
			this.ui.tab = "messages"; this.ui.dtab = "details"; this.ui.editAttrs = false; this.ui.copilot = {};
			this.pane = "list";
			this.composer = new rc.Composer(this);
			this.live = new rc.Live((ids) => this.onChange(ids), (s) => this.renderLive(s));
			this.$root = $(`<div class="cv" data-pane="list">
				<aside class="cv-rail" data-role="rail" aria-label="${e(__("Conversation menu"))}"></aside>
				<section class="cv-list" data-role="list" aria-label="${e(__("Conversations"))}"><div data-role="lhead"></div><div class="cv-list-body" data-role="lbody"></div></section>
				<main class="cv-thread" data-role="thread" aria-label="${e(__("Conversation"))}">
					<div class="cv-viewbar" data-role="viewbar" role="toolbar" aria-label="${e(__("Show or hide panels"))}">
						<button type="button" class="cv-vb cv-wide-only" data-act="view-menu" aria-pressed="true" title="${e(__("Show or hide the menu (key m)"))}">${icon("panel-left")}<span>${e(__("Menu"))}</span></button>
						<button type="button" class="cv-vb cv-wide-only" data-act="view-list" aria-pressed="true" title="${e(__("Show or hide the list (key [)"))}">${icon("inbox")}<span>${e(__("List"))}</span></button>
						<button type="button" class="cv-vb cv-wide-only" data-act="view-details" aria-pressed="true" title="${e(__("Show or hide the customer details (key ])"))}">${icon("user")}<span>${e(__("Details"))}</span></button>
						<button type="button" class="cv-vb cv-wide-only" data-act="reset-layout" title="${e(__("Show every panel again"))}"><span>${e(__("Show all"))}</span></button>
						<div class="cv-live" data-role="live" role="status"></div>
					</div>
					<div data-role="thead"></div><div class="cv-thread-body" data-role="tbody"></div><div class="cv-composer" data-role="comp"></div></main>
				<aside class="cv-details" data-role="details" aria-label="${e(__("Customer details"))}"></aside>
				<nav class="cv-bottombar" aria-label="${e(__("Conversation menu"))}">
					<button type="button" class="cv-bb" data-act="show-rail" data-bb="rail" aria-label="${e(__("Show the menu"))}">${icon("panel-left")}</button>
					<button type="button" class="cv-bb" data-act="back-list" data-bb="list">${icon("inbox")}<span>${e(__("Conversations"))}</span></button>
					<button type="button" class="cv-bb" data-act="show-details" data-bb="details">${icon("user")}<span>${e(__("Customer details"))}</span></button>
				</nav>
			</div>`).appendTo($mount);
			this.$live = this.$root.find('[data-role="live"]');
			this.keepAboveKeyboard();
			this.bind();
			this.applyLayout();
			this.renderRail(); this.renderListHead(); this.renderListBody(); this.renderEmptyThread(); this.renderDetails();
		}

		q(role) { return this.$root.find(`[data-role="${role}"]`); }
		toast(msg, kind) { if (window.frappe && frappe.show_alert) frappe.show_alert({ message: e(msg), indicator: kind === "bad" ? "red" : "green" }, 4); }
		fail(err) { this.toast((err && err.message) || __("Something went wrong. Please try again."), "bad"); }
		savePrefs() { rc.pref.set(PREFS, { listHidden: this.ui.listHidden, detailsHidden: this.ui.detailsHidden, railFolded: this.ui.railFolded, open: this.ui.open, closedGroups: this.ui.closedGroups }); }

		// ---- start and stop -------------------------------------------------------------------------------------------
		start(deepLink) {
			this.live.start();
			setTimeout(() => this.fit(), 0); // back on this page: the chrome around it may have changed
			this.keyHandler = (ev) => this.onKey(ev);
			document.addEventListener("keydown", this.keyHandler);
			if (!this.started) {
				this.started = true;
				this.loadRefs().then(() => this.loadList().then(() => { if (deepLink) this.select(deepLink); }));
			} else {
				this.onChange([]);
				if (deepLink && deepLink !== this.current) this.select(deepLink);
			}
		}
		stop() {
			this.live.stop();
			if (this.keyHandler) document.removeEventListener("keydown", this.keyHandler);
			this.composer.unmount();
		}

		loadRefs() {
			const soft = (key, args) => rc.api.call(key, args).then((d) => d, () => null);
			const user = window.frappe && frappe.session && frappe.session.user;
			return Promise.all([soft("listInboxes"), soft("listTeams"), soft("listLabels"), soft("listSavedViews"), soft("listAgents"), soft("listMacros"), soft("getCounts")]).then(([ib, tm, lb, sv, ag, mc, ct]) => {
				const m = this.model;
				m.inboxes = rc.arr(ib, "rows", "inboxes", "items"); m.teams = rc.arr(tm, "rows", "teams", "items"); m.labels = rc.arr(lb, "rows", "labels", "items");
				m.views = rc.arr(sv, "rows", "views", "items"); m.agents = rc.arr(ag, "rows", "agents", "items"); m.macros = rc.arr(mc, "rows", "macros", "items");
				m.counts = (ct && (ct.counts || ct)) || {};
				const mine = m.agents.find((a) => (a.user || a.name) === user);
				m.me = { name: (frappe.user && frappe.user.full_name && frappe.user.full_name()) || user || "", status: (mine && mine.status) || "Offline" };
				m.companyName = (frappe.boot && frappe.boot.sales_agent_company_name) || (frappe.defaults && frappe.defaults.get_user_default && frappe.defaults.get_user_default("Company")) || "";
				this.f.model = m;
				this.renderRail(); this.renderListBody();
			});
		}

		// ---- the list ----------------------------------------------------------------------------------------------
		query() { this.f.model = this.model; return rc.list.buildQuery(this.f); }

		loadList(append) {
			if (this.loading) return Promise.resolve();
			const qy = this.query();
			this.loading = true; this.error = "";
			if (!append) { this.cursor = null; this.more = false; }
			this.renderListBody();
			return rc.api.call("listConversations", { filters: qy.filters, tab: qy.tab, cursor: append ? this.cursor : null, limit: rc.list.PAGE }).then((d) => {
				const rows = rc.arr(d, "rows", "conversations");
				this.rows = append ? this.rows.concat(rows.filter((r) => !this.rows.some((x) => x.name === r.name))) : rows;
				this.cursor = (d && (d.next_cursor || d.cursor)) || null;
				this.more = !!this.cursor;
				if (d && d.counts) { this.f.counts = d.counts; this.model.counts = Object.assign({}, this.model.counts, d.counts); }
				this.loading = false;
				this.renderListHead(); this.renderListBody(); this.renderRail();
			}, (err) => {
				this.loading = false;
				this.error = err && err.message || __("The list could not be loaded.");
				this.renderListBody();
			});
		}

		// A live hint or a poll found changes: refresh the first page quietly, the counts, and the open conversation.
		onChange(ids) {
			if (this.refreshing) { this.again = true; return; }
			this.refreshing = true;
			const qy = this.query();
			const first = rc.api.call("listConversations", { filters: qy.filters, tab: qy.tab, cursor: null, limit: rc.list.PAGE }).then((d) => {
				const rows = rc.arr(d, "rows", "conversations");
				const next = (d && (d.next_cursor || d.cursor)) || null;
				if (!next) { this.rows = rows; this.more = false; this.cursor = null; }
				else { const seen = new Set(rows.map((r) => r.name)); this.rows = rows.concat(this.rows.filter((r) => !seen.has(r.name))); }
				if (d && d.counts) { this.f.counts = d.counts; this.model.counts = Object.assign({}, this.model.counts, d.counts); }
				this.renderListHead(); this.renderListBody(); this.renderRail();
			}, () => {});
			const counts = rc.api.call("getCounts").then((c) => { this.model.counts = Object.assign({}, this.model.counts, (c && (c.counts || c)) || {}); this.renderRail(); }, () => {});
			const cur = this.current && (!ids.length || ids.includes(String(this.current)))
				? Promise.all([this.loadMessages(true), this.loadConversation(true)]) : Promise.resolve();
			return Promise.all([first, counts, cur]).then(() => { this.refreshing = false; if (this.again) { this.again = false; this.onChange([]); } });
		}

		// ---- opening a conversation ------------------------------------------------------------------------------------
		// The open conversation is part of the address, so Back, Refresh and a copied link bring the same conversation.
		showInAddress(id) {
			try {
				const route = frappe.get_route && frappe.get_route();
				if (!route || route[0] !== "sales-inbox" || decodeURIComponent(route[1] || "") === id) return;
				history.replaceState(history.state, "", frappe.router.make_url(["sales-inbox", id]));
			} catch (err) { /* the address is a convenience only */ }
		}
		select(id) {
			if (!id) return;
			this.composer.unmount();
			this.current = id; this.conv = this.rows.find((r) => r.name === id) || null; this.panel = null; this.messages = []; this.hasMore = false; this.info = {}; this.wa = null; this.orders = null;
			this.ui.tab = "messages"; this.ui.editAttrs = false; this.ui.copilot = {};
			this.showInAddress(id);
			this.setPane("thread");
			this.renderListBody(); this.renderThreadShell(true); this.renderDetails();
			const row = this.rows.find((r) => r.name === id);
			if (row && row.unread) { row.unread = 0; this.renderListBody(); }
			rc.api.call("markRead", { id }).then(() => {}, () => {});
			return Promise.all([this.loadConversation(), this.loadMessages(), this.loadPanel()]).then(() => { this.afterOpen(); });
		}
		afterOpen() { const h = this.$root.find('[data-role="thead"] [data-focus]')[0]; if (h && window.matchMedia && matchMedia("(max-width: 767px)").matches) h.focus({ preventScroll: true }); }

		loadConversation(quiet) {
			const id = this.current;
			return rc.api.call("getConversation", { id }).then((d) => {
				if (id !== this.current) return;
				const c = (d && d.conversation) || d || {};
				// The server sends each label as {name, title, colour}; the screens work with label names (as the list does).
				if (Array.isArray(c.labels)) c.labels = c.labels.map((l) => (l && typeof l === "object" ? l.name : l));
				this.conv = Object.assign({}, this.conv || {}, c);
				this.info = (d && (d.inbox_info || d.info)) || c.inbox_info || {};
				const row = this.rows.find((r) => r.name === id);
				if (row) Object.assign(row, { status: this.conv.status, priority: this.conv.priority, assigned_to: this.conv.assigned_to, labels: this.conv.labels || row.labels });
				this.renderHead(); this.renderComposerBanner(); if (!quiet) this.renderDetails(); else this.renderDetailsQuiet();
				if (!quiet || !this.wa) this.loadWhatsapp();
			}, (err) => { if (id === this.current && !quiet) this.q("tbody").html(`<div class="cv-state cv-state-bad" role="alert"><p>${e(err.message)}</p><button type="button" class="cv-btn" data-act="reopen-view">${e(__("Try again"))}</button></div>`); });
		}
		loadMessages(quiet, before) {
			const id = this.current;
			return rc.api.call("listMessages", { id, before: before || null, limit: 30 }).then((d) => {
				if (id !== this.current) return;
				const got = rc.arr(d, "messages", "rows", "items");
				const byName = new Map((before ? got.concat(this.messages) : this.messages.concat(got)).map((m) => [m.name, m]));
				const merged = Array.from(byName.values()).sort((a, b) => String(a.sent_at || a.creation || "").localeCompare(String(b.sent_at || b.creation || "")));
				this.messages = merged;
				if (!quiet || before) this.hasMore = d && d.has_more != null ? !!d.has_more : got.length >= 30;
				this.renderMessages(before ? "keep" : (quiet ? "smart" : "bottom"));
			}, (err) => { if (id === this.current && !quiet) this.q("tbody").html(`<div class="cv-state cv-state-bad" role="alert"><p>${e(err.message)}</p></div>`); });
		}
		loadPanel() {
			const id = this.current;
			return rc.api.call("contactPanel", { id }).then((d) => { if (id === this.current) { this.panel = flatPanel(d); this.renderDetails(); this.ensureOrders(); if (this.ui.tab === "dash") this.renderMessages(); } }, () => {
				if (id === this.current) { this.panel = this.panel || {}; this.renderDetails(); }
			});
		}

		// ---- drawing -------------------------------------------------------------------------------------------------
		renderRail() {
			const m = this.model;
			this.q("rail").html(rc.list.railHtml({ active: this.f.view, counts: m.counts, inboxes: m.inboxes, teams: m.teams, labels: m.labels, views: m.views, me: m.me,
				companyName: m.companyName, closed: this.ui.closedGroups, text: this.f.text }));
		}
		renderListHead() { this.q("lhead").html(rc.list.headHtml(this.f, this.model, this.rows.length)); }
		renderListBody() {
			const empty = this.f.text ? __("Nothing matches your search.") : this.f.view === "my" ? __("Nothing is assigned to you right now.") : __("No conversations here.");
			const keepScroll = this.q("list").find(".cv-list-body")[0];
			const top = keepScroll ? keepScroll.scrollTop : 0;
			this.q("lbody").html(rc.list.bodyHtml({ rows: this.rows, loading: this.loading, more: this.more, error: this.error, current: this.current, model: this.model, now: new Date(), emptyText: empty }));
			if (keepScroll) keepScroll.scrollTop = top;
			// A cut name keeps its full text as a tooltip (set here, as text, never built into the markup).
			this.q("lbody").find(".cv-card-name").each((i, el) => { el.title = el.textContent; });
		}
		renderLive(s) {
			const st = s || this.live.state;
			this.$live.attr("class", `cv-live ${st.ok ? (st.live ? "on" : "sync") : "bad"}`)
				.text(!st.ok ? __("Offline. Trying again") : st.live ? __("Live") : __("Syncing"))
				.attr("title", st.live ? __("New messages appear by themselves") : __("Checking for new messages every 30 seconds"));
		}
		renderEmptyThread() {
			this.q("thead").empty(); this.q("comp").empty();
			const back = this.ui.listHidden ? `<button type="button" class="cv-btn cv-btn-primary" data-act="show-list">${e(__("Show the list"))}</button>` : "";
			this.q("tbody").html(`<div class="cv-state" role="status">${icon("all", "cv-state-i")}<p>${e(this.ui.listHidden ? __("The list is hidden.") : __("Choose a conversation from the list."))}</p>${back}</div>`);
		}
		renderThreadShell(loading) {
			this.renderHead();
			this.q("tbody").html(loading ? `<div class="cv-skel" role="status" aria-label="${e(__("Loading"))}">${"<div class=\"cv-skel-line\"></div>".repeat(6)}</div>` : "");
			this.mountComposer();
		}
		renderHead() {
			if (!this.conv) return;
			this.q("thead").html(rc.thread.headerHtml(this.conv, this.model, { tab: this.ui.tab, now: new Date() }));
		}
		mountComposer() {
			const $c = this.q("comp");
			$c.html(`<div data-role="banner"></div>${this.composer.html()}`);
			this.composer.mount($c, this.current);
		}
		renderComposerBanner() {
			const locked = this.composer && this.composer.isLocked && (this.wa && this.wa.window_open === false || this.composer.needsReconnect());
			this.q("comp").find('[data-role="banner"]').html(locked ? "" : rc.thread.windowHtml(this.info));
			if (this.composer && this.composer.applyWindow) this.composer.applyWindow();
		}
		// WhatsApp: ask whether the 24-hour window is open and which templates may be sent (a closed window locks the free reply).
		loadWhatsapp() {
			const id = this.current, c = this.conv || {};
			if (!id || c.channel !== "WhatsApp" || this.canReply === false) { this.wa = null; return Promise.resolve(); }
			return rc.api.call("listWhatsappTemplates", { id }).then((d) => {
				if (id !== this.current) return;
				this.wa = { window_open: !d || d.window_open !== false, reason: (d && d.reason) || "", items: rc.arr(d, "items", "rows", "templates"), connection: (d && d.connection) || null };
				this.renderComposerBanner();
			}, () => { if (id === this.current) { this.wa = null; this.renderComposerBanner(); } });
		}
		openWhatsappSettings() { if (window.frappe && frappe.set_route) frappe.set_route("conversation-settings", "whatsapp"); }
		windowClosed(reason) {
			this.wa = Object.assign({ items: [] }, this.wa, { window_open: false, reason: reason || (this.wa && this.wa.reason) || "" });
			this.renderComposerBanner();
			return this.loadWhatsapp().then(() => { if (this.wa) this.wa.window_open = false; this.renderComposerBanner(); });
		}
		renderMessages(scroll) {
			const body = this.q("tbody")[0];
			if (this.ui.tab === "dash") { this.q("tbody").html(rc.thread.dashboardHtml(this.panel)); return; }
			const nearBottom = !body || body.scrollHeight - body.scrollTop - body.clientHeight < 80;
			const prevH = body ? body.scrollHeight : 0, prevTop = body ? body.scrollTop : 0;
			if (!this.messages.length) {
				this.q("tbody").html(`<div class="cv-state" role="status">${icon("all", "cv-state-i")}<p>${e(__("No messages yet."))}</p></div>`);
				return;
			}
			this.q("tbody").html(rc.thread.threadHtml(this.messages, { model: this.model, now: new Date(), hasMore: this.hasMore, contactName: (this.conv && this.conv.contact_name) || "" }));
			if (scroll === "keep") body.scrollTop = body.scrollHeight - prevH + prevTop;
			else if (scroll === "bottom" || nearBottom) body.scrollTop = body.scrollHeight;
		}
		detailsUi() { return { tab: this.ui.dtab, open: this.ui.open, editAttrs: this.ui.editAttrs, copilot: this.ui.copilot, orders: this.orders }; }
		// Orders load only when the details pane can be seen, and never hold up the thread.
		detailsVisible() {
			const narrow = window.matchMedia && matchMedia("(max-width: 1279px)").matches;
			return narrow ? this.pane === "details" : !this.ui.detailsHidden;
		}
		ensureOrders() {
			const id = this.current;
			if (!id || !this.detailsVisible() || (this.orders && this.orders.for === id)) return;
			this.orders = { for: id, state: "loading", rows: [] };
			this.renderDetailsQuiet();
			rc.api.call("getContactOrders", { conversation: id }).then((d) => {
				if (id !== this.current) return;
				const st = (d && d.status) || "ok";
				this.orders = { for: id, state: st, message: (d && d.message) || "", rows: rc.arr(d, "orders", "rows") };
				this.renderDetailsQuiet();
			}, () => { if (id === this.current) { this.orders = { for: id, state: "error", rows: [] }; this.renderDetailsQuiet(); } });
		}
		renderDetails() {
			const $d = this.q("details");
			if (!this.conv) { $d.html(`<div class="cv-state" role="status"><p>${e(__("Details of the customer appear here."))}</p></div>`); return; }
			$d.html(rc.contact.detailsHtml(this.conv, this.panel || {}, this.model, this.detailsUi(), this.perm));
		}
		// A background refresh must not close a menu or discard what someone is typing in the right pane.
		renderDetailsQuiet() { const a = document.activeElement; if (a && $.contains(this.q("details")[0], a)) return; this.renderDetails(); }
		renderComposerBannerOnly() { this.renderComposerBanner(); }

		// ---- layout ----------------------------------------------------------------------------------------------------
		applyLayout() { setTimeout(() => this.ensureOrders(), 0);
			this.$root.toggleClass("no-list", !!this.ui.listHidden).toggleClass("no-details", !!this.ui.detailsHidden).toggleClass("rail-folded", !!this.ui.railFolded);
			// The panel bar is never inside a panel, so every hidden panel has a labelled way back.
			const vb = this.q("viewbar");
			vb.find('[data-act="view-menu"]').attr("aria-pressed", String(!this.ui.railFolded));
			vb.find('[data-act="view-list"]').attr("aria-pressed", String(!this.ui.listHidden));
			vb.find('[data-act="view-details"]').attr("aria-pressed", String(!this.ui.detailsHidden));
			vb.find('[data-act="reset-layout"]').toggle(!!(this.ui.railFolded || this.ui.listHidden || this.ui.detailsHidden));
			if (!this.current && !!this.q("tbody").find('[data-act="show-list"]').length !== !!this.ui.listHidden) this.renderEmptyThread();
		}
		keepAboveKeyboard() {
			const vv = window.visualViewport;
			const fit = () => this.fit();
			if (vv) { vv.addEventListener("resize", fit); vv.addEventListener("scroll", fit); }
			window.addEventListener("resize", fit);
			this.$root.on("focusin focusout", "textarea, input", () => setTimeout(fit, 50));
			fit();
		}
		// On a phone the open chat (and its details) fills the screen between the top bar and the bottom navigation.
		fit() {
			const el = this.$root && this.$root[0];
			if (!el) return;
			const vv = window.visualViewport, phone = isPhone();
			const vvh = vv ? vv.height : window.innerHeight;
			el.style.setProperty("--cv-vvh", phone && vv ? `${Math.round(vvh)}px` : "");
			const full = phone && (this.pane === "thread" || this.pane === "details");
			if (full && !el.getClientRects().length) return; // the page is not on screen
			const body = this.q("tbody")[0];
			const atEnd = body && body.scrollHeight - body.scrollTop - body.clientHeight < 80;
			if (!full) {
				el.classList.remove("cv-full", "cv-kb", "cv-overnav");
				["top", "left", "width", "height"].forEach((k) => (el.style[k] = ""));
				return;
			}
			if (window.innerWidth !== this.fitWidth) { this.fitWidth = window.innerWidth; this.fullHeight = 0; }
			this.fullHeight = Math.max(this.fullHeight, vvh);
			const active = document.activeElement;
			const typing = !!active && el.contains(active) && /^(TEXTAREA|INPUT)$/.test(active.tagName);
			const edges = chromeEdges(el);
			const box = phoneBox(Object.assign({ screen: window.innerHeight, vvTop: vv ? vv.offsetTop : 0, vvHeight: vvh }, edges));
			el.classList.add("cv-full");
			el.classList.toggle("cv-kb", typing && this.fullHeight - vvh > 150);
			el.classList.toggle("cv-overnav", edges.navTop != null || el.classList.contains("cv-kb"));
			// A blurred or moved parent makes "fixed" count from the parent, so measure where 0,0 lands first.
			el.style.top = "0px"; el.style.left = "0px";
			const origin = el.getBoundingClientRect();
			el.style.top = `${box.top - origin.top}px`; el.style.left = `${-origin.left}px`;
			el.style.width = `${window.innerWidth}px`; el.style.height = `${box.height}px`;
			if (atEnd) body.scrollTop = body.scrollHeight;
		}
		setPane(p) { this.pane = p; if (p === "details") setTimeout(() => this.ensureOrders(), 0); this.$root.attr("data-pane", p); this.fit(); this.$root.find(".cv-bb").each(function () { const on = this.getAttribute("data-bb") === p; if (on) this.setAttribute("aria-current", "true"); else this.removeAttribute("aria-current"); }); }
		attachmentsAllowed() { const c = this.conv || {}; const i = this.info || {}; return !!(i.allow_attachments || (rc.list.inboxMap(this.model)[c.inbox] || {}).allow_attachments); }
		get canReply() { return this.perm.reply && (this.conv ? this.conv.can_reply !== false : true); }
		variables() { return { "contact.name": (this.conv && this.conv.contact_name) || "", "agent.name": (this.model.me && this.model.me.name) || "", "conversation.id": this.conv ? this.conv.display_id : "" }; }
		afterSend(note) { this.toast(note ? __("Note added") : __("Message sent"), "ok"); this.loadMessages(false); this.loadConversation(true); this.onChange([]); }
		afterAction() { this.loadConversation(); this.loadMessages(true); this.onChange([]); }

		// ---- events ------------------------------------------------------------------------------------------------------
		bind() {
			const r = this.$root;
			r.on("keydown", '[role="tab"]', (ev) => {
				const k = ev.key; if (k !== "ArrowRight" && k !== "ArrowLeft" && k !== "Home" && k !== "End") return;
				const rtl = getComputedStyle(ev.currentTarget).direction === "rtl";
				const tabs = $(ev.currentTarget).closest('[role="tablist"]').find('[role="tab"]').toArray(); if (tabs.length < 2) return;
				let i = tabs.indexOf(ev.currentTarget);
				if (k === "Home") i = 0; else if (k === "End") i = tabs.length - 1; else i = (i + ((k === "ArrowRight") !== rtl ? 1 : -1) + tabs.length) % tabs.length;
				ev.preventDefault(); tabs[i].focus(); tabs[i].click();
			});
			r.on("click", "[data-view]", (ev) => this.chooseView(ev.currentTarget.dataset.view));
			r.on("click", "[data-group]", (ev) => { const g = ev.currentTarget.dataset.group; this.ui.closedGroups[g] = !this.ui.closedGroups[g]; this.savePrefs(); this.renderRail(); });
			r.on("click", "[data-tab]", (ev) => { this.f.tab = ev.currentTarget.dataset.tab; this.loadList(); });
			r.on("click", ".cv-card", (ev) => { const id = ev.currentTarget.dataset.id; this.select(id); });
			r.on("click", "[data-ttab]", (ev) => { this.ui.tab = ev.currentTarget.dataset.ttab; this.renderHead(); this.renderMessages("bottom"); });
			r.on("click", "[data-dtab]", (ev) => { this.ui.dtab = ev.currentTarget.dataset.dtab; this.renderDetails(); });
			r.on("click", "[data-fold]", (ev) => { const k = ev.currentTarget.dataset.fold; this.ui.open[k] = this.ui.open[k] === false; this.savePrefs(); this.renderDetails(); });
			r.on("click", "[data-clear]", (ev) => this.clearFilter(ev.currentTarget.dataset.clear));
			r.on("click", "[data-open]", (ev) => this.select(ev.currentTarget.dataset.open));
			r.on("click", "[data-copy]", (ev) => rc.copyText(ev.currentTarget.dataset.copy).then(() => this.toast(__("Copied"), "ok"), () => this.toast(__("Could not copy. Please copy it by hand."), "bad")));
			r.on("click", "[data-rmlabel]", (ev) => this.act("remove-label", ev.currentTarget.dataset.rmlabel));
			r.on("click", "[data-macro]", (ev) => this.runMacro(ev.currentTarget.dataset.macro));
			r.on("click", "[data-addlabel-name]", (ev) => this.act("add-label", ev.currentTarget.dataset.addlabelName));
			r.on("click", "[data-act]", (ev) => this.onAct(ev.currentTarget.dataset.act, ev.currentTarget, ev));
			r.on("change", "[data-f]", (ev) => this.onField(ev.currentTarget.dataset.f, ev.currentTarget.value));
			r.on("input", '[data-role="search"]', rc.debounce((ev) => { this.f.text = ev.target.value; this.loadList(); }, 350));
			r.on("submit", '[data-role="attr-form"]', (ev) => { ev.preventDefault(); this.saveAttrs(ev.currentTarget); });
			r.on("submit", '[data-role="cnote"]', (ev) => { ev.preventDefault(); this.saveContactNote(ev.currentTarget); });
			r.on("scroll", ".cv-list-body", rc.debounce((ev) => { const el = ev.currentTarget; if (el.scrollHeight - el.scrollTop - el.clientHeight < 300 && this.more && !this.loading) this.loadList(true); }, 100));
			r.on("keydown", ".cv-list-body", (ev) => { if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { ev.preventDefault(); this.step(ev.key === "ArrowDown" ? 1 : -1, true); } });
			// Capture phase: a click outside closes an open menu before the click that may open the next one is handled.
			document.addEventListener("click", (ev) => { if (this.$menu && !$(ev.target).closest(".cv-menu-pop").length) this.closeMenu(); }, true);
		}

		chooseView(key) {
			this.f.view = key; this.f.tab = rc.list.viewFor(key, this.model).tab; this.f.extra = {}; this.f.text = "";
			this.setPane("list");
			this.renderRail(); this.loadList();
		}
		clearFilter(k) {
			if (k === "text") this.f.text = ""; else if (k === "waiting") delete this.f.extra.waiting; else delete this.f.extra[k];
			this.renderRail(); this.loadList();
		}
		onField(name, value) {
			if (name === "assignee") return this.act("assign", value);
			if (name === "team") return this.act("team", value);
			if (name === "priority") return this.act("priority", value);
			if (name === "addlabel" && value) return this.act("add-label", value);
		}

		step(dir, focus) {
			if (!this.rows.length) return;
			const i = this.rows.findIndex((r) => r.name === this.current);
			const next = this.rows[Math.min(this.rows.length - 1, Math.max(0, i + dir))];
			if (next) { this.select(next.name); if (focus) setTimeout(() => this.$root.find(`.cv-card[data-id="${CSS.escape(next.name)}"]`).trigger("focus"), 0); }
		}

		onAct(act, el, ev) {
			const id = this.current;
			switch (act) {
				case "reload": return this.loadList();
				case "more": return this.loadList(true);
				case "fold-rail": case "unfold-rail": {
					// The slim strip keeps a button in the same place, and the keyboard focus moves to it.
					this.ui.railFolded = !this.ui.railFolded; this.savePrefs(); this.applyLayout();
					const b = this.$root.find(this.ui.railFolded ? '[data-act="unfold-rail"]' : '[data-act="fold-rail"]')[0]; if (b) b.focus();
					return;
				}
				case "reset-layout": return this.resetLayout();
				case "view-menu": this.ui.railFolded = !this.ui.railFolded; this.savePrefs(); return this.applyLayout();
				case "view-list": this.ui.listHidden = !this.ui.listHidden; this.savePrefs(); return this.applyLayout();
				case "view-details": this.ui.detailsHidden = !this.ui.detailsHidden; this.savePrefs(); return this.applyLayout();
				case "show-rail": return this.setPane("rail");
				case "collapse-list": this.ui.listHidden = true; this.savePrefs(); return this.applyLayout();
				case "show-list": this.ui.listHidden = false; this.savePrefs(); return this.applyLayout();
				case "toggle-details": if (window.matchMedia && matchMedia("(max-width: 1279px)").matches) return this.setPane(this.pane === "details" ? "thread" : "details"); this.ui.detailsHidden = !this.ui.detailsHidden; this.savePrefs(); return this.applyLayout();
				case "back": case "back-list": return this.setPane("list");
				case "show-details": return this.setPane("details");
				case "back-thread": return this.setPane("thread");
				case "reopen-view": return this.select(id);
				case "compose": return this.compose();
				case "status-menu": return this.menu(el, [["All", __("All statuses")], ...rc.STATUSES()].map((s) => ({ label: s[1], on: (this.f.status || "Open") === s[0], run: () => { this.f.status = s[0]; this.loadList(); } })));
				case "sort-menu": return this.menu(el, rc.list.SORTS().map((s) => ({ label: s[1], on: (this.f.sort || "") === s[0], run: () => { this.f.sort = s[0]; this.loadList(); } })));
				case "filter-menu": return this.filterPanel(el);
				case "filter-clear": this.f.extra = {}; this.closeMenu(); this.renderRail(); return this.loadList();
				case "save-view": return this.saveView();
				case "my-status": return this.menu(el, [["Online", __("Online")], ["Busy", __("Busy")], ["Offline", __("Offline")]].map((s) => ({ label: s[1], on: this.model.me.status === s[0], run: () => this.setMyStatus(s[0]) })), true);
				case "shortcuts": return this.shortcuts();
				case "resolve": return this.setStatus("Resolved");
				case "hand-back": return rc.api.call("handBack", { id }).then(() => { this.toast(__("The assistant will answer the next message"), "ok"); this.afterAction(); }, (er) => this.fail(er));
				case "reopen": return this.setStatus("Open");
				case "status-actions": return this.menu(el, this.statusItems());
				case "thread-more": return this.menu(el, [
					...(isPhone() ? this.statusItems() : []), // no room for the arrow next to Resolve on a phone
					{ label: __("Mark as unread"), icon: "eye", run: () => rc.api.call("markUnread", { id }).then(() => { this.toast(__("Marked as unread"), "ok"); this.onChange([]); }, (er) => this.fail(er)) },
					{ label: __("Copy the link"), icon: "link", run: () => rc.copyText(`${location.origin}/desk/sales-inbox/${id}`).then(() => this.toast(__("Copied"), "ok")) },
					{ label: __("Refresh"), icon: "refresh", run: () => this.select(id) },
					...(this.perm.manager ? [{ label: __("Delete this conversation"), icon: "trash", run: () => this.deleteConversation() }] : []),
				]);
				case "earlier": return this.loadMessages(true, this.messages[0] && this.messages[0].name);
				case "retry": return rc.api.call("retryDelivery", { message: el.dataset.m }).then(() => { this.toast(__("Trying again"), "ok"); this.loadMessages(true); }, (er) => this.fail(er));
				case "draft-approve": return rc.api.call("approveDraft", { message: el.dataset.m }).then(() => { this.toast(__("Sent"), "ok"); this.loadMessages(true); this.loadConversation(true); }, (er) => this.fail(er));
				case "draft-discard": return rc.api.call("discardDraft", { message: el.dataset.m }).then(() => { this.toast(__("Discarded"), "ok"); this.loadMessages(true); }, (er) => this.fail(er));
				case "draft-edit": return this.editDraft(el.dataset.m);
				case "attr-edit": this.ui.editAttrs = true; return this.renderDetails();
				case "attr-cancel": this.ui.editAttrs = false; return this.renderDetails();
				case "c-start": return this.compose(this.panel);
				case "c-edit": this.ui.open.attrs = true; this.ui.editAttrs = true; this.ui.dtab = "details"; return this.renderDetails();
				case "c-merge": return this.mergeContact();
				case "c-block": return this.blockContact();
				case "c-delete": return this.eraseContact();
				case "c-stop": return this.stopContact();
				case "c-export": return this.exportContact();
				case "ai-suggest": case "ai-summary": case "ai-labels": return this.copilot(act);
				default: return null;
			}
		}

		statusItems() {
			return [
				{ label: __("Resolve"), icon: "check", run: () => this.setStatus("Resolved") },
				{ label: __("Snooze for 1 hour"), icon: "snooze", run: () => this.snooze(1) },
				{ label: __("Snooze for 4 hours"), icon: "snooze", run: () => this.snooze(4) },
				{ label: __("Snooze until tomorrow"), icon: "snooze", run: () => this.snoozeTomorrow() },
				{ label: __("Snooze until next week"), icon: "snooze", run: () => this.snoozeWeek() },
				{ label: __("Snooze until a date..."), icon: "snooze", run: () => this.snoozeCustom() },
				{ label: __("Waiting for the customer"), icon: "clock", run: () => this.setStatus("Pending") },
				{ label: __("Reopen"), icon: "refresh", run: () => this.setStatus("Open") },
			];
		}

		act(kind, value) {
			const id = this.current;
			if (!id) return;
			let p;
			if (kind === "assign") p = value ? rc.api.call("assign", { id, user: value, team: null }) : rc.api.call("unassign", { id });
			else if (kind === "team") p = rc.api.call("assign", { id, user: this.conv.assigned_to || null, team: value || null });
			else if (kind === "priority") p = rc.api.call("setPriority", { id, priority: value });
			else if (kind === "add-label") p = rc.api.call("addLabel", { id, label: value });
			else if (kind === "remove-label") p = rc.api.call("removeLabel", { id, label: value });
			p.then(() => { this.toast(__("Saved"), "ok"); this.afterAction(); }, (err) => { this.fail(err); this.renderDetails(); });
		}

		setStatus(status, until) {
			const id = this.current;
			return rc.api.call("setStatus", { id, status, until: until || null }).then(() => {
				this.toast(status === "Resolved" ? __("Resolved") : status === "Open" ? __("Reopened") : status === "Snoozed" ? __("Snoozed") : __("Saved"), "ok");
				this.afterAction();
				if (status === "Resolved" && this.f.status === "Open") this.rows = this.rows.filter((r) => r.name !== id), this.renderListBody();
			}, (err) => this.fail(err));
		}
		snooze(hours) { this.setStatus("Snoozed", new Date(Date.now() + hours * 3600000).toISOString()); }
		snoozeTomorrow() { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(9, 0, 0, 0); this.setStatus("Snoozed", d.toISOString()); }
		snoozeWeek() { const d = new Date(); d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7)); d.setHours(9, 0, 0, 0); this.setStatus("Snoozed", d.toISOString()); }
		snoozeCustom() {
			const dlg = new frappe.ui.Dialog({
				title: __("Snooze until"),
				fields: [{ fieldtype: "HTML", fieldname: "h", options: `<label class="cv-field"><span>${e(__("Date and time"))}</span><input type="datetime-local" class="form-control" data-role="snz"></label>` }],
				primary_action_label: __("Snooze"),
				primary_action: () => {
					const v = dlg.$wrapper.find('[data-role="snz"]').val();
					const d = v ? new Date(v) : null;
					if (!d || isNaN(d) || d.getTime() < Date.now()) return this.toast(__("Please pick a time in the future."), "bad");
					dlg.hide(); this.setStatus("Snoozed", d.toISOString());
				},
			});
			dlg.set_secondary_action(() => dlg.hide()); dlg.set_secondary_action_label(__("Cancel"));
			dlg.show();
		}
		setMyStatus(status) {
			rc.api.call("setMyStatus", { status }).then(() => { this.model.me.status = status; this.renderRail(); this.toast(__("Saved"), "ok"); }, (err) => this.fail(err));
		}
		runMacro(name) { rc.api.call("runMacro", { id: this.current, macro: name }).then(() => { this.toast(__("Done"), "ok"); this.afterAction(); }, (err) => this.fail(err)); }

		deleteConversation() {
			if (!window.rsa_ui) return;
			rsa_ui.confirm(__("Delete this conversation?"), __("The conversation and its messages will be removed. This cannot be undone from here."), __("Delete"), () => {
				rc.api.call("deleteConversation", { id: this.current }).then(() => {
					this.rows = this.rows.filter((r) => r.name !== this.current); this.current = null; this.conv = null; this.renderEmptyThread(); this.renderDetails(); this.renderListBody(); this.setPane("list");
					this.toast(__("Deleted"), "ok");
				}, (err) => this.fail(err));
			});
		}
		editDraft(name) {
			const m = this.messages.find((x) => x.name === name);
			const dlg = new frappe.ui.Dialog({
				title: __("Edit the reply"),
				fields: [{ fieldtype: "Small Text", fieldname: "text", label: __("Reply"), default: (m && (m.body_text || m.text)) || "", reqd: 1 }],
				primary_action_label: __("Save and send"),
				primary_action: (v) => {
					dlg.hide();
					rc.api.call("editDraft", { message: name, text: v.text }).then(() => rc.api.call("approveDraft", { message: name })).then(() => { this.toast(__("Sent"), "ok"); this.loadMessages(true); }, (er) => this.fail(er));
				},
			});
			dlg.set_secondary_action(() => dlg.hide()); dlg.set_secondary_action_label(__("Cancel"));
			dlg.show();
		}

		// ---- contact actions ---------------------------------------------------------------------------------------------
		saveAttrs(form) {
			const values = {};
			const defs = rc.arr(this.panel && this.panel.attribute_defs);
			for (const d of defs) {
				const el = form.elements[d.key];
				if (!el) continue;
				values[d.key] = el.type === "checkbox" ? (el.checked ? 1 : 0) : el.value;
			}
			rc.api.call("setContactAttributes", { prospect: this.panel.prospect || this.conv.contact, values }).then(() => { this.ui.editAttrs = false; this.toast(__("Saved"), "ok"); this.loadPanel(); }, (err) => this.fail(err));
		}
		saveContactNote(form) {
			const note = String(form.querySelector("textarea").value || "").trim();
			if (!note) return;
			rc.api.call("addContactNote", { prospect: this.panel.prospect || this.conv.contact, note }).then(() => { this.toast(__("Saved"), "ok"); this.loadPanel(); }, (err) => this.fail(err));
		}
		blockContact() {
			const blocked = !(this.panel && this.panel.blocked);
			const go = () => rc.api.call("setContactBlocked", { prospect: this.panel.prospect || this.conv.contact, blocked }).then(() => { this.toast(blocked ? __("Blocked") : __("Unblocked"), "ok"); this.loadPanel(); }, (err) => this.fail(err));
			if (!blocked || !window.rsa_ui) return go();
			rsa_ui.confirm(__("Block this person?"), __("They will not be able to write to you, and you cannot write to them, until you unblock them."), __("Block"), go);
		}
		mergeContact() {
			const from = this.panel.prospect || this.conv.contact;
			const dlg = new frappe.ui.Dialog({
				title: __("Merge with another person"),
				fields: [{ fieldtype: "Link", options: "Sales Prospect", fieldname: "into", label: __("The other person"), reqd: 1, description: __("Their conversations and details will be joined with this person's.") }],
				primary_action_label: __("Merge"),
				primary_action: (v) => { dlg.hide(); rc.api.call("mergeContacts", { prospect: from, into: v.into }).then(() => { this.toast(__("Merged"), "ok"); this.select(this.current); }, (err) => this.fail(err)); },
			});
			dlg.set_secondary_action(() => dlg.hide()); dlg.set_secondary_action_label(__("Cancel"));
			dlg.show();
		}
		stopContact() {
			if (!window.rsa_ui) return;
			rsa_ui.confirm(__("They asked us to stop?"), __("We will not send them automatic messages again. They can agree again themselves in the chat."), __("Yes, stop"), () => {
				rc.api.call("setContactConsent", { prospect: this.panel.prospect || this.conv.contact, state: "Withdrawn" }).then(() => { this.toast(__("Saved"), "ok"); this.loadPanel(); }, (err) => this.fail(err));
			});
		}
		exportContact() {
			rc.api.call("getContactExport", { prospect: this.panel.prospect || this.conv.contact }).then((data) => {
				const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
				const a = document.createElement("a");
				a.href = url; a.download = "contact-data.json"; document.body.appendChild(a); a.click(); a.remove();
				setTimeout(() => URL.revokeObjectURL(url), 1000);
			}, (err) => this.fail(err));
		}
		eraseContact() {
			if (!window.rsa_ui) return;
			rsa_ui.confirm(__("Delete this person's data?"), __("Their messages, notes and chat history will be removed for good. We keep a short record that this was done."), __("Delete"), () => {
				rc.api.call("eraseContact", { prospect: this.panel.prospect || this.conv.contact }).then(() => { this.toast(__("Deleted"), "ok"); this.current = null; this.conv = null; this.renderEmptyThread(); this.renderDetails(); this.loadList(); this.setPane("list"); }, (err) => this.fail(err));
			});
		}
		compose(panel) {
			const dlg = new frappe.ui.Dialog({
				title: __("Start a new conversation"),
				fields: [
					{ fieldtype: "Select", fieldname: "inbox", label: __("Send from"), options: this.model.inboxes.map((i) => ({ value: i.name, label: i.title || i.name })), reqd: 1 },
					{ fieldtype: "Data", fieldname: "name", label: __("Name"), default: (panel && panel.name) || "" },
					{ fieldtype: "Data", fieldname: "email", label: __("Email"), default: (panel && panel.email) || "" },
					{ fieldtype: "Data", fieldname: "phone", label: __("Phone"), default: (panel && panel.phone) || "" },
					{ fieldtype: "Small Text", fieldname: "text", label: __("First message"), reqd: 1 },
				],
				primary_action_label: __("Send"),
				primary_action: (v) => {
					dlg.hide();
					rc.api.call("startConversation", { inbox: v.inbox, name: v.name || null, email: v.email || null, phone: v.phone || null, text: v.text, prospect: panel ? (panel.prospect || null) : null }).then((d) => {
						const id = d && (d.conversation || d.name || d.id);
						this.toast(__("Sent"), "ok"); this.loadList().then(() => id && this.select(id));
					}, (err) => this.fail(err));
				},
			});
			dlg.set_secondary_action(() => dlg.hide()); dlg.set_secondary_action_label(__("Cancel"));
			dlg.show();
		}

		// ---- AI helper tab -----------------------------------------------------------------------------------------------
		copilot(act) {
			const id = this.current, st = this.ui.copilot = { busy: true };
			this.renderDetails();
			const done = (patch) => { this.ui.copilot = patch; this.renderDetails(); };
			const soft = (err) => done({ error: err && !err.network && !err.soon && err.message ? err.message : __("AI help is not available right now.") });
			if (act === "ai-suggest") rc.api.call("aiSuggest", { conversation: id, instruction: null }).then((d) => { done({}); document.dispatchEvent(new CustomEvent("conv:copilot:suggest", { detail: { conversation: id, text: (d && d.text) || String(d || ""), citations: (d && d.citations) || [] } })); this.ui.dtab = "details"; this.renderDetails(); }, soft);
			else if (act === "ai-summary") rc.api.call("aiSummarize", { conversation: id }).then((d) => done({ summary: typeof d === "string" ? d : (d && (d.text || d.summary)) || "" }), soft);
			else rc.api.call("aiLabels", { conversation: id }).then((d) => { const names = rc.arr(d, "labels", "rows"); const map = rc.list.labelMap(this.model); done({ labels: names.map((n) => { const k = typeof n === "string" ? n : n.name || n.title; const l = map[k] || this.model.labels.find((x) => x.title === k); return l ? { name: l.name, title: l.title || l.name } : null; }).filter(Boolean) }); }, soft);
			void st;
		}

		// ---- menus and dialogs -----------------------------------------------------------------------------------------
		closeMenu() { if (this.$menu) { this.$menu.remove(); this.$menu = null; if (this.menuFrom) { try { this.menuFrom.focus(); } catch (err) { /* gone */ } } } this.menuFrom = null; }
		menu(anchor, items, above) {
			this.closeMenu();
			this.menuFrom = anchor;
			const $m = this.$menu = $(`<ul class="cv-menu cv-menu-pop" role="menu">${items.map((it, i) => `<li role="none"><button type="button" role="menuitem" data-i="${i}"${it.on ? ' aria-current="true"' : ""}>${it.icon ? icon(it.icon) : ""}<span>${e(it.label)}</span>${it.on ? icon("check", "cv-menu-on") : ""}</button></li>`).join("")}</ul>`).appendTo(document.body);
			const r = anchor.getBoundingClientRect(), mw = 230;
			const left = Math.max(8, Math.min(window.innerWidth - mw - 8, r.right - mw));
			$m.css({ left: `${left}px`, width: `${mw}px`, top: above ? "auto" : `${r.bottom + 4}px`, bottom: above ? `${window.innerHeight - r.top + 4}px` : "auto" });
			$m.on("click", "button", (ev) => { const it = items[Number(ev.currentTarget.dataset.i)]; this.closeMenu(); if (it && it.run) it.run(); });
			$m.on("keydown", (ev) => {
				const btns = $m.find("button").toArray(), i = btns.indexOf(document.activeElement);
				if (ev.key === "ArrowDown") { ev.preventDefault(); btns[(i + 1) % btns.length].focus(); }
				else if (ev.key === "ArrowUp") { ev.preventDefault(); btns[(i + btns.length - 1) % btns.length].focus(); }
				else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); this.closeMenu(); }
				else if (ev.key === "Tab") this.closeMenu();
			});
			const first = $m.find("button")[0]; if (first) first.focus();
		}
		filterPanel(anchor) {
			this.closeMenu();
			this.menuFrom = anchor;
			const $m = this.$menu = $(`<div class="cv-menu cv-menu-pop cv-filterpop" role="dialog" aria-label="${e(__("Filter"))}">${rc.list.filterFormHtml(this.f, this.model)}</div>`).appendTo(document.body);
			const r = anchor.getBoundingClientRect(), mw = Math.min(320, window.innerWidth - 16);
			$m.css({ left: `${Math.max(8, Math.min(window.innerWidth - mw - 8, r.left))}px`, width: `${mw}px`, top: `${r.bottom + 4}px`, maxHeight: `${window.innerHeight - r.bottom - 16}px` });
			$m.on("submit", "form", (ev) => {
				ev.preventDefault();
				this.f.extra = rc.list.readFilterForm(ev.currentTarget);
				this.closeMenu(); this.renderRail(); this.loadList();
			});
			$m.on("click", '[data-act="filter-clear"]', () => { this.f.extra = {}; this.closeMenu(); this.loadList(); });
			$m.on("keydown", (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); this.closeMenu(); } });
			const first = $m.find("input")[0]; if (first) first.focus();
		}
		saveView() {
			const dlg = new frappe.ui.Dialog({
				title: __("Save as folder"),
				fields: [{ fieldtype: "Data", fieldname: "title", label: __("Folder name"), reqd: 1 },
					...(this.perm.manager ? [{ fieldtype: "Check", fieldname: "shared", label: __("Show it to everyone on the team") }] : [])],
				primary_action_label: __("Save"),
				primary_action: (v) => {
					dlg.hide();
					rc.api.call("saveSavedView", { title: v.title, filters: this.query().filters, shared: v.shared ? 1 : 0 }).then(() => {
						this.toast(__("Saved"), "ok");
						rc.api.call("listSavedViews").then((d) => { this.model.views = rc.arr(d, "rows", "views", "items"); this.renderRail(); }, () => {});
					}, (err) => this.fail(err));
				},
			});
			dlg.set_secondary_action(() => dlg.hide()); dlg.set_secondary_action_label(__("Cancel"));
			dlg.show();
		}
		// A stored "hidden" choice can never leave a pane stuck: this puts every pane back and forgets the choice.
		resetLayout() {
			this.ui.listHidden = false; this.ui.detailsHidden = false; this.ui.railFolded = false;
			this.savePrefs(); this.applyLayout(); this.setPane(this.pane === "details" ? "thread" : this.pane);
			this.toast(__("The screen layout was reset."), "ok");
		}
		shortcuts() {
			const dlg = new frappe.ui.Dialog({
				title: __("Keyboard shortcuts"),
				fields: [{ fieldtype: "HTML", fieldname: "h", options: `<table class="cv-keys"><tbody>${rc.SHORTCUTS().map((s) => `<tr><th scope="row"><kbd>${e(s.keys)}</kbd></th><td>${e(s.label)}</td></tr>`).join("")}</tbody></table>` }],
				primary_action_label: __("Reset layout"),
				primary_action: () => { dlg.hide(); this.resetLayout(); },
			});
			dlg.set_secondary_action(() => dlg.hide()); dlg.set_secondary_action_label(__("Cancel"));
			dlg.show();
		}

		// ---- keyboard --------------------------------------------------------------------------------------------------
		onKey(ev) {
			if (ev.defaultPrevented) return;
			const route = window.frappe && frappe.get_route && frappe.get_route()[0];
			if (route && route !== "sales-inbox") return;
			if (ev.key === "Escape") {
				if (this.$menu) return this.closeMenu();
				if (this.pane !== "list" && window.matchMedia && matchMedia("(max-width: 767px)").matches) return this.setPane(this.pane === "details" ? "thread" : "list");
				return;
			}
			const t = ev.target, tag = t && t.tagName;
			if (ev.ctrlKey || ev.metaKey || ev.altKey || tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (t && t.isContentEditable)) return;
			if (document.querySelector(".modal.show")) return;
			const k = ev.key;
			if (k === "j") { ev.preventDefault(); this.step(1); }
			else if (k === "k") { ev.preventDefault(); this.step(-1); }
			else if (k === "r" && this.current && this.canReply) { ev.preventDefault(); this.composer.focus("reply"); }
			else if (k === "n" && this.current && this.canReply) { ev.preventDefault(); this.composer.focus("note"); }
			else if (k === "e" && this.current && this.perm.assign) { ev.preventDefault(); this.setStatus(this.conv && this.conv.status === "Resolved" ? "Open" : "Resolved"); }
			else if (k === "z" && this.current && this.perm.assign) { ev.preventDefault(); this.snoozeTomorrow(); }
			else if (k === "a" && this.current && this.perm.assign) { ev.preventDefault(); this.act("assign", frappe.session.user); }
			else if (k === "/") { ev.preventDefault(); const s = this.q("rail").find('[data-role="search"]')[0]; if (s) { this.setPane("list"); s.focus(); } }
			else if (k === "m") { this.ui.railFolded = !this.ui.railFolded; this.savePrefs(); this.applyLayout(); }
			else if (k === "[") { this.ui.listHidden = !this.ui.listHidden; this.savePrefs(); this.applyLayout(); }
			else if (k === "]") { this.ui.detailsHidden = !this.ui.detailsHidden; this.savePrefs(); this.applyLayout(); }
			else if (k === "?") { ev.preventDefault(); this.shortcuts(); }
		}
	}

	rc.ConvApp = ConvApp;
	rc.phoneBox = phoneBox;
	if (typeof module === "object" && module.exports) module.exports = ConvApp;
})();
