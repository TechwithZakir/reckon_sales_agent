/* Conversations: keeps the screen fresh.
 *
 * A live event from the server is only a hint ("something changed in conversation X"); the screen then asks the server
 * again through the normal permission-checked calls. When live updates do not arrive (blocked network, a sleeping
 * socket) it checks for changes every 30 seconds. Even while live it does a slow check every two minutes.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const POLL_MS = 30000;
	const SLOW_MS = 120000;
	const SETTLE_MS = 400;

	class Live {
		// onChange(ids[]) is called with the conversation ids that changed (empty list = "something, refresh").
		constructor(onChange, onState) {
			this.onChange = onChange;
			this.onState = onState || (() => {});
			this.cursor = "";
			this.pending = new Set();
			this.any = false;
			this.state = { live: false, ok: true };
			this.hint = (data) => {
				if (data && data.conversation) this.pending.add(String(data.conversation)); else this.any = true;
				this.settle();
			};
			this.settle = rc.debounce(() => this.flush(), SETTLE_MS);
		}

		socketUp() {
			return !!(window.frappe && frappe.realtime && frappe.realtime.socket && frappe.realtime.socket.connected);
		}

		start() {
			this.stop();
			if (window.frappe && frappe.realtime && frappe.realtime.on) frappe.realtime.on(rc.EVENT, this.hint);
			this.report();
			this.poll(true);
			this.timer = setInterval(() => { if (!document.hidden) this.tick(); }, POLL_MS);
			this.vis = () => { if (!document.hidden) this.poll(); };
			document.addEventListener("visibilitychange", this.vis);
		}

		stop() {
			if (window.frappe && frappe.realtime && frappe.realtime.off) frappe.realtime.off(rc.EVENT, this.hint);
			clearInterval(this.timer);
			if (this.vis) document.removeEventListener("visibilitychange", this.vis);
			this.vis = null;
		}

		report() {
			const next = { live: this.socketUp(), ok: this.ok !== false };
			const shown = this.shown || { live: false, ok: true };
			this.state = next;
			if (next.live !== shown.live || next.ok !== shown.ok || !this.shown) { this.shown = next; this.onState(next); }
		}

		// Every 30 s; while the socket is up only every fourth time.
		tick() {
			this.n = (this.n || 0) + 1;
			this.report();
			if (!this.socketUp() || this.n % (SLOW_MS / POLL_MS) === 0) this.poll();
		}

		flush() {
			const ids = Array.from(this.pending);
			this.pending.clear();
			this.any = false;
			this.onChange(ids);
		}

		poll(first) {
			// An expired session answers every call with 403, and Desk shows its own "Not permitted" box for each one:
			// stop asking once we know we are signed out.
			if (window.frappe && frappe.session && frappe.session.user === "Guest") { this.ok = false; this.report(); return Promise.resolve(); }
			return rc.api.call("listChanges", { since: this.cursor }).then((d) => {
				this.ok = true;
				const events = rc.arr(d, "events", "changes");
				if (d && d.cursor != null) this.cursor = String(d.cursor);
				else if (d && d.next != null) this.cursor = String(d.next);
				this.report();
				if (!first && events.length) {
					for (const ev of events) if (ev && ev.conversation) this.pending.add(String(ev.conversation));
					this.flush();
				}
			}, () => { this.ok = false; this.report(); });
		}
	}

	rc.Live = Live;
	rc.live_constants = { POLL_MS, SLOW_MS };
	if (typeof module === "object" && module.exports) module.exports = Live;
})();
