/* Canva helpers for Media Studio and the Google Drive connection page (RSA-805).
 *
 * Plain words only. No business identifier is sent from here: the server works it out from the signed-in person.
 * Nothing in this file holds a key, a stored Canva address or the picture itself. The one Canva address the page ever
 * sees is the fresh link from get_edit_link: it is kept in a local variable, shown as a link the person clicks (opens in
 * a new tab, without access to this page), and never written to storage, the page address or any log.
 *
 * Changes made in Canva never come back by themselves. They return only when a manager chooses "Bring back from Canva",
 * and then they are added as a NEW version that waits for approval. The original picture is never replaced.
 */
(function () {
	"use strict";
	if (!window.frappe) return;

	const API = "reckon_sales_agent.api_v1_canva.";
	const SETTINGS = "/desk/drive-connection";
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const MANAGER_ROLES = ["Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser", "System Manager"];
	const canManage = () => frappe.session.user === "Administrator" || MANAGER_ROLES.some((r) => frappe.user.has_role(r));
	// GET endpoints are called with type GET; the shortcut helper would send a POST and be refused.
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	// Calls made while a page loads must never pop a message: Canva is optional, so a failure means "show nothing".
	const quiet = (method, args) =>
		frappe.call({ method: API + method, args: args || {}, type: "GET", freeze: false, silent: true }).then((r) => r.message);

	const DESIGN = {
		open: __("Open in Canva"),
		exporting: __("Coming back from Canva"),
		exported: __("Brought back"),
		failed: __("Did not work"),
		expired: __("Link ran out"),
	};
	const FORMATS = [["png", __("Picture (PNG)")], ["jpg", __("Picture (JPG)")], ["mp4", __("Video (MP4)")]];

	// What every Canva step means, said once, in the same words everywhere.
	function explainer() {
		return `<ul class="rsa-canva-points">
			<li>${e(__("You need a Canva account. Your design is saved in your own Canva."))}</li>
			<li>${e(__("Changes made in Canva come back only when you choose Bring back from Canva."))}</li>
			<li>${e(__("The original picture is never replaced. A new version is added for approval."))}</li>
			<li>${e(__("Nothing is posted without approval."))}</li>
		</ul>`;
	}

	function failHint(err) {
		const status = err && (err.status || err.statusCode);
		const text = status === 429
			? __("Canva is busy. Try again in a minute.")
			: __("That did not work. Check that Canva is connected and try again.");
		frappe.show_alert({ message: text, indicator: "orange" });
	}

	// Canva sends the person back with ?canva=connected or ?canva_error=<plain words>. Show it once, then tidy the address.
	function handleReturn() {
		const params = new URLSearchParams(window.location.search);
		const ok = params.get("canva");
		const err = params.get("canva_error");
		if (!ok && !err) return;
		if (ok === "connected") frappe.show_alert({ message: __("Canva is connected."), indicator: "green" });
		if (err) frappe.msgprint({ title: __("Canva was not connected"), message: e(err.slice(0, 200)), indicator: "red" });
		params.delete("canva");
		params.delete("canva_error");
		const rest = params.toString();
		window.history.replaceState(null, "", window.location.pathname + (rest ? "?" + rest : ""));
	}

	function isCanvaLink(url) {
		try {
			const u = new URL(url);
			return u.protocol === "https:" && /(^|\.)canva\.(com|cn)$/i.test(u.hostname);
		} catch (err) {
			return false;
		}
	}

	// A link the person clicks themselves: it opens in a new tab that cannot reach back into this page.
	function showLink(title, url) {
		if (!isCanvaLink(url)) {
			frappe.msgprint(__("Canva did not give a link to open. Try again in a minute."));
			return;
		}
		const d = new frappe.ui.Dialog({
			title,
			fields: [{
				fieldtype: "HTML",
				fieldname: "body",
				options: `<p><a class="btn btn-primary" href="${e(url)}" target="_blank" rel="noopener noreferrer">${e(__("Open in Canva"))}</a></p>
					<p class="rsa-canva-muted">${e(__("It opens in a new tab. Come back here when you are done and choose Bring back from Canva."))}</p>${explainer()}`,
			}],
		});
		d.show();
	}

	// ---------------------------------------------------------------- Edit in Canva

	function edit(asset, revision) {
		call("connection_status").then((s) => {
			if (!s || s.state !== "connected") {
				const word = s && s.needs_reconnect ? __("Canva needs to be connected again first.") : __("Connect Canva first.");
				frappe.msgprint(`${e(word)} <a href="${SETTINGS}">${e(__("Open the Canva settings"))}</a>`);
				return;
			}
			const d = new frappe.ui.Dialog({
				title: __("Edit this picture in Canva?"),
				fields: [
					{ fieldtype: "HTML", fieldname: "preview", options: `<img class="rsa-canva-preview" alt="" src="${e(fileUrl(asset))}">` },
					{ fieldtype: "HTML", fieldname: "info", options: `<p>${e(__("A copy of this approved picture is sent to your Canva as a new design."))}</p>${explainer()}` },
				],
				primary_action_label: __("Send to Canva"),
				primary_action: () => {
					d.disable_primary_action();
					call("edit_in_canva", { asset, revision }, "POST")
						.then((design) => call("get_edit_link", { design: design.name }))
						.then((link) => {
							d.hide();
							showLink(__("Your design is ready"), link.edit_url);
							document.dispatchEvent(new CustomEvent("rsa-canva-changed"));
						})
						.catch((err) => {
							d.enable_primary_action();
							failHint(err);
						});
				},
			});
			d.show();
		}).catch(failHint);
	}

	function fileUrl(asset) {
		return "/api/method/reckon_sales_agent.api_v1_media.asset_file?asset=" + encodeURIComponent(asset);
	}

	function openLink(design) {
		call("get_edit_link", { design }).then((link) => showLink(__("Open your design"), link.edit_url)).catch(failHint);
	}

	// ---------------------------------------------------------------- Bring back from Canva

	function bringBack(design, done) {
		const d = new frappe.ui.Dialog({
			title: __("Bring back from Canva"),
			fields: [
				{ fieldtype: "HTML", fieldname: "info", options: `<p>${e(__("This takes the design as it is in Canva right now and adds it here as a new version."))}</p>${explainer()}` },
				{ fieldtype: "Select", fieldname: "format", label: __("Bring it back as"), options: FORMATS.map((f) => f[0]).join("\n"), default: "png", reqd: 1 },
				{ fieldtype: "HTML", fieldname: "help", options: `<details class="rsa-canva-help"><summary>${e(__("If it does not work"))}</summary><ul>
					<li>${e(__("Canva may not be connected, or may need to be connected again."))}</li>
					<li>${e(__("A design that uses premium elements needs a Canva plan that includes them."))}</li>
					<li>${e(__("If Canva is busy, wait a minute and try again."))}</li></ul></details>` },
			],
			primary_action_label: __("Bring back"),
			primary_action: (values) => {
				d.disable_primary_action();
				call("bring_back", { design, format: values.format || "png" }, "POST")
					.then(() => {
						d.hide();
						frappe.show_alert({ message: __("Done. A new version was added and is waiting for approval."), indicator: "green" });
						if (done) done();
					})
					.catch((err) => {
						d.enable_primary_action();
						failHint(err);
					});
			},
		});
		const labels = Object.fromEntries(FORMATS);
		d.fields_dict.format.$input && d.fields_dict.format.$input.find("option").each(function () {
			this.textContent = labels[this.value] || this.value;
		});
		d.show();
	}

	// ---------------------------------------------------------------- Media Studio: buttons and designs

	function decorate($root, assets) {
		(assets || []).forEach((a) => {
			const image = String(a.mime_type || "").indexOf("image/") === 0;
			if (a.approval_status !== "approved" || !image) return;
			const $card = $root.find(`.rsa-media-card[data-asset="${window.CSS && CSS.escape ? CSS.escape(a.name) : a.name}"]`);
			const $actions = $card.find(".rsa-media-actions");
			if (!$actions.length || $actions.find("[data-canva-edit]").length) return;
			$actions.append(`<button class="btn btn-xs btn-default rsa-canva-btn" data-canva-edit="${e(a.name)}" data-revision="${e(a.revision || 1)}"
				aria-label="${e(__("Edit this picture in Canva"))}: ${e(a.filename || a.name)}">${e(__("Edit in Canva"))}</button>`);
		});
	}

	// What a design is in plain words: still open, or brought back as a new version of the picture.
	function designState(d) {
		if (d.status === "exported") {
			const n = d.exported_revision || d.result_revision;
			return n ? __("Brought back as version {0}", [n]) : __("Brought back");
		}
		return __("Open");
	}

	function designRow(d, names) {
		const manage = canManage();
		const label = (names && names[d.source_asset]) || __("Picture");
		return `<div class="rsa-canva-design" data-design="${e(d.name)}">
			<div class="grow"><b>${e(label)}</b>
				<div class="rsa-canva-muted">${e(__("From version {0}", [d.source_revision || 1]))} · ${e(designState(d))}</div></div>
			<button class="btn btn-xs btn-default" data-canva-open="${e(d.name)}" aria-label="${e(__("Open this design in Canva"))}">${e(__("Open in Canva"))}</button>
			${manage ? `<button class="btn btn-xs btn-primary" data-canva-back="${e(d.name)}" aria-label="${e(__("Bring this design back from Canva"))}">${e(__("Bring back from Canva"))}</button>` : ""}
		</div>`;
	}

	function mountDesigns($host, onChange, names) {
		const load = () => quiet("list_designs").then((rows) => {
			rows = rows || [];
			$host.html(`<div class="rsa-canva-sec"><h3>${e(__("Your Canva designs"))}</h3>
				${rows.length ? rows.map((d) => designRow(d, names)).join("") : `<div class="rsa-canva-muted">${e(__("No designs yet. Choose Edit in Canva on an approved picture."))}</div>`}
				${explainer()}</div>`);
		});
		$host.off("click.rsacanva")
			.on("click.rsacanva", "[data-canva-open]", (ev) => openLink(ev.currentTarget.dataset.canvaOpen))
			.on("click.rsacanva", "[data-canva-back]", (ev) => bringBack(ev.currentTarget.dataset.canvaBack, () => { load(); if (onChange) onChange(); }));
		return load().catch(() => $host.empty());
	}

	// Called by the Your pictures tab after it draws the grid: adds the buttons and the designs list.
	// When Canva is not set up on the site, nothing is added: no buttons, no designs block, no message.
	function mountPictures($body, assets, onChange) {
		return quiet("connection_status").then((s) => {
			if (!s || s.configured === false) return;
			decorate($body, assets);
			$body.off("click.rsacanvaedit").on("click.rsacanvaedit", "[data-canva-edit]", (ev) =>
				edit(ev.currentTarget.dataset.canvaEdit, Number(ev.currentTarget.dataset.revision) || 1));
			const $host = $('<div class="rsa-canva-designs"></div>').appendTo($body);
			const names = {};
			(assets || []).forEach((a) => { names[a.name] = a.filename || ''; });
			return mountDesigns($host, onChange, names);
		}).catch(() => {});
	}

	// ---------------------------------------------------------------- Canva card on the Google Drive page

	function mountCard($el) {
		const manage = canManage();
		const draw = (s) => {
			s = s || {};
			const connected = s.state === "connected";
			let body;
			if (s.configured === false) {
				body = `<div class="rsa-canva-row"><span class="rsa-canva-dot bad"></span><b>${e(__("Not set up"))}</b></div>
					<p class="rsa-canva-muted">${e(__("Canva is optional and is not set up on this site. Ask the system administrator if you want to use it."))}</p>`;
			} else if (connected) {
				body = `<div class="rsa-canva-row"><span class="rsa-canva-dot ok"></span><b>${e(__("Connected"))}</b></div>
					${s.account_label ? `<div class="rsa-canva-muted">${e(__("Canva account"))}: ${e(s.account_label)}</div>` : ""}
					${s.plan_hint ? `<div class="rsa-canva-muted">${e(s.plan_hint)}</div>` : ""}
					${manage ? `<div class="rsa-canva-actions"><button class="btn btn-default" data-canva-act="disconnect">${e(__("Disconnect Canva"))}</button></div>` : ""}`;
			} else {
				const again = s.state === "needs_reconnect";
				body = `<div class="rsa-canva-row"><span class="rsa-canva-dot bad"></span><b>${e(again ? __("Canva needs to be connected again.") : __("Canva is not connected yet."))}</b></div>
					${manage ? `<div class="rsa-canva-actions"><button class="btn btn-primary" data-canva-act="connect">${e(again ? __("Reconnect Canva") : __("Connect Canva"))}</button></div>`
						: `<p class="rsa-canva-muted">${e(__("Ask a Sales Agent admin or manager to connect it."))}</p>`}`;
			}
			$el.html(`<div class="rsa-canva-sec" role="region" aria-label="${e(__("Canva"))}"><h3>${e(__("Canva (optional)"))}</h3>
				<p class="rsa-canva-muted">${e(__("Make changes to an approved picture in Canva, then bring it back."))}</p>${body}${explainer()}</div>`);
		};
		const load = () => quiet("connection_status").then(draw).catch(() => $el.empty());
		$el.off("click.rsacanvacard").on("click.rsacanvacard", "[data-canva-act]", (ev) => {
			const act = ev.currentTarget.dataset.canvaAct;
			if (act === "connect") {
				call("start_oauth", {}, "POST").then((r) => {
					if (r && isCanvaLink(r.url)) window.location.href = r.url;
				}).catch(failHint);
			}
			if (act === "disconnect") {
				frappe.confirm(
					__("Disconnect Canva? Your designs stay in your Canva account, but you cannot edit or bring back pictures until you connect again."),
					() => call("disconnect", {}, "POST").then(draw).catch(failHint)
				);
			}
		});
		handleReturn();
		return load();
	}

	window.rsa_canva = { API, handleReturn, mountPictures, mountCard, mountDesigns, edit, bringBack, canManage };
})();
