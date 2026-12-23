/* The Brand screen: colours, tone, logo, the AI services you allow and a monthly budget.
 *
 * Everyone can read it; only admins and managers can save. The logo is chosen from your own approved pictures: the
 * server finds the file in your Google Drive, so no file address is ever typed or shown here.
 */
(function () {
	"use strict";
	if (!window.frappe || !window.rsa_media) return;

	const M = window.rsa_media;
	const e = M.e;
	const API = "reckon_sales_agent.api_v1_media.";
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);
	const POSITIONS = [
		["bottom_right", __("Bottom right")], ["bottom_left", __("Bottom left")], ["top_right", __("Top right")],
		["top_left", __("Top left")], ["centre", __("Centre")],
	];

	function field(label, inner, help) {
		return `<label class="rsa-brand-field"><span>${e(label)}</span>${inner}${help ? `<small class="rsa-media-muted">${e(help)}</small>` : ""}</label>`;
	}

	// One colour: the browser's own colour chooser plus a remove button.
	function colourPick(value, dis) {
		const v = /^#[0-9a-fA-F]{6}$/.test(value || "") ? value : "#1a73e8";
		return `<span class="rsa-brand-colour"><input type="color" data-colour value="${e(v)}" ${dis} aria-label="${e(__("Brand colour"))}">${
			dis ? "" : `<button type="button" class="btn btn-xs btn-link" data-act="drop-colour" aria-label="${e(__("Remove this colour"))}">×</button>`}</span>`;
	}

	// Quick choices for the tone of voice; they fill the box and the person can still type their own.
	const TONES = [__("Friendly"), __("Professional"), __("Bold"), __("Playful"), __("Calm")];

	const LOGO_URL = "/api/method/" + API + "get_brand_logo";

	// The logo part of the screen is drawn on its own, so choosing a logo does not lose what is typed elsewhere.
	function logoBox(b) {
		const edit = !!b.can_edit;
		return `${b.logo_set
			? `<div><img class="rsa-brand-logo" alt="${e(__("Your logo"))}" src="${e(LOGO_URL + "?t=" + Date.now())}"></div><p class="rsa-media-muted">${e(__("A logo is set."))}</p>`
			: `<p class="rsa-media-muted">${e(__("No logo is set yet."))}</p>`}
			${edit ? `<div class="rsa-media-actions">
				${b.business_logo_available ? `<button type="button" class="btn btn-default" data-act="business-logo">${e(__("Use our business logo"))}</button>` : ""}
				<label class="btn btn-default rsa-brand-upload">${e(__("Upload a logo"))}<input type="file" data-logo-file accept="image/png,image/jpeg,image/webp" hidden></label>
			</div>
			<small class="rsa-media-muted">${e(__("A picture file up to 5 MB. It is saved in your Google Drive. A PNG with a clear background looks best."))}</small>` : ""}`;
	}

	function bindLogo($el) {
		const redraw = (b) => {
			$el.find("[data-logo-box]").html(logoBox(b));
			bindLogo($el);
			frappe.show_alert({ message: __("Logo saved."), indicator: "green" });
		};
		$el.find("[data-act=business-logo]").on("click", () => call("use_business_logo", {}, "POST").then(redraw));
		$el.find("[data-logo-file]").on("change", (ev) => {
			const file = ev.currentTarget.files[0];
			ev.currentTarget.value = "";
			if (!file) return;
			if (file.size > 5 * 1024 * 1024) return frappe.msgprint(__("The logo file is larger than 5 MB."));
			const reader = new FileReader();
			reader.onload = () => call("upload_brand_logo", { logo: reader.result }, "POST").then(redraw);
			reader.readAsDataURL(file);
		});
	}

	function mount($el) {
		$el.html(`<div class="rsa-media-empty">${e(__("Loading…"))}</div>`);
		return Promise.all([call("get_brand_profile"), call("list_assets", { approval_status: "approved", limit: 24 })]).then(([b, assets]) => {
			const edit = !!b.can_edit;
			const dis = edit ? "" : "disabled";
			const pics = (assets || []).filter((a) => a.asset_type === "image");
			$el.html(`<div class="rsa-media-sec rsa-brand">
				<h3>${e(__("Your brand"))}</h3>
				<p class="rsa-media-muted">${e(__("Every picture and video is made to follow these rules. You approve each one before it is used."))}</p>
				${edit ? "" : `<div class="rsa-media-note">${e(__("Ask a Sales Agent admin or manager to change these."))}</div>`}
				<div class="rsa-media-row">
					${field(__("Brand name"), `<input class="form-control" data-b="brand_name" maxlength="140" ${dis} value="${e(b.brand_name)}">`)}
					${field(__("How should it sound?"), `<input class="form-control" data-b="tone" maxlength="300" ${dis} value="${e(b.tone)}" placeholder="${e(__("For example: warm, simple, family friendly"))}">`)}
					${edit ? `<div class="rsa-brand-tones" role="group" aria-label="${e(__("Quick choices"))}">${TONES.map((t) => `<button type="button" class="btn btn-xs btn-default" data-tone="${e(t)}">${e(t)}</button>`).join(" ")}</div>` : ""}
				</div>
				<div class="rsa-media-row">
					<div class="rsa-brand-field"><span>${e(__("Brand colours"))}</span>
						<div class="rsa-brand-swatches" data-colours>${(b.colours.length ? b.colours : []).map((c) => colourPick(c, dis)).join("")}</div>
						${edit ? `<button type="button" class="btn btn-xs btn-default" data-act="add-colour">${e(__("Add a colour"))}</button>` : ""}
						<small class="rsa-media-muted">${e(__("Click a colour to change it. Up to 8."))}</small></div>
				</div>
				<div class="rsa-media-row">
					${field(__("Always do"), `<textarea class="form-control" data-b="do_rules" rows="3" ${dis}>${e(b.do_rules.join("\n"))}</textarea>`, __("One rule per line."))}
					${field(__("Never do"), `<textarea class="form-control" data-b="dont_rules" rows="3" ${dis}>${e(b.dont_rules.join("\n"))}</textarea>`, __("One rule per line."))}
					${field(__("Never claim"), `<textarea class="form-control" data-b="banned_claims" rows="3" ${dis}>${e(b.banned_claims.join("\n"))}</textarea>`, __("Words or promises that must never appear, one per line."))}
				</div>
				<h4>${e(__("Logo"))}</h4>
				<div data-logo-box>${logoBox(b)}</div>
				${pics.length && edit ? `<p class="rsa-media-muted">${e(__("Or choose one of your approved pictures and press Save."))}</p>` : ""}
				${pics.length && edit ? `<div class="rsa-media-refgrid" role="radiogroup" aria-label="${e(__("Choose your logo"))}">${pics.map((a) => `<label class="rsa-media-ref" title="${e(a.filename)}">
					<input type="radio" name="rsa-logo" data-logo="${e(a.name)}"><img alt="${e(a.filename)}" loading="lazy" src="${e(M.fileUrl(a.name))}"></label>`).join("")}</div>` : ""}
				<div class="rsa-media-row">
					${field(__("Logo position"), `<select class="form-control" data-b="logo_position" ${dis}>${POSITIONS.map(([v, l]) => `<option value="${e(v)}" ${v === b.logo_position ? "selected" : ""}>${e(l)}</option>`).join("")}</select>`)}
					${field(__("Logo width (percent of the picture)"), `<input class="form-control" type="number" min="5" max="50" step="1" data-b="logo_scale_pct" ${dis} value="${e(b.logo_scale_pct)}">`)}
					${field(__("Space around the logo (percent)"), `<input class="form-control" type="number" min="0" max="20" step="1" data-b="logo_margin_pct" ${dis} value="${e(b.logo_margin_pct)}">`)}
				</div>
				<label class="rsa-video-check"><span><input type="checkbox" data-b="logo_required" ${dis} ${b.logo_required ? "checked" : ""}> ${e(__("The logo must be on every picture"))}</span></label>
				${edit && b.logo_set ? `<label class="rsa-video-check"><span><input type="checkbox" data-b="clear_logo"> ${e(__("Remove the current logo"))}</span></label>` : ""}
				<h4>${e(__("Limits"))}</h4>
				${b.services_warning ? `<div class="alert alert-warning" role="alert">${e(__(b.services_warning))}</div>` : ""}
				${b.provider_choices.length ? `<div class="rsa-media-muted">${e(__("AI services you allow (leave all unticked to allow every service we offer)"))}</div>
					<div class="rsa-brand-services">${b.provider_choices.map((c) => `<label class="rsa-video-check"><span><input type="checkbox" data-service="${e(c.key)}" ${dis} ${b.allowed_providers.includes(c.key) ? "checked" : ""}> ${e(c.label)}</span></label>`).join("")}</div>` : ""}
				<div class="rsa-media-row">
					${field(__("Most you want to spend each month (USD)"), `<input class="form-control" type="number" min="0" step="0.01" data-b="monthly_media_budget" ${dis} value="${b.monthly_media_budget || ""}">`, __("Leave empty to use the standard limit."))}
				</div>
				<label class="rsa-video-check"><span><input type="checkbox" data-b="allow_cross_retention" ${dis} ${b.allow_cross_retention ? "checked" : ""}> ${e(__("Allow a backup service that follows different data rules"))}</span></label>
				${edit ? `<div class="rsa-media-actions"><button class="btn btn-primary" data-act="save-brand">${e(__("Save"))}</button></div>` : ""}
			</div>`);
			bindLogo($el);
			$el.off("click.rsabrand").on("click.rsabrand", "[data-act=save-brand]", () => save($el))
				.on("click.rsabrand", "[data-act=add-colour]", () => {
					const $h = $el.find("[data-colours]");
					if ($h.find("[data-colour]").length < 8) $h.append(colourPick("#1a73e8", ""));
				})
				.on("click.rsabrand", "[data-act=drop-colour]", (ev) => $(ev.currentTarget).closest(".rsa-brand-colour").remove())
				.on("click.rsabrand", "[data-tone]", (ev) => $el.find("[data-b=tone]").val(ev.currentTarget.dataset.tone));
		});
	}

	function save($el) {
		const get = (k) => ($el.find(`[data-b=${k}]`).val() || "").toString();
		const on = (k) => ($el.find(`[data-b=${k}]`).is(":checked") ? 1 : 0);
		const logo = $el.find("[data-logo]:checked").data("logo") || "";
		const services = $el.find("[data-service]:checked").map((_, el) => el.dataset.service).get();
		const $b = $el.find("[data-act=save-brand]").prop("disabled", true);
		call("save_brand_profile", {
			brand_name: get("brand_name"), tone: get("tone"), colours: JSON.stringify($el.find("[data-colour]").map((_, el) => el.value).get()),
			do_rules: JSON.stringify(get("do_rules").split("\n")), dont_rules: JSON.stringify(get("dont_rules").split("\n")),
			banned_claims: JSON.stringify(get("banned_claims").split("\n")), logo_required: on("logo_required"),
			logo_asset: logo, clear_logo: on("clear_logo"), logo_position: get("logo_position"),
			logo_scale_pct: get("logo_scale_pct"), logo_margin_pct: get("logo_margin_pct"),
			monthly_media_budget: get("monthly_media_budget"), allowed_providers: JSON.stringify(services),
			allow_cross_retention: on("allow_cross_retention"),
		}, "POST").then(() => {
			frappe.show_alert({ message: __("Saved."), indicator: "green" });
			mount($el);
		}).catch(() => $b.prop("disabled", false));
	}

	window.rsa_brand = { API, mount };
})();
