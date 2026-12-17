/* Shared building blocks for the Sales Agent screens: plain words, colour badges, empty states, step lists, money.
 *
 * Nothing here holds a business identifier or a key. Reads go out as GET, writes as POST (frappe.xcall always posts,
 * so it is never used for a read).
 */
(function () {
	"use strict";
	if (!window.frappe) return;

	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const call = (method, args, type) =>
		frappe.call({ method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	// tone is one of ok, warn, bad, muted, info; the colour comes from the stylesheet, the word always says it too.
	const badge = (label, tone) => `<span class="rsa-ui-badge ${e(tone || "muted")}">${e(label)}</span>`;

	// An empty screen says what to do next, with one clear button.
	function empty(text, actionLabel, actionAttr) {
		return `<div class="rsa-ui-empty" role="status"><p>${e(text)}</p>${
			actionLabel ? `<button class="btn btn-primary btn-sm" ${actionAttr || ""}>${e(actionLabel)}</button>` : ""}</div>`;
	}

	// A numbered list of steps with a plain state each (done, now, next, stopped).
	function steps(rows) {
		return `<ol class="rsa-ui-steps">${(rows || []).map((r, i) => `<li class="${e(r.state || "next")}">
			<span class="rsa-ui-dot" aria-hidden="true">${i + 1}</span>
			<div><b>${e(r.label)}</b>${r.state_label ? ` ${badge(r.state_label, r.tone)}` : ""}
			${r.note ? `<div class="rsa-ui-muted">${e(r.note)}</div>` : ""}</div></li>`).join("")}</ol>`;
	}

	// Plain money. The currency code is shown, never guessed.
	const money = (amount, currency) => (currency || "USD") + " " + Number(amount || 0).toFixed(2);

	// Asks before anything that spends money or posts. Calls done() only on a clear yes.
	// The button names the action ("Delete", not "Yes"), and there is always a Cancel.
	function confirm(title, message, actionLabel, done, onCancel) {
		let chosen = false;
		const d = new frappe.ui.Dialog({
			title,
			fields: [{ fieldtype: "HTML", fieldname: "m", options: `<p>${e(message)}</p>` }],
			primary_action_label: actionLabel,
			primary_action: () => { chosen = true; d.hide(); done(); },
			secondary_action_label: __("Cancel"),
			secondary_action: () => d.hide(),
		});
		d.onhide = () => { if (!chosen && onCancel) onCancel(); };
		d.show();
	}

	// Moves keyboard focus to a heading after a screen change so a screen reader announces it.
	function focusHeading($root) {
		const $h = $root.find("[data-focus]").first();
		if ($h.length) { $h.attr("tabindex", "-1"); $h[0].focus({ preventScroll: true }); }
	}

	window.rsa_ui = { e, call, badge, empty, steps, money, confirm, focusHeading };
})();
