// Media Studio: describe a picture, watch it being made, look at the results, approve or reject them.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["media-studio"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Media Studio"), single_column: true });
		page.add_inner_button(__("Google Drive"), () => frappe.set_route("drive-connection"));
		// RSA-805 (Canva): also load the Canva helper and its styles.
		frappe.require(["/assets/reckon_sales_agent/js/rsa_media.js", "/assets/reckon_sales_agent/js/rsa_canva.js", "/assets/reckon_sales_agent/css/rsa_canva.css"], () => {
			if (window.rsa_canva) window.rsa_canva.handleReturn(); // RSA-805: ?canva=connected / ?canva_error=...
			wrapper.studio = new MediaStudio(page);
			wrapper.studio.load();
		});
	};
	frappe.pages["media-studio"].on_page_show = (wrapper) => wrapper.studio && wrapper.studio.load();

	const STORE = "rsa_media_jobs";
	const KINDS = [["image", __("One picture")], ["carousel", __("A set of slides (carousel)")]];
	const LANGUAGES = [["English", __("English")], ["Bangla", __("Bangla")]];
	const SHAPES = [
		["1:1", __("Square (feed post)")], ["4:5", __("Tall (feed post)")], ["9:16", __("Story or reel (full screen)")],
		["16:9", __("Wide (video cover, website)")], ["1.91:1", __("Link preview")],
	];
	const TIERS = [["economy", __("Lowest cost")], ["standard", __("Balanced")], ["premium", __("Best quality")]];

	const M = () => window.rsa_media;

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

		// Job ids are kept in this browser so the list survives a refresh. The server still checks every one.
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
		}

		show(tab) {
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
			const tabs = [["make", __("Make something")], ["jobs", __("In progress")], ["pictures", __("Your pictures")]];
			if (M().canApprove()) tabs.push(["approve", __("Waiting for approval")]);
			this.$root.html(`
				<div class="rsa-media-drive">${this.driveNotice()}</div>
				<div class="rsa-media-tabs" role="tablist">${tabs
					.map(([k, l]) => `<button class="rsa-media-tab ${k === this.tab ? "on" : ""}" role="tab" aria-selected="${k === this.tab}" data-tab="${k}">${e(l)}</button>`)
					.join("")}</div>
				<div class="rsa-media-body"></div>`);
			this.$body = this.$root.find(".rsa-media-body");
			if (this.tab === "make") this.renderForm();
			if (this.tab === "jobs") this.renderJobs();
			if (this.tab === "pictures") this.$body.html(`<div class="rsa-media-empty">${e(__("Loading…"))}</div>`);
			if (this.tab === "approve") this.$body.html(`<div class="rsa-media-empty">${e(__("Loading…"))}</div>`);
		}

		// ---------------------------------------------------------------- make something

		options(list, selected) {
			const e = M().e;
			return list.map(([v, l]) => `<option value="${e(v)}" ${v === selected ? "selected" : ""}>${e(l)}</option>`).join("");
		}

		renderForm() {
			const e = M().e;
			this.$body.html(`
				<div class="rsa-media-sec">
					<h3>${e(__("What do you want made?"))}</h3>
					<p class="rsa-media-muted">${e(__("Describe it the way you would to a designer. Nothing is posted anywhere: you approve every picture first."))}</p>
					<label>${e(__("Description"))}
						<textarea class="form-control" data-f="brief" rows="4" maxlength="4000"
							placeholder="${e(__("For example: a bright offer banner for our new cooking oil, with a family at a table"))}"></textarea></label>
					<div class="rsa-media-row">
						<label>${e(__("What kind"))}<select class="form-control" data-f="asset_type">${this.options(KINDS, "image")}</select></label>
						<label>${e(__("Language of the text"))}<select class="form-control" data-f="language">${this.options(LANGUAGES, "English")}</select></label>
						<label>${e(__("Shape"))}<select class="form-control" data-f="aspect_ratio">${this.options(SHAPES, "1:1")}</select></label>
						<label>${e(__("Quality"))}<select class="form-control" data-f="provider_tier">${this.options(TIERS, "standard")}</select></label>
					</div>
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
			this.$body.find("[data-act=cost]").on("click", () => this.cost());
			this.$body.find("[data-act=make]").on("click", () => this.make());
		}

		// Reference pictures: only approved pictures of this business can be used.
		loadRefPicker() {
			const e = M().e;
			M().call("list_assets", { approval_status: "approved", limit: 24 }).then((rows) => {
				rows = rows || [];
				// NOTE: Google Picker hook. drive.file cannot browse existing Drive files; when the Picker is added it should
				// call this.addReference() with the chosen asset's name after the server has copied it into the library.
				this.$body.find(".rsa-media-refs").html(rows.length
					? `<div class="rsa-media-muted">${e(__("Use an approved picture as a guide (optional, up to 6)"))}</div>
						<div class="rsa-media-refgrid">${rows.map((a) => `<label class="rsa-media-ref" title="${e(a.filename)}">
							<input type="checkbox" data-ref="${e(a.name)}"><img alt="${e(a.filename)}" loading="lazy" src="${e(M().fileUrl(a.name))}"></label>`).join("")}</div>`
					: "");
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
				frappe.msgprint(__("Describe what you want in a few words first."));
				return false;
			}
			if (this.refs.length > 6) {
				frappe.msgprint(__("Use at most 6 guide pictures."));
				return false;
			}
			return true;
		}

		cost() {
			const v = this.values();
			if (!this.valid(v)) return;
			const e = M().e;
			const $c = this.$body.find(".rsa-media-cost").text(__("Working it out…"));
			M().call("estimate_cost", v, "POST").then((r) => {
				$c.html(r && r.available
					? `<b>${e(__("Expected cost"))}:</b> ${e(format_currency(r.estimated_cost, "USD"))}`
					: `<span class="rsa-media-muted">${e(__("The cost cannot be shown before you start. You can set a spending limit above."))}</span>`);
			}, () => $c.text(""));
		}

		make() {
			const v = this.values();
			if (!this.valid(v)) return;
			const e = M().e;
			const go = () => {
				const $b = this.$body.find("[data-act=make]").prop("disabled", true);
				M().call("create_generation", { ...v, idempotency_key: this.key }, "POST").then(
					(ref) => {
						this.jobs.unshift(ref.job_id);
						this.jobs = [...new Set(this.jobs)];
						this.saveJobs();
						this.key = frappe.utils.get_random(12);
						frappe.show_alert({ message: __("Started. It will appear under “In progress”."), indicator: "green" });
						this.show("jobs");
					},
					() => $b.prop("disabled", false)
				);
			};
			M().call("estimate_cost", v, "POST").then(
				(r) => {
					const text = r && r.available ? __("This is expected to cost about {0}. Start?", [format_currency(r.estimated_cost, "USD")]) : __("Start making this now?");
					frappe.confirm(e(text), go);
				},
				() => {}
			);
		}

		// ---------------------------------------------------------------- jobs

		refreshJobs() {
			if (!this.jobs.length) return Promise.resolve();
			clearTimeout(this.timer);
			return Promise.all(this.jobs.map((id) => M().call("get_job", { job_id: id }).catch(() => null))).then((rows) => {
				this.jobData = rows.filter(Boolean);
				if (this.tab === "jobs") this.renderJobs();
				const live = this.jobData.some((j) => !M().FINISHED.includes(j.status));
				if (live && !document.hidden) this.timer = setTimeout(() => this.refreshJobs(), 4000);
			});
		}

		renderJobs() {
			const e = M().e;
			const rows = this.jobData || [];
			this.$body.html(rows.length
				? `<div class="rsa-media-sec">${rows.map((j) => `<div class="rsa-media-job">
						<div class="grow"><b>${e(j.brief ? j.brief.slice(0, 80) : __("Your request"))}</b>
							<div class="rsa-media-muted">${e(M().JOB[j.status] || j.status)}${j.message ? " · " + e(j.message) : ""}</div></div>
						${!M().FINISHED.includes(j.status) ? `<button class="btn btn-xs btn-default" data-stop="${e(j.job_id || j.name)}">${e(__("Stop"))}</button>` : ""}
						${j.status === "needs_review" ? `<button class="btn btn-xs btn-primary" data-tab="pictures">${e(__("Look at it"))}</button>` : ""}
					</div>`).join("")}</div>`
				: `<div class="rsa-media-empty">${e(__("Nothing is being made right now. Use “Make something” to start."))}</div>`);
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
					? `<div class="rsa-media-grid">${rows.map((a) => M().card(a, { decide: true })).join("")}</div>`
					: `<div class="rsa-media-empty">${e(__("No pictures yet. Describe one under “Make something”."))}</div>`);
				if (window.rsa_canva) window.rsa_canva.mountPictures(this.$body, rows, () => this.loadPictures()); // RSA-805: Edit in Canva buttons and designs
				this.$body.off("click.dec").on("click.dec", "[data-decide]", (ev) => {
					const $c = $(ev.currentTarget).closest(".rsa-media-card");
					M().decide($c.data("asset"), Number($c.data("revision")) || 1, ev.currentTarget.dataset.decide, () => this.loadPictures());
				});
			});
		}

		loadApprovals() {
			M().mountApprovals(this.$body);
		}
	}
})();
