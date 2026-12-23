// Media Studio: describe a picture, watch it being made, look at the results, approve, post, and keep your brand rules.
// Wrapped in a closure: Desk evaluates page scripts in the global scope. The ?v= number changes with every release so
// a browser never keeps an old copy of a script.
(() => {
	const V = "?v=20261223c";
	frappe.pages["media-studio"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Media Studio"), single_column: true });
		page.add_inner_button(__("Google Drive"), () => frappe.set_route("drive-connection"));
		page.add_inner_button(__("Approval Inbox"), () => frappe.set_route("approval-inbox"));
		// RSA-805 (Canva): the Canva helper and its styles load with the rest.
		// One at a time: the helpers after rsa_media.js do nothing if it has not run yet.
		frappe.require("/assets/reckon_sales_agent/js/rsa_media.js" + V + ".js", () => frappe.require(["/assets/reckon_sales_agent/js/rsa_run_log.js" + V + ".js", "/assets/reckon_sales_agent/js/rsa_player.js" + V + ".js", "/assets/reckon_sales_agent/css/rsa_player.css" + V + ".css", "/assets/reckon_sales_agent/css/rsa_run_log.css" + V + ".css", "/assets/reckon_sales_agent/js/rsa_canva.js" + V + ".js", "/assets/reckon_sales_agent/js/rsa_publish.js" + V + ".js", "/assets/reckon_sales_agent/js/rsa_brand.js" + V + ".js", "/assets/reckon_sales_agent/js/rsa_autopilot.js" + V + ".js", "/assets/reckon_sales_agent/css/rsa_canva.css" + V + ".css", "/assets/reckon_sales_agent/css/rsa_media.css" + V + ".css"], () => {
			if (window.rsa_canva) window.rsa_canva.handleReturn(); // RSA-805: ?canva=connected / ?canva_error=...
			wrapper.studio = new MediaStudio(page);
			wrapper.studio.load();
		}));
	};
	frappe.pages["media-studio"].on_page_show = (wrapper) => wrapper.studio && wrapper.studio.load();

	const STORE = "rsa_media_jobs";
	const KINDS = [["image", __("One picture")], ["carousel", __("A set of slides (carousel)")]];
	const LANGUAGES = [["English", __("English")], ["Bangla", __("Bangla")]];
	const TIERS = [["economy", __("Lowest cost")], ["standard", __("Balanced")], ["premium", __("Best quality")]];
	const SLIDES = [2, 3, 4, 5, 6, 7, 8, 9, 10];

	const M = () => window.rsa_media;
	const money = (n) => window.rsa_media.money(n);

	class MediaStudio {
		constructor(page) {
			this.page = page;
			this.tab = "make";
			this.jobs = this.readJobs();
			this.key = frappe.utils.get_random(12);
			this.refs = [];
			this.$root = $('<div class="rsa-media"></div>').appendTo(page.main);
			this.$root.on("click", "[data-tab]", (ev) => this.show(ev.currentTarget.dataset.tab));
			this.render();
		}

		// Job ids are also kept in this browser, only as a fallback when the server list is not available.
		readJobs() {
			try {
				return JSON.parse(localStorage.getItem(STORE + ":" + frappe.session.user) || "[]").slice(0, 30);
			} catch (err) {
				return [];
			}
		}
		saveJobs() {
			try {
				localStorage.setItem(STORE + ":" + frappe.session.user, JSON.stringify(this.jobs.slice(0, 30)));
			} catch (err) {
				/* private window: the list just will not survive a refresh */
			}
		}

		load() {
			this.checkDrive();
			this.refreshJobs();
			if (this.tab === "pictures") this.loadPictures();
			if (this.tab === "approve") this.loadApprovals();
			if (this.tab === "posts") window.rsa_publish.mountPosts(this.$body);
			if (this.tab === "brand") window.rsa_brand.mount(this.$body);
			if (this.tab === "autopilot") window.rsa_autopilot.mount(this.$body);
		}

		show(tab) {
			clearTimeout(this.timer);
			this.tab = tab;
			this.render();
			this.load();
		}

		checkDrive() {
			return frappe.call({ method: "reckon_sales_agent.api_v1_drive.connection_status", type: "GET" }).then((r) => r.message).then((s) => {
				this.drive = s;
				this.$root.find(".rsa-media-drive").html(this.driveNotice());
			});
		}

		driveNotice() {
			const e = M().e;
			if (!this.drive || (this.drive.state === "connected" && this.drive.root_selected)) return "";
			const text = this.drive.state === "connected" ? __("Choose where your pictures are saved in Google Drive.") : __("Connect Google Drive first. Your pictures are saved there, in your own account.");
			return `<div class="rsa-media-note warn">${e(text)} <a href="/desk/drive-connection">${e(__("Open Google Drive settings"))}</a></div>`;
		}

		render() {
			const e = M().e;
			const tabs = [["make", __("Make something")], ["jobs", __("In progress")], ["pictures", __("Your pictures")], ["posts", __("Posts")], ["brand", __("Your brand")], ["autopilot", __("Autopilot")]];
			if (M().canApprove()) tabs.push(["approve", __("Waiting for approval")]);
			this.$root.html(`
				<div class="rsa-media-drive">${this.driveNotice()}</div>
				<div class="rsa-media-tabs" role="tablist" aria-label="${e(__("Media Studio"))}">${tabs
					.map(([k, l]) => `<button class="rsa-media-tab ${k === this.tab ? "on" : ""}" role="tab" aria-selected="${k === this.tab}" data-tab="${k}">${e(l)}</button>`)
					.join("")}</div>
				<div class="rsa-media-body" aria-live="polite"></div>`);
			this.$body = this.$root.find(".rsa-media-body");
			if (this.tab === "make") this.renderForm();
			if (this.tab === "jobs") this.renderJobs();
			if (["pictures", "approve", "posts", "brand", "autopilot"].includes(this.tab)) this.$body.html(`<div class="rsa-media-empty">${e(__("Loading…"))}</div>`);
		}

		// ---------------------------------------------------------------- make something

		options(list, selected) {
			const e = M().e;
			return list.map(([v, l]) => `<option value="${e(v)}" ${v === selected ? "selected" : ""}>${e(l)}</option>`).join("");
		}

		renderForm(prefill) {
			const e = M().e;
			prefill = prefill || {};
			this.refs = prefill.refs || [];
			this.$body.html(`
				<div class="rsa-media-sec">
					<h3>${e(__("What do you want made?"))}</h3>
					<p class="rsa-media-muted">${e(__("Describe it the way you would to a designer. Nothing is posted anywhere: you approve every picture first."))}</p>
					<label>${e(__("Description"))}
						<textarea class="form-control" data-f="brief" rows="4" maxlength="4000"
							placeholder="${e(__("For example: a bright offer banner for our new cooking oil, with a family at a table"))}">${e(prefill.brief || "")}</textarea></label>
					<div class="rsa-media-row">
						<label>${e(__("What kind"))}<select class="form-control" data-f="asset_type">${this.options(KINDS, "image")}</select></label>
						<label>${e(__("Language of the text"))}<select class="form-control" data-f="language">${this.options(LANGUAGES, "English")}</select></label>
						<label>${e(__("Where will you use it?"))}<select class="form-control" data-f="preset">${M().PRESETS.map(([v, l]) => `<option value="${e(v)}">${e(l)}</option>`).join("")}</select></label>
						<label>${e(__("Shape"))}<select class="form-control" data-f="aspect_ratio">${this.options(M().SHAPES, "1:1")}</select></label>
						<label>${e(__("Quality"))}<select class="form-control" data-f="provider_tier">${this.options(TIERS, "standard")}</select></label>
					</div>
					<div class="rsa-media-row rsa-media-slidebox" hidden>
						<label>${e(__("How many slides?"))}<select class="form-control" data-f="slide_count">${SLIDES.map((n) => `<option value="${n}" ${n === 5 ? "selected" : ""}>${e(n)}</option>`).join("")}</select></label>
						<div class="rsa-media-actions"><button class="btn btn-default" data-act="slides">${e(__("See the slides first"))}</button></div>
					</div>
					<div class="rsa-media-slides" aria-live="polite"></div>
					<div class="rsa-media-row">
						<label>${e(__("Campaign (optional)"))}<div class="rsa-media-campaign"></div></label>
						<label>${e(__("Most you want to spend on this (optional)"))}
							<input class="form-control" data-f="budget_limit" type="number" min="0" step="0.01"></label>
					</div>
					<div class="rsa-media-refs"></div>
					<div class="rsa-media-cost" aria-live="polite"></div>
					<div class="rsa-media-actions">
						<button class="btn btn-default" data-act="cost">${e(__("Check the cost"))}</button>
						<button class="btn btn-primary" data-act="make">${e(__("Make it"))}</button>
					</div>
				</div>`);
			this.campaign = frappe.ui.form.make_control({
				parent: this.$body.find(".rsa-media-campaign"),
				df: { fieldtype: "Link", options: "Sales Campaign", fieldname: "campaign", placeholder: __("None") },
				render_input: true,
			});
			this.loadRefPicker();
			this.$body.find("[data-f=preset]").on("change", (ev) => {
				const hit = M().PRESETS.find((p) => p[0] === ev.currentTarget.value);
				if (hit && hit[2]) this.$body.find("[data-f=aspect_ratio]").val(hit[2]);
			});
			this.$body.find("[data-f=asset_type]").on("change", (ev) => this.$body.find(".rsa-media-slidebox").prop("hidden", ev.currentTarget.value !== "carousel"));
			this.$body.find("[data-act=cost]").on("click", () => this.cost());
			this.$body.find("[data-act=slides]").on("click", () => this.slides());
			this.$body.find("[data-act=make]").on("click", () => this.make());
		}

		// Reference pictures: only approved pictures of this business can be used as a guide.
		loadRefPicker() {
			const e = M().e;
			M().call("list_assets", { approval_status: "approved", limit: 24 }).then((rows) => {
				rows = (rows || []).filter((a) => M().isImage(a));
				this.$body.find(".rsa-media-refs").html(rows.length
					? `<div class="rsa-media-muted">${e(__("Use an approved picture as a guide (optional, up to 6)"))}</div>
						<div class="rsa-media-refgrid">${rows.map((a) => `<label class="rsa-media-ref" title="${e(a.filename)}">
							<input type="checkbox" data-ref="${e(a.name)}" ${this.refs.includes(a.name) ? "checked" : ""}><img data-rsa-img alt="${e(a.filename)}" loading="lazy" src="${e(M().fileUrl(a.name))}"></label>`).join("")}</div>`
					: `<div class="rsa-media-muted">${e(__("Once you approve a picture, you can use it here as a guide for new ones."))}</div>`);
			});
		}

		values() {
			const get = (f) => (this.$body.find(`[data-f=${f}]`).val() || "").toString().trim();
			this.refs = this.$body.find("[data-ref]:checked").map((_, el) => el.dataset.ref).get();
			return {
				brief: get("brief"), asset_type: get("asset_type"), language: get("language"), aspect_ratio: get("aspect_ratio"),
				provider_tier: get("provider_tier"), budget_limit: get("budget_limit") || null,
				campaign: (this.campaign && this.campaign.get_value()) || null, reference_asset_ids: JSON.stringify(this.refs),
			};
		}

		valid(v) {
			if (v.brief.length < 3) {
				M().fieldError(this.$body, "[data-f=brief]", __("Describe what you want in a few words first."));
				return false;
			}
			if (v.brief.length > 4000) {
				M().fieldError(this.$body, "[data-f=brief]", __("Keep the description under 4,000 characters."));
				return false;
			}
			M().fieldError(this.$body, "[data-f=brief]", "");
			if (this.refs.length > 6) {
				frappe.msgprint(__("Use at most 6 guide pictures."));
				return false;
			}
			return true;
		}

		slideCount() {
			return Number(this.$body.find("[data-f=slide_count]").val()) || 5;
		}

		// The slide list and its price, before anything is made or paid for.
		slides() {
			const v = this.values();
			if (!this.valid(v)) return;
			const e = M().e;
			const $s = this.$body.find(".rsa-media-slides").text(__("Working it out…"));
			M().call("preview_carousel", { brief: v.brief, language: v.language, aspect_ratio: v.aspect_ratio, campaign: v.campaign, provider_tier: v.provider_tier, slide_count: this.slideCount() }, "POST").then((r) => {
				$s.html(r && r.available
					? `<ol class="rsa-media-slidelist">${r.slides.map((s) => `<li><b>${e(s.title)}</b> ${e(s.body)}</li>`).join("")}</ol>
						<div><b>${e(__("Expected cost"))}:</b> ${e(money(r.estimated_cost))}</div>`
					: `<span class="rsa-media-muted">${e(__("The slides cannot be shown before you start."))}</span>`);
			}, () => $s.text(""));
		}

		costText(r) {
			const e = M().e;
			if (!r || !r.available) return `<span class="rsa-media-muted">${e((r && r.reason) || __("The cost cannot be shown before you start. You can set a spending limit above."))}</span>`;
			let html = `<b>${e(__("Expected cost"))}:</b> ${e(money(r.estimated_cost))}`;
			if (r.items && r.items.length > 1) html += ` <span class="rsa-media-muted">(${e(__("{0} pictures", [r.items.length]))})</span>`;
			if (r.remaining_budget != null) html += `<div class="rsa-media-muted">${e(__("Left in this month’s budget"))}: ${e(money(r.remaining_budget))}</div>`;
			if (r.within_budget === false) html += `<div class="rsa-media-note warn">${e(__("This is more than your budget allows. Change the quality, the number of slides or your budget on the “Your brand” tab."))}</div>`;
			return html;
		}

		cost() {
			const v = this.values();
			if (!this.valid(v)) return;
			const $c = this.$body.find(".rsa-media-cost").text(__("Working it out…"));
			M().call("estimate_cost", v, "POST").then((r) => $c.html(this.costText(r)), () => $c.text(""));
		}

		make() {
			if (this.making) return; // a second click while the cost check or the question is open does nothing
			const v = this.values();
			if (!this.valid(v)) return;
			this.making = true;
			const $make = this.$body.find("[data-act=make]").prop("disabled", true);
			const free = () => { this.making = false; $make.prop("disabled", false); };
			let started = false;
			const e = M().e;
			const carousel = v.asset_type === "carousel";
			const go = () => {
				started = true;
				const args = { ...v, idempotency_key: this.key };
				if (carousel) args.slide_count = this.slideCount();
				M().call(carousel ? "create_carousel" : "create_generation", args, "POST").then(
					(ref) => {
						this.jobs.unshift(ref.job_id);
						this.jobs = [...new Set(this.jobs)];
						this.saveJobs();
						this.key = frappe.utils.get_random(12);
						frappe.show_alert({ message: __("Started. It will appear under “In progress”."), indicator: "green" });
						this.show("jobs");
						free();
					},
					free
				);
			};
			M().call("estimate_cost", v, "POST").then(
				(r) => {
					if (r && r.available && r.within_budget === false) {
						this.$body.find(".rsa-media-cost").html(this.costText(r));
						free();
						return;
					}
					const text = r && r.available ? __("This is expected to cost about {0}. Start?", [money(r.estimated_cost)]) : __("Start making this now?");
					const dlg = frappe.confirm(e(text), go, free);
					if (dlg && dlg.$wrapper) dlg.$wrapper.one("hidden.bs.modal", () => { if (!started) free(); });
				},
				free
			);
		}

		// A new version made from a saved picture. The old one is never changed.
		vary(asset) {
			const d = new frappe.ui.Dialog({
				title: __("Make a new version"),
				fields: [
					{ fieldtype: "HTML", fieldname: "preview", options: `<img data-rsa-img alt="${M().e(__("The picture"))}" class="rsa-media-vary-preview" src="${M().e(M().fileUrl(asset))}">` },
					{ fieldtype: "Small Text", fieldname: "change", label: __("What should be different?"), reqd: 1, description: __("The picture you have now stays as it is. The new version waits for your approval.") },
				],
				primary_action_label: __("Make it"),
				primary_action: (values) => {
					d.disable_primary_action();
					M().call("create_variation", { asset, change_request: values.change, idempotency_key: frappe.utils.get_random(12) }, "POST").then((ref) => {
						d.hide();
						this.jobs = [...new Set([ref.job_id, ...this.jobs])];
						this.saveJobs();
						frappe.show_alert({ message: __("Started. It will appear under “In progress”."), indicator: "green" });
						this.show("jobs");
					}).catch(() => d.enable_primary_action());
				},
			});
			d.show();
		}

		// ---------------------------------------------------------------- jobs

		// The list comes from the server (so it survives a refresh and another browser). If the server cannot list jobs yet,
		// the ids remembered in this browser are used instead.
		refreshJobs() {
			clearTimeout(this.timer);
			const done = (rows) => {
				this.jobData = rows;
				if (this.tab === "jobs") this.renderJobs();
				const live = rows.some((j) => !M().FINISHED.includes(j.status));
				if (live && !document.hidden) this.timer = setTimeout(() => this.refreshJobs(), 4000);
			};
			return M().call("list_jobs", { limit: 20 }).then((r) => {
				if (r && r.available) return done(r.jobs || []);
				if (!this.jobs.length) return done([]);
				return Promise.all(this.jobs.map((id) => M().call("get_job", { job_id: id }).catch(() => null))).then((rows) => done(rows.filter(Boolean)));
			}, () => done([]));
		}

		renderJobs() {
			const e = M().e;
			const rows = this.jobData || [];
			this.$body.html(rows.length
				? `<div class="rsa-media-sec">${rows.map((j) => `<div class="rsa-media-job">
						<div class="grow"><b>${e(j.brief ? j.brief.slice(0, 80) : __("Your request"))}</b>
							<div class="rsa-media-muted">${e(M().JOB[j.status] || j.status)}${j.message && j.message !== (M().JOB[j.status] || j.status) ? " · " + e(j.message) : ""}${j.estimated_cost ? " · " + e(money(j.actual_cost || j.estimated_cost)) : ""}</div>
							${window.rsa_run_log && window.rsa_run_log.summaryLine(j.usage) ? `<div class="rsa-media-usage-line">${e(window.rsa_run_log.summaryLine(j.usage))}</div>` : ""}</div>
						${window.rsa_player ? `<button class="btn btn-xs btn-default" data-play="${e(j.job_id || j.name)}">${e(__("Play"))}</button>` : ""}
						${window.rsa_run_log ? `<button class="btn btn-xs btn-default" data-log="${e(j.job_id || j.name)}">${e(__("What it used and cost"))}</button>` : ""}
						${!M().FINISHED.includes(j.status) ? `<button class="btn btn-xs btn-default" data-stop="${e(j.job_id || j.name)}">${e(__("Stop"))}</button>` : ""}
						${j.status === "needs_review" ? `<button class="btn btn-xs btn-primary" data-tab="pictures">${e(__("Look at it"))}</button>` : ""}
					</div>`).join("")}</div>`
				: `<div class="rsa-media-empty">${e(__("Nothing is being made right now. Use “Make something” to start."))}</div>`);
			this.$body.find("[data-log]").on("click", (ev) => window.rsa_run_log.show(ev.currentTarget.dataset.log, "media"));
			this.$body.find("[data-play]").on("click", (ev) => window.rsa_player.show({ job_id: ev.currentTarget.dataset.play, job_type: "media" }));
			this.$body.find("[data-stop]").on("click", (ev) =>
				M().call("cancel_job", { job_id: ev.currentTarget.dataset.stop }, "POST").then(() => this.refreshJobs())
			);
		}

		// ---------------------------------------------------------------- pictures and approvals

		loadPictures() {
			const e = M().e;
			M().call("list_assets", { limit: 60 }).then((rows) => {
				rows = rows || [];
				this.$body.html(rows.length
					? `<div class="rsa-media-grid">${rows.map((a) => M().card(a, { decide: true, studio: true })).join("")}</div>`
					: `<div class="rsa-media-empty">${e(__("No pictures yet. Describe one under “Make something”."))}</div>`);
				if (window.rsa_canva) window.rsa_canva.mountPictures(this.$body, rows, () => this.loadPictures()); // RSA-805: Edit in Canva buttons and designs
				this.$body.off("click.dec").on("click.dec", "[data-decide],[data-vary],[data-post],[data-versions]", (ev) => {
					const $c = $(ev.currentTarget).closest(".rsa-media-card");
					const asset = $c.data("asset");
					if (ev.currentTarget.dataset.versions) return M().showVersions(asset, $c.find("video").length > 0);
					const revision = Number($c.data("revision")) || 1;
					if (ev.currentTarget.dataset.vary) return this.vary(asset);
					if (ev.currentTarget.dataset.post) return window.rsa_publish.openPost(asset, revision, () => this.show("posts"));
					M().decide(asset, revision, ev.currentTarget.dataset.decide, () => this.loadPictures());
				});
			});
		}

		loadApprovals() {
			M().mountApprovals(this.$body);
		}
	}
})();
