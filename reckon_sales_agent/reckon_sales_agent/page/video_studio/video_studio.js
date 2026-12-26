// Video Studio: describe a video, check the plan scene by scene, watch it being made, preview it, approve it.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["video-studio"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Video Studio"), single_column: true });
		page.add_inner_button(__("Google Drive"), () => frappe.set_route("drive-connection"));
		// The ?v= number changes with every release so a browser never keeps an old copy of a script.
		const v = "?v=20261223c";
		// One at a time: the helpers after rsa_media.js do nothing if it has not run yet.
		frappe.require("/assets/reckon_sales_agent/js/rsa_media.js" + v + ".js", () => frappe.require(["/assets/reckon_sales_agent/js/rsa_video.js" + v + ".js", "/assets/reckon_sales_agent/js/rsa_run_log.js" + v + ".js", "/assets/reckon_sales_agent/js/rsa_player.js" + v + ".js", "/assets/reckon_sales_agent/css/rsa_player.css" + v + ".css", "/assets/reckon_sales_agent/css/rsa_run_log.css" + v + ".css", "/assets/reckon_sales_agent/css/rsa_media.css" + v + ".css"], () => {
			wrapper.studio = new VideoStudio(page);
			wrapper.studio.load();
		}));
	};
	frappe.pages["video-studio"].on_page_show = (wrapper) => wrapper.studio && wrapper.studio.load();

	const STORE = "rsa_video_jobs";
	const LANGUAGES = [["English", __("English")], ["Bangla", __("Bangla")]];
	const SHAPES = [
		["9:16", __("Story or reel, 9:16 (720 x 1280)")], ["4:5", __("Tall feed post, 4:5 (720 x 900)")],
		["1:1", __("Square feed post, 1:1 (720 x 720)")], ["16:9", __("Wide, website or YouTube, 16:9 (1280 x 720)")],
	];
	const LENGTHS = [10, 15, 20, 30];
	const MUSIC = [["none", __("None")], ["calm", __("Calm")], ["upbeat", __("Upbeat")], ["corporate", __("Corporate")]];
	const TEXT_PLACES = [["bottom", __("Bottom")], ["center", __("Middle")], ["top", __("Top")]];
	const LOGO_PLACES = [["none", __("No logo")], ["top_right", __("Top right")], ["top_left", __("Top left")], ["bottom_right", __("Bottom right")], ["bottom_left", __("Bottom left")], ["centre", __("Centre")]];
	const PLACES = [["", __("Choose where it will be shown (optional)"), ""], ["reels", __("Instagram Reels"), "9:16"], ["tiktok", __("TikTok"), "9:16"], ["shorts", __("YouTube Shorts"), "9:16"], ["square", __("Square post"), "1:1"], ["instagram_feed", __("Instagram feed"), "4:5"], ["landscape", __("Wide video (YouTube, website)"), "16:9"]];
	const TIERS = [["economy", __("Lowest cost (animated slides)")], ["standard", __("Balanced")], ["premium", __("Best quality")]];

	const M = () => window.rsa_media;
	const V = () => window.rsa_video;
	const money = (n) => window.rsa_media.money(n);

	class VideoStudio {
		constructor(page) {
			this.page = page;
			this.tab = "make";
			this.jobs = this.readJobs();
			this.current = null;
			this.key = frappe.utils.get_random(12);
			this.$root = $('<div class="rsa-media rsa-video"></div>').appendTo(page.main);
			this.$root.on("click", "[data-tab]", (ev) => this.show(ev.currentTarget.dataset.tab));
			this.render();
		}

		// Video ids are kept in this browser so the list survives a refresh. The server still checks every one.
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
			if (this.tab === "jobs") this.refreshJobs();
			if (this.tab === "videos") this.loadVideos();
		}

		show(tab, job) {
			clearTimeout(this.timer);
			this.tab = tab;
			this.current = job || null;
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
			const text = this.drive.state === "connected" ? __("Choose where your videos are saved in Google Drive.") : __("Connect Google Drive first. Your videos are saved there, in your own account.");
			return `<div class="rsa-media-note warn">${e(text)} <a href="/desk/drive-connection">${e(__("Open Google Drive settings"))}</a></div>`;
		}

		render() {
			const e = M().e;
			const tabs = [["make", __("Make a video")], ["jobs", __("In progress")], ["videos", __("Your videos")]];
			this.$root.html(`
				<div class="rsa-media-drive">${this.driveNotice()}</div>
				<div class="rsa-media-tabs" role="tablist" aria-label="${e(__("Video Studio"))}">${tabs
					.map(([k, l]) => `<button class="rsa-media-tab ${k === this.tab ? "on" : ""}" role="tab" aria-selected="${k === this.tab}" data-tab="${k}">${e(l)}</button>`)
					.join("")}</div>
				<div class="rsa-media-body" aria-live="polite"></div>`);
			this.$body = this.$root.find(".rsa-media-body");
			if (this.tab === "make") this.renderForm();
			else this.$body.html(`<div class="rsa-media-empty">${e(__("Loading…"))}</div>`);
		}

		// ---------------------------------------------------------------- step 1: describe the video

		options(list, selected) {
			const e = M().e;
			return list.map(([v, l]) => `<option value="${e(v)}" ${v === selected ? "selected" : ""}>${e(l)}</option>`).join("");
		}

		renderForm() {
			const e = M().e;
			this.$body.html(`
				<div class="rsa-media-sec">
					<h3>${e(__("Step 1 of 3: describe your video"))}</h3>
					<p class="rsa-media-muted">${e(__("First you get a written plan, scene by scene. Nothing is paid for until you approve the plan, and nothing is posted anywhere without your approval."))}</p>
					<label>${e(__("What is the video about?"))}
						<textarea class="form-control" data-f="brief" rows="4" maxlength="4000"
							placeholder="${e(__("For example: a 15 second ad for our new cooking oil, showing a family cooking together"))}"></textarea></label>
					<div class="rsa-media-row">
						<label>${e(__("Language"))}<select class="form-control" data-f="language">${this.options(LANGUAGES, "English")}</select></label>
						<label>${e(__("Shape"))}<select class="form-control" data-f="aspect_ratio">${this.options(SHAPES, "9:16")}</select></label>
						<label>${e(__("Length"))}<select class="form-control" data-f="target_seconds">${LENGTHS.map((n) => `<option value="${n}" ${n === 15 ? "selected" : ""}>${e(V().seconds(n))}</option>`).join("")}</select></label>
						<label>${e(__("Quality"))}<select class="form-control" data-f="provider_tier">${this.options(TIERS, "standard")}</select></label>
					</div>
					<div class="rsa-media-row">
						<label class="rsa-video-check"><span><input type="checkbox" data-f="with_voiceover" checked> ${e(__("Add a spoken voiceover"))}</span></label>
						<label class="rsa-video-check"><span><input type="checkbox" data-f="with_subtitles" checked> ${e(__("Add subtitles"))}</span></label>
						<label>${e(__("Background music"))}<select class="form-control" data-f="music">${this.options(MUSIC, "none")}</select></label>
						<p class="rsa-media-muted">${e(__("The music is made by the app, not by an AI music service. It gets quieter while the voice speaks. No extra cost."))}</p>
					</div>
					<div class="rsa-media-row">
						<label>${e(__("Where will it be shown?"))}<select class="form-control" data-f="platform">${PLACES.map(([v, l]) => `<option value="${e(v)}">${e(l)}</option>`).join("")}</select></label>
						<label>${e(__("Voice"))}<select class="form-control" data-f="voice"><option value="">${e(__("Standard voice"))}</option></select></label>
						<label>${e(__("Logo"))}<select class="form-control" data-f="logo_position">${this.options(LOGO_PLACES, "bottom_right")}</select></label>
					</div>
					<div class="rsa-media-row">
						<label>${e(__("Words to show on the video (optional)"))}
							<input class="form-control" data-f="overlay_text" maxlength="80" placeholder="${e(__("For example: 20% off this week"))}"></label>
						<label>${e(__("Where should the words go?"))}<select class="form-control" data-f="overlay_position">${this.options(TEXT_PLACES, "bottom")}</select></label>
					</div>
					<label>${e(__("How to say certain words (optional)"))}
						<textarea class="form-control" data-f="lexicon" rows="2" placeholder="${e(__("One per line, like: Reckon = Reckon, as in reckoning"))}"></textarea></label>
					<div class="rsa-media-row">
						<label>${e(__("Campaign (optional)"))}<div class="rsa-media-campaign"></div></label>
						<label>${e(__("Most you want to spend on this (optional)"))}
							<input class="form-control" data-f="budget_limit" type="number" min="0" step="0.01"></label>
					</div>
					<div class="rsa-media-actions">
						<button class="btn btn-primary" data-act="plan">${e(__("Write the plan"))}</button>
					</div>
				</div>`);
			this.campaign = frappe.ui.form.make_control({
				parent: this.$body.find(".rsa-media-campaign"),
				df: { fieldtype: "Link", options: "Sales Campaign", fieldname: "campaign", placeholder: __("None") },
				render_input: true,
			});
			this.$body.find("[data-act=plan]").on("click", () => this.plan());
			this.$body.find("[data-f=platform]").on("change", (ev) => {
				const hit = PLACES.find((p) => p[0] === ev.currentTarget.value);
				if (hit && hit[2]) this.$body.find("[data-f=aspect_ratio]").val(hit[2]);
			});
			this.logoPicked = false;
			this.$body.find("[data-f=logo_position]").on("change", () => { this.logoPicked = true; });
			this.loadVoices();
			this.$body.find("[data-f=language]").on("change", () => this.loadVoices());
		}

		// Voices the voice service offers for the chosen language. The list may be empty: then the standard voice is used.
		loadVoices() {
			const e = M().e;
			const language = (this.$body.find("[data-f=language]").val() || "English").toString();
			V().call("get_video_options", { language }).then((r) => {
				const voices = (r && r.voices) || [];
				if (r && r.logo_required) this.$body.find("[data-f=logo_position] option[value=none]").remove();
				if (r && r.logo_default && !this.logoPicked) this.$body.find("[data-f=logo_position]").val(r.logo_default);
				this.$body.find("[data-f=voice]").html(`<option value="">${e(__("Standard voice"))}</option>${voices.map((n) => `<option value="${e(n)}">${e(n)}</option>`).join("")}`);
			}, () => {});
		}

		values() {
			const get = (f) => (this.$body.find(`[data-f=${f}]`).val() || "").toString().trim();
			const on = (f) => (this.$body.find(`[data-f=${f}]`).is(":checked") ? 1 : 0);
			return {
				brief: get("brief"), language: get("language"), aspect_ratio: get("aspect_ratio"), target_seconds: get("target_seconds"),
				provider_tier: get("provider_tier"), with_voiceover: on("with_voiceover"), with_subtitles: on("with_subtitles"),
				budget_limit: get("budget_limit") || null, campaign: (this.campaign && this.campaign.get_value()) || null,
				options: JSON.stringify(this.options_(get)),
			};
		}

		// Voice, logo, words on the video and how to say words. Left out when not used, so the plain path stays plain.
		options_(get) {
			const out = {};
			if (get("voice")) out.voice = get("voice");
			if (get("music") && get("music") !== "none") out.music = get("music");
			if (get("platform")) out.platform = get("platform");
			if (this.logoPicked && get("logo_position")) out.logo_position = get("logo_position");
			if (get("overlay_text")) out.overlays = [{ text: get("overlay_text"), position: get("overlay_position") || "bottom" }];
			const lexicon = {};
			(this.$body.find("[data-f=lexicon]").val() || "").toString().split("\n").forEach((line) => {
				const [word, say] = line.split("=").map((x) => (x || "").trim());
				if (word && say) lexicon[word] = say;
			});
			if (Object.keys(lexicon).length) out.lexicon = lexicon;
			return out;
		}

		plan() {
			const v = this.values();
			if (v.brief.length < 3) {
				M().fieldError(this.$body, "[data-f=brief]", __("Describe the video in a few words first."));
				return;
			}
			if (v.brief.length > 4000) {
				M().fieldError(this.$body, "[data-f=brief]", __("Keep the description under 4,000 characters."));
				return;
			}
			M().fieldError(this.$body, "[data-f=brief]", "");
			const $b = this.$body.find("[data-act=plan]").prop("disabled", true);
			V().call("create_storyboard", { ...v, idempotency_key: this.key }, "POST").then(
				(ref) => {
					this.jobs = [...new Set([ref.job_id, ...this.jobs])];
					this.saveJobs();
					this.key = frappe.utils.get_random(12);
					this.show("jobs", ref.job_id);
				},
				() => $b.prop("disabled", false)
			);
		}

		// ---------------------------------------------------------------- the list and one video's progress

		refreshJobs() {
			clearTimeout(this.timer);
			if (!this.jobs.length) return this.renderJobs();
			const ids = this.current ? [this.current] : this.jobs;
			return Promise.all(ids.map((id) => V().call("get_job", { job_id: id }).catch(() => null))).then((rows) => {
				this.jobData = rows.filter(Boolean);
				if (this.tab !== "jobs") return;
				const status = this.jobData.map((j) => j.status).join();
				// Do not redraw while someone is editing the plan: it would throw their changes away.
				if (!(this.current && this.editing && status === this.lastStatus)) this.renderJobs();
				this.lastStatus = status;
				const live = this.jobData.some((j) => !V().FINISHED.includes(j.status) && j.status !== "storyboard_review");
				if (live && !document.hidden) this.timer = setTimeout(() => this.refreshJobs(), 4000);
			});
		}

		renderJobs() {
			const e = M().e;
			const rows = this.jobData || [];
			if (this.current) return this.renderOne(rows[0]);
			this.$body.html(rows.length
				? `<div class="rsa-media-sec">${rows.map((j) => `<div class="rsa-media-job">
						<div class="grow"><b>${e(j.brief ? j.brief.slice(0, 80) : __("Your video"))}</b>
							<div class="rsa-media-muted">${e(V().JOB[j.status] || j.status)}${j.message && j.message !== (V().JOB[j.status] || j.status) ? " · " + e(j.message) : ""}</div></div>
						${window.rsa_player ? `<button class="btn btn-xs btn-default" data-play="${e(j.job_id || j.name)}">${e(__("Play"))}</button>` : ""}
						${window.rsa_run_log ? `<button class="btn btn-xs btn-default" data-log="${e(j.job_id || j.name)}">${e(__("What it used and cost"))}</button>` : ""}
						<button class="btn btn-xs btn-default" data-open="${e(j.job_id || j.name)}">${e(__("Open"))}</button>
					</div>`).join("")}</div>`
				: `<div class="rsa-media-empty">${e(__("No videos are being made right now. Use “Make a video” to start."))}</div>`);
			this.$body.find("[data-open]").on("click", (ev) => this.show("jobs", ev.currentTarget.dataset.open));
			this.$body.find("[data-log]").on("click", (ev) => window.rsa_run_log.show(ev.currentTarget.dataset.log, "video"));
			this.$body.find("[data-play]").on("click", (ev) => window.rsa_player.show({ job_id: ev.currentTarget.dataset.play, job_type: "video" }));
		}

		back() {
			return `<button class="btn btn-xs btn-default" data-back>${M().e(__("All my videos"))}</button>`;
		}

		renderOne(job) {
			const e = M().e;
			if (!job) {
				this.$body.html(`<div class="rsa-media-empty">${e(__("This video could not be found."))}</div>`);
				return;
			}
			const id = job.job_id || job.name;
			this.editing = false;
			this.$body.html(`<div class="rsa-media-sec rsa-video-one">
				<div class="rsa-media-actions">${this.back()}</div>
				<h3>${e(job.brief ? job.brief.slice(0, 100) : __("Your video"))}</h3>
				<div class="rsa-media-muted">${e(V().JOB[job.status] || job.status)}${job.message && job.message !== (V().JOB[job.status] || job.status) ? " · " + e(job.message) : ""}</div>
				<div class="rsa-video-detail"></div></div>`);
			this.$body.find("[data-back]").on("click", () => this.show("jobs"));
			const $d = this.$body.find(".rsa-video-detail");
			if (job.status === "storyboard_review") this.renderPlan($d, id, job);
			else if (job.status === "needs_review" || job.status === "completed") this.renderResult($d, id, job);
			else this.renderProgress($d, id, job);
		}

		// ---------------------------------------------------------------- step 2: check the plan, see the cost, approve

		renderPlan($d, id, job) {
			const e = M().e;
			$d.html(`<div class="rsa-media-empty">${e(__("Loading…"))}</div>`);
			V().call("get_storyboard", { job_id: id }).then((board) => {
				this.editing = true;
				this.board = board;
				const can = M().canApprove();
				$d.html(`
					<h3>${e(__("Step 2 of 3: check the plan"))}</h3>
					<p class="rsa-media-muted">${e(__("Change any words or the seconds. Approving the plan is what starts the paid work, so check the total and the cost first."))}</p>
					<p class="rsa-media-muted">${e(__("Background music: {0}", [(MUSIC.find((m) => m[0] === (job.music || "none")) || MUSIC[0])[1]]))}</p>
					<div class="rsa-video-scenes">${board.scenes.map((s, i) => this.sceneEditor(s, i)).join("")}</div>
					<div class="rsa-video-total" aria-live="polite"></div>
					<div class="rsa-media-actions">
						${can ? `<button class="btn btn-primary" data-act="approve">${e(__("Approve the plan and start"))}</button>`
							: `<span class="rsa-media-muted">${e(__("Ask a Sales Agent admin or manager to approve the plan."))}</span>`}
						<button class="btn btn-default" data-act="stop">${e(__("Stop and discard"))}</button>
					</div>`);
				const cost = Number(job.estimated_cost) || 0;
				const total = () => {
					const sum = $d.find("[data-s=seconds]").map((_, el) => Number(el.value) || 0).get().reduce((a, b) => a + b, 0);
					$d.find(".rsa-video-total").html(`<b>${e(__("Total length"))}:</b> ${e(V().seconds(sum))}
						· <b>${e(__("Expected cost"))}:</b> ${cost ? e(money(cost)) : e(__("not shown yet"))}
						<div class="rsa-media-muted">${e(__("The cost can change a little if you change the seconds. Nothing is posted until you approve the finished video."))}</div>`);
				};
				$d.on("input", "[data-s=seconds]", total);
				total();
				$d.find("[data-act=approve]").on("click", () => this.approvePlan($d, id, job));
				$d.find("[data-act=stop]").on("click", () => V().call("cancel_job", { job_id: id }, "POST").then(() => this.show("jobs")));
			}, () => $d.html(`<div class="rsa-media-empty">${e(__("The plan could not be loaded."))}</div>`));
		}

		sceneEditor(s, i) {
			const e = M().e;
			const n = i + 1;
			return `<fieldset class="rsa-video-scene" data-no="${e(s.no)}">
				<legend>${e(__("Scene {0}", [s.no]))}</legend>
				<label>${e(__("What we see"))}
					<textarea class="form-control" data-s="visual_prompt" rows="2" maxlength="1200" aria-label="${e(__("What we see in scene {0}", [n]))}">${e(s.visual_prompt)}</textarea></label>
				<label>${e(__("What is said"))}
					<textarea class="form-control" data-s="narration" rows="2" maxlength="600" aria-label="${e(__("What is said in scene {0}", [n]))}">${e(s.narration)}</textarea></label>
				<label class="rsa-video-secs">${e(__("Seconds"))}
					<input class="form-control" data-s="seconds" type="number" min="1" max="10" step="0.5" value="${e(s.seconds)}" aria-label="${e(__("Seconds in scene {0}", [n]))}"></label>
			</fieldset>`;
		}

		approvePlan($d, id, job) {
			const board = { ...this.board };
			board.scenes = $d.find(".rsa-video-scene").map((_, el) => {
				const $s = $(el);
				return {
					no: Number($s.data("no")), visual_prompt: ($s.find("[data-s=visual_prompt]").val() || "").trim(),
					narration: ($s.find("[data-s=narration]").val() || "").trim(), seconds: Number($s.find("[data-s=seconds]").val()) || 0,
				};
			}).get();
			delete board.total_seconds;
			const cost = Number(job.estimated_cost) || 0;
			const text = cost ? __("This is expected to cost about {0}. Approve the plan and start making the video?", [money(cost)]) : __("Approve the plan and start making the video?");
			frappe.confirm(M().e(text), () => {
				$d.find("[data-act=approve]").prop("disabled", true);
				V().call("approve_storyboard", { job_id: id, storyboard: JSON.stringify(board) }, "POST").then(
					() => this.show("jobs", id),
					() => $d.find("[data-act=approve]").prop("disabled", false)
				);
			});
		}

		// ---------------------------------------------------------------- step 3: progress, then the preview

		renderProgress($d, id, job) {
			const e = M().e;
			const scenes = job.scenes || [];
			const can = M().canApprove();
			const failed = job.status === "failed" || job.status === "cancelled";
			$d.html(`
				<h3>${e(__("Step 3 of 3: making your video"))}</h3>
				${scenes.length ? `<ol class="rsa-video-progress">${scenes.map((s) => `<li>
					<span>${e(__("Scene {0}", [s.no]))}</span>
					<span class="rsa-media-muted">${e(V().SCENE[s.status] || s.status || "")}${s.message ? " · " + e(s.message) : ""}</span>
					${s.status === "failed" && can ? `<button class="btn btn-xs btn-default" data-retry="${e(s.no)}" aria-label="${e(__("Try scene {0} again", [s.no]))}">${e(__("Try this scene again"))}</button>` : ""}
				</li>`).join("")}</ol>` : ""}
				${failed ? "" : `<div class="rsa-media-actions"><button class="btn btn-xs btn-default" data-stop>${e(__("Stop"))}</button></div>`}`);
			$d.find("[data-stop]").on("click", () => V().call("cancel_job", { job_id: id }, "POST").then(() => this.refreshJobs()));
			$d.find("[data-retry]").on("click", (ev) => {
				$(ev.currentTarget).prop("disabled", true);
				V().call("retry_scene", { job_id: id, scene_no: ev.currentTarget.dataset.retry }, "POST").then(() => this.refreshJobs(), () => this.refreshJobs());
			});
		}

		renderResult($d, id, job) {
			const e = M().e;
			const asset = V().assetOf(job);
			if (!asset) {
				$d.html(`<div class="rsa-media-empty">${e(__("The video is finished but cannot be shown yet. Look under “Your videos” in a moment."))}</div>`);
				return;
			}
			$d.html(`<h3>${e(__("Your video is ready"))}</h3>${V().player(asset)}
				<div class="rsa-media-muted">${e(__("Nothing is posted anywhere until it is approved and you choose to use it."))}</div>
				<div class="rsa-media-actions"><button class="btn btn-default" data-tab="videos">${e(__("Approve it under “Your videos”"))}</button></div>`);
		}

		// ---------------------------------------------------------------- finished and waiting videos

		loadVideos() {
			const e = M().e;
			V().call("list_videos", { limit: 30 }).then((rows) => {
				rows = rows || [];
				this.$body.html(rows.length
					? `<div class="rsa-media-grid rsa-video-grid">${rows.map((a) => V().card(a, { decide: true, studio: true })).join("")}</div>`
					: `<div class="rsa-media-empty">${e(__("No videos yet. Describe one under “Make a video”."))}</div>`);
				this.$body.off("click.dec").on("click.dec", "[data-decide],[data-size]", (ev) => {
					const $c = $(ev.currentTarget).closest(".rsa-video-card");
					if (ev.currentTarget.dataset.size) return this.otherSize($c.data("asset"), Number($c.data("revision")) || 1);
					V().decide($c.data("asset"), Number($c.data("revision")) || 1, ev.currentTarget.dataset.decide, () => this.loadVideos());
				});
			});
		}

		// A resized copy for one place (for example Reels). It is a new version that waits for your approval.
		otherSize(asset, revision) {
			const places = PLACES.filter((p) => p[0]);
			const d = new frappe.ui.Dialog({
				title: __("Make another size"),
				fields: [
					{ fieldtype: "Select", fieldname: "platform", label: __("Where will it be shown?"), options: places.map((p) => p[0]).join("\n"), reqd: 1, description: places.map((p) => p[1]).join(", ") },
					{ fieldtype: "Select", fieldname: "mode", label: __("How should it fit?"), options: ["pad", "crop"].join("\n"), default: "pad", description: __("“pad” keeps the whole picture. “crop” fills the frame.") },
				],
				primary_action_label: __("Make it"),
				primary_action: (v) => {
					d.disable_primary_action();
					V().call("make_platform_version", { asset, revision, platform: v.platform, mode: v.mode }, "POST").then(() => {
						d.hide();
						frappe.show_alert({ message: __("Started. The new size will wait for your approval."), indicator: "green" });
					}).catch(() => d.enable_primary_action());
				},
			});
			d.show();
		}
	}
})();
