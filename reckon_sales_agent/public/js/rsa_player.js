/* The player: shows or plays what a job made, right on its page.
 *
 * Pictures and carousel slides (with next and previous), videos and audio in a player (play, pause, seek, full screen),
 * and documents with an Open link. Every file is asked from the server by name; the server checks the person's own
 * business and permission and streams the bytes. No Google Drive address or token ever reaches this page.
 */
(function () {
	"use strict";
	if (!window.frappe || window.rsa_player) return;
	if (frappe.require) frappe.require("/assets/reckon_sales_agent/css/rsa_player.css");

	const API = "reckon_sales_agent.api_v1_media.";
	const METHOD = API + "get_playback";
	const FILE = API + "asset_file";
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const url = (asset, download) => "/api/method/" + FILE + "?asset=" + encodeURIComponent(asset) + (download ? "&download=1" : "");

	function load(args) {
		return frappe.call({ method: METHOD, type: "GET", args: args, freeze: false }).then((r) => r.message);
	}

	function media(item) {
		const src = e(url(item.asset));
		const name = e(item.filename || __("Generated file"));
		if (!item.inline && item.kind !== "document") return `<div class="rsa-player-note">${e(item.message || __("This file cannot be shown here. Use Download."))}</div>`;
		if (item.state !== "ready") return `<div class="rsa-player-note">${e(item.message)}</div>`;
		if (item.kind === "video") return `<video class="rsa-player-video" controls playsinline preload="metadata" aria-label="${e(__("Your video"))}" src="${src}"></video>`;
		if (item.kind === "audio") return `<audio class="rsa-player-audio" controls preload="metadata" aria-label="${e(__("Your audio"))}" src="${src}"></audio>`;
		if (item.kind === "document") return `<div class="rsa-player-doc"><b>${name}</b><div><a class="btn btn-sm btn-default" target="_blank" rel="noopener noreferrer" href="${src}">${e(__("Open"))}</a></div></div>`;
		return `<img class="rsa-player-img" alt="${name}" src="${src}" data-name="${name}">`;
	}

	// One item at a time with next and previous when there is more than one (a carousel).
	function render(data) {
		const items = (data && data.items) || [];
		if (!items.length) return `<div class="rsa-player-note">${e((data && data.message) || __("There is nothing to show yet."))}</div>`;
		const many = items.length > 1;
		return `<div class="rsa-player" data-count="${items.length}" data-index="0">
			<div class="rsa-player-stage">${items.map((it, i) => `<div class="rsa-player-item" data-i="${i}"${i ? " hidden" : ""}>${media(it)}</div>`).join("")}</div>
			<div class="rsa-player-bar">
				${many ? `<button class="btn btn-xs btn-default" data-step="-1" aria-label="${e(__("Previous"))}">‹ ${e(__("Previous"))}</button>
					<span class="rsa-player-pos">${e(__("{0} of {1}", [1, items.length]))}</span>
					<button class="btn btn-xs btn-default" data-step="1" aria-label="${e(__("Next"))}">${e(__("Next"))} ›</button>` : ""}
				<span class="rsa-player-grow"></span>
				${items.map((it, i) => it.can_download ? `<a class="btn btn-xs btn-default rsa-player-dl" data-i="${i}"${i ? " hidden" : ""} href="${e(url(it.asset, true))}">${e(__("Download"))}</a>` : "").join("")}
			</div></div>`;
	}

	function wire($root, data) {
		const items = (data && data.items) || [];
		$root.find("img.rsa-player-img").on("error", (ev) => brokenNote(ev.currentTarget, ev.currentTarget.dataset.name));
		$root.find("[data-step]").on("click", (ev) => {
			const box = $root.find(".rsa-player");
			const at = (Number(box.attr("data-index")) + Number(ev.currentTarget.dataset.step) + items.length) % items.length;
			box.attr("data-index", at);
			box.find("video, audio").each((_i, m) => m.pause());      // never two things playing at once
			box.find(".rsa-player-item, .rsa-player-dl").each((_i, el) => { el.hidden = Number(el.dataset.i) !== at; });
			box.find(".rsa-player-pos").text(__("{0} of {1}", [at + 1, items.length]));
		});
	}

	function mount($el, args) {
		$el.html(`<div class="rsa-player-note">${e(__("Loading…"))}</div>`);
		return load(args).then((data) => { $el.html(`<div class="rsa-player-wrap">${render(data)}</div>`); wire($el, data); },
			() => $el.html(`<div class="rsa-player-note">${e(__("The file could not be loaded."))}</div>`));
	}

	function show(args, title) {
		const d = new frappe.ui.Dialog({ title: title || __("Play"), size: "large", fields: [{ fieldtype: "HTML", fieldname: "box" }] });
		d.onhide = () => d.$wrapper.find("video, audio").each((_i, m) => m.pause());
		d.show();
		return mount(d.fields_dict.box.$wrapper, args);
	}

	// On a form the player sits at the top, above the fields, and is read again on every refresh. The form scripts call
	// this (rsa_run_log.js is the one Frappe loads for these forms), so it works on the very first refresh too.
	function onForm(frm, type, byJob) {
		const $wrap = $(frm.layout.wrapper);
		$wrap.find(".rsa-player-host").remove();
		if (frm.is_new()) return;
		const args = byJob ? { job_id: frm.doc.name, job_type: type } : { asset: frm.doc.name };
		const $host = $('<div class="rsa-player-host"></div>').prependTo($wrap);
		return mount($host, args);
	}

	// A picture that cannot be loaded shows a plain note instead of a broken-image icon (never a Drive address).
	function brokenNote(img, name) {
		const note = document.createElement("div");
		note.className = "rsa-player-note rsa-picture-missing";
		note.textContent = __("Picture cannot be shown") + (name ? ": " + name : "");
		if (img.parentNode) img.parentNode.replaceChild(note, img);
	}

	window.rsa_player = { render, load, mount, show, url, onForm, brokenNote };
})();
