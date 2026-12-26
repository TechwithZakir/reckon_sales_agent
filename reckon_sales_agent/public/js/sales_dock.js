// Conversation alerts: no floating button on Desk pages. When leads are waiting for a reply, or a lead writes in,
// a Desk alert says so, and a click on it opens the Inbox (/desk/sales-agent/sales-inbox).
// Loaded once per Desk session (app_include_js). It uses the same conversation API as the Inbox and updates live over
// the same realtime event. The sound and per-chat mute settings are shared with the Inbox.
(() => {
	const API = "reckon_sales_agent.api_conversations.";
	const EVENT = "rsa_inbox";
	const INBOX_URL = "/desk/sales-agent/sales-inbox";
	const SUMMARY_KEY = "rsa_waiting_alerted";  // per browser tab: the waiting count we last told the person about
	const state = { rows: [], count: 0, ready: false, primed: false };
	const seen = {};  // prospect -> the last message time we have already announced
	const SOUND_KEY = "rsa_sound";
	const sound_on = () => { try { return localStorage.getItem(SOUND_KEY) !== "off"; } catch (err) { return true; } };
	const MUTED_KEY = "rsa_muted";
	const muted = (prospect) => { try { return !!JSON.parse(localStorage.getItem(MUTED_KEY) || "{}")[prospect]; } catch (err) { return false; } };
	const ring = () => { try { frappe.utils.play_sound("notification"); } catch (err) { /* no audio here */ } };
	const session = {
		get() { try { return Number(sessionStorage.getItem(SUMMARY_KEY) || 0); } catch (err) { return 0; } },
		set(value) { try { sessionStorage.setItem(SUMMARY_KEY, String(value)); } catch (err) { /* private browsing */ } },
	};
	// The script loads on every Desk page, also for people without Sales Agent: that refusal must stay silent, not pop up "Not permitted".
	const quiet = (method, args) => new Promise((resolve, reject) => frappe.call({ method: API + method, args: args || {}, silent: true, callback: (r) => resolve(r.message), error: () => reject(new Error("no access")) }));
	const esc = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
	const waiting = () => state.count;  // the same number the Inbox shows as waiting
	const route_is_inbox = () => (frappe.get_route() || [])[0] === "sales-inbox";  // the Inbox is open: it shows the news itself

	function open_inbox() {
		if (frappe.router && frappe.router.push_state) frappe.router.push_state(INBOX_URL);
		else frappe.set_route("sales-inbox");
	}

	// One Desk alert; the whole alert is the link to the Inbox.
	function alert_inbox(text) {
		const message = `<a href="${INBOX_URL}" class="rsa-alert-link">${esc(text)} · <b>${esc(__("Open Inbox"))}</b></a>`;
		const $alert = frappe.show_alert({ message, indicator: "orange" }, 12);
		if ($alert && $alert.on) {
			$alert.css("cursor", "pointer").on("click", (ev) => {
				ev.preventDefault();
				$alert.remove();
				open_inbox();
			});
		}
	}

	// Once per tab, and again only when more leads are waiting than we last said.
	function summarize() {
		const count = waiting();
		if (!count) { session.set(0); return; }
		if (route_is_inbox() || count <= session.get()) return;
		session.set(count);
		alert_inbox(count === 1 ? __("1 conversation is waiting for your reply") : __("{0} conversations are waiting for your reply", [count]));
	}

	// A new incoming message: a lead that needs a reply and has a newer message than we announced before.
	// The first load only records what is already there, so opening a page never rings or pops up per message.
	function announce(rows) {
		const fresh = rows.filter((r) => r.needs_reply && !muted(r.prospect) && (!(r.prospect in seen) || String(r.last) > String(seen[r.prospect])));
		rows.forEach((r) => { seen[r.prospect] = r.last; });
		if (state.primed && fresh.length && sound_on()) ring();
		if (state.primed && fresh.length && !route_is_inbox()) {
			const name = fresh[0].business || fresh[0].prospect;
			alert_inbox(fresh.length === 1 ? __("New message from {0}", [name]) : __("{0} new messages from leads", [fresh.length]));
			session.set(Math.max(session.get(), waiting()));  // this alert already says it: no second summary
		}
		state.primed = true;
	}

	// The waiting count, in the same place people look for it: beside Inbox in the sidebar (styled like Notification's
	// count) and on an Inbox button in Aura's tools dock, when Aura is installed. Frappe redraws the sidebar on page
	// changes, so this runs again after each one.
	const STYLE = `
		.rsa-inbox-btn { position: relative; }
		.rsa-inbox-btn .rsa-inbox-badge { position: absolute; top: -4px; right: -4px; min-width: 16px; height: 16px; padding: 0 4px;
			border-radius: 999px; background: #e03e3e; color: #fff; font-size: 10px; font-weight: 600; line-height: 16px; text-align: center; }
		.rsa-inbox-btn .rsa-inbox-badge[hidden], .rsa-inbox-tab .rsa-inbox-badge[hidden] { display: none; }
		.aura-tabbar .rsa-inbox-tab { position: relative; }
		.aura-tabbar .rsa-inbox-tab .rsa-inbox-badge { position: absolute; top: 0; left: calc(50% + 4px); min-width: 16px; height: 16px; padding: 0 4px;
			border-radius: 999px; background: #e03e3e; color: #fff; font-size: 10px; font-weight: 600; line-height: 16px; text-align: center; }
	`;
	const TAB_ICON = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.8 7L4 20l1.1-4.6A8 8 0 1 1 21 12z"/></svg>';
	const CHAT_ICON = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.8 7L4 20l1.1-4.6A8 8 0 1 1 21 12z"/></svg>';

	function ensure_style() {
		if (document.getElementById("rsa-inbox-style-2")) return;
		const style = document.createElement("style");
		style.id = "rsa-inbox-style-2";
		style.textContent = STYLE;
		document.head.appendChild(style);
	}

	function count_label(count) {
		return count === 1 ? __("1 conversation waiting for your reply") : __("{0} conversations waiting for your reply", [count]);
	}

	function sidebar_count(count) {
		document.querySelectorAll('.body-sidebar a.item-anchor[href$="/sales-inbox"]').forEach((a) => {
			let suffix = a.querySelector(".rsa-inbox-suffix");
			if (!count) { if (suffix) suffix.remove(); return; }
			if (!suffix) {
				suffix = document.createElement("span");
				suffix.className = "sidebar-item-suffix rsa-inbox-suffix";
				suffix.innerHTML = '<span class="notification-count" aria-live="polite"></span>';
				a.insertBefore(suffix, a.querySelector(".sidebar-item-control"));
			}
			const badge = suffix.firstChild;
			badge.textContent = count > 99 ? "99+" : String(count);
			badge.setAttribute("aria-label", count_label(count));
		});
	}

	function dock_count(count) {
		const tools = document.querySelector(".aura-tools");
		if (!tools) return;
		let btn = tools.querySelector(".rsa-inbox-btn");
		if (!btn) {
			ensure_style();
			btn = document.createElement("button");
			btn.type = "button";
			btn.className = "aura-icon-btn rsa-inbox-btn";
			btn.innerHTML = `${CHAT_ICON}<b class="rsa-inbox-badge" hidden></b>`;
			btn.addEventListener("click", (ev) => { ev.preventDefault(); open_inbox(); });
			tools.insertBefore(btn, tools.querySelector('[data-aura-action="mode"]'));
		}
		const badge = btn.querySelector(".rsa-inbox-badge");
		badge.hidden = !count;
		badge.textContent = count > 99 ? "99+" : String(count || "");
		const label = count ? count_label(count) : __("Inbox");
		btn.title = label;
		btn.setAttribute("aria-label", label);
	}

	// Aura's phone tab bar (Home, Search, Ask AI, Notifications, Profile): an Inbox tab with the count, before Notifications.
	function tab_count(count) {
		const nav = document.querySelector(".aura-tabbar");
		if (!nav) return;
		let tab = nav.querySelector(".rsa-inbox-tab");
		if (!tab) {
			ensure_style();
			tab = document.createElement("button");
			tab.type = "button";
			tab.className = "rsa-inbox-tab";
			tab.innerHTML = `${TAB_ICON}<span>${esc(__("Inbox"))}</span><b class="rsa-inbox-badge" hidden></b>`;
			tab.addEventListener("click", (ev) => { ev.preventDefault(); open_inbox(); });
			nav.insertBefore(tab, nav.querySelector('[data-aura-tab="notifications"]'));
		}
		const badge = tab.querySelector(".rsa-inbox-badge");
		badge.hidden = !count;
		badge.textContent = count > 99 ? "99+" : String(count || "");
		tab.setAttribute("aria-label", count ? count_label(count) : __("Inbox"));
		tab.classList.toggle("on", route_is_inbox());
	}

	function show_counts() {
		if (!state.ready) return;
		const count = waiting();
		sidebar_count(count);
		dock_count(count);
		tab_count(count);
	}

	function load_rows() {
		return Promise.all([quiet("threads"), quiet("waiting_count")]).then(([rows, count]) => {
			state.rows = rows || [];
			state.count = Number(count) || 0;
			announce(state.rows);
			summarize();
			show_counts();
		});
	}

	function on_realtime() {
		if (state.ready) load_rows();
	}

	function start() {
		if (state.ready || !frappe.session || frappe.session.user === "Guest") return;
		// An older version drew a floating chat; take away anything it left behind.
		try { localStorage.removeItem("rsa_dock"); } catch (err) { /* private browsing */ }
		const old = document.getElementById("rsa-dock");
		if (old) old.remove();
		quiet("dock_access").then((ok) => (ok ? Promise.resolve() : Promise.reject(new Error("no access")))).then(() => {
			state.ready = true;
			return load_rows();
		}).catch(() => { state.ready = false; });  // no access to conversations for this user: stay silent
		// Live: the server sends EVENT the moment a conversation changes (a lead writes in, someone replies or resolves).
		// The count also catches up when the tab comes back into view or the live connection reconnects, and a slow
		// poll covers a dropped connection.
		const refresh = frappe.utils.debounce(on_realtime, 300);
		frappe.realtime.on(EVENT, refresh);
		try { frappe.realtime.socket && frappe.realtime.socket.on("connect", refresh); } catch (err) { /* no socket here */ }
		document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") refresh(); });
		setInterval(() => { if (state.ready && document.visibilityState === "visible") load_rows(); }, 60000);
		const redraw = frappe.utils.debounce(show_counts, 150);
		$(document).on("page-change", redraw);
		const side = document.querySelector(".body-sidebar-container") || document.body;
		new MutationObserver(() => {
			// Only when the sidebar was redrawn without our count, never in answer to our own change.
			const a = document.querySelector('.body-sidebar a.item-anchor[href$="/sales-inbox"]');
			if (a && !a.querySelector(".rsa-inbox-suffix") && waiting()) redraw();
			const tools = document.querySelector(".aura-tools");
			if (tools && !tools.querySelector(".rsa-inbox-btn")) redraw();
		}).observe(side, { childList: true, subtree: true });
		// Aura adds its dock and tab bar straight to <body>, possibly after this script starts.
		new MutationObserver(() => {
			const tools = document.querySelector(".aura-tools"), nav = document.querySelector(".aura-tabbar");
			if ((tools && !tools.querySelector(".rsa-inbox-btn")) || (nav && !nav.querySelector(".rsa-inbox-tab"))) redraw();
		}).observe(document.body, { childList: true });
	}

	$(document).ready(() => setTimeout(start, 500));
})();
