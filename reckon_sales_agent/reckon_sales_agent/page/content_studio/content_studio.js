// Post Composer: write one post for several channels, see how each will look, check it, send it for approval and schedule it.
// The ?v= number changes with every release so a browser never keeps an old copy.
(() => {
	const V = "?v=20261216a";
	const B = "/assets/reckon_sales_agent/";
	frappe.pages["content-studio"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Post Composer"), single_column: true });
		frappe.require([B + "js/content/content_rules.js" + V + ".js", B + "js/content/content_core.js" + V + ".js", B + "js/content/content_cal.js" + V + ".js", B + "js/content/content_views.js" + V + ".js", B + "css/content.css" + V + ".css"], () => {
			window.rsa_content.addNav(page, "content-studio");
			wrapper.screen = new Composer(page);
			wrapper.screen.load();
		});
	};
	frappe.pages["content-studio"].on_page_show = (wrapper) => wrapper.screen && wrapper.screen.load();

	// The server answers in UTC ("2026-12-18T04:00:00Z"); the box shows, and sends back, the person's own time.
	const localText = (iso) => {
		if (!iso) return "";
		const d = new Date(iso);
		if (Number.isNaN(d.getTime()) || !/[zZ]|[+-]\d\d:?\d\d$/.test(String(iso))) return String(iso);
		const p2 = (n) => String(n).padStart(2, "0");
		return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
	};

	const C = () => window.rsa_content;
	const R = () => window.rsa_content_rules;
	const Vw = () => window.rsa_content_views;
	const e = (v) => C().e(v);
	const LANGS = [["English", __("English")], ["Bangla", __("Bangla")]];
	const LOCKED_AFTER_APPROVAL = ["Approved", "Scheduled"];

	const tagText = (t) => (Array.isArray(t) ? t.join(" ") : String(t || ""));
	const blank = () => ({ caption: "", hashtags: "", link: "", media: [] });

	class Composer {
		constructor(page) {
			this.page = page;
			this.reset();
			this.$root = $('<div class="rsa-ct"></div>').appendTo(page.main);
			this.bind();
		}

		// The connected accounts (Integrations page) for each channel; one account is picked for you.
		loadAccounts() {
			if (this.accts) return;
			this.accts = {};
			C().api("hub_summary").then((h) => {
				((h && h.channels) || []).forEach((c) => { this.accts[c.channel] = c.accounts || []; });
				if (this.active) this.paintEditor();
			}).catch(() => {});
		}

		accountFor(ch, d) {
			const list = (this.accts && this.accts[ch]) || [];
			return (d && d.account && list.some((x) => x.account === d.account)) ? d.account : (list.length === 1 ? list[0].account : (d && d.account) || "");
		}

		// The page or account a channel will post to, in plain words; "" while none is chosen.
		whereLabel(ch) {
			const list = (this.accts && this.accts[ch]) || [];
			const acc = this.accountFor(ch, this.input(ch));
			const hit = list.find((x) => x.account === acc);
			return hit ? hit.label : "";
		}

		// Channels that post to a connected account but have none chosen yet.
		missingWhere() {
			return this.channels.filter((ch) => { const r = R().ruleFor(ch); const list = (this.accts && this.accts[ch]) || []; return !r.by_hand && list.length && !this.whereLabel(ch); });
		}

		whereLines() {
			const nouns = { facebook: __("Facebook Page"), instagram: __("Instagram account"), linkedin: __("LinkedIn page"), x: __("X account"), tiktok: __("TikTok account"), youtube_shorts: __("YouTube channel") };
			return this.channels.map((ch) => { const name = this.whereLabel(ch); return name ? __("This will post to the {0}: {1}", [nouns[ch] || C().channelLabel(ch), name]) : ""; }).filter(Boolean);
		}

		whereHtml() { return this.whereLines().map((t) => `<p><b>${e(t)}</b></p>`).join(""); }

		reset() {
			clearTimeout(this.picTimer); this.picTimer = null;
			this.name = ""; this.item = null; this.picJobs = []; this.picProblems = []; this.title = ""; this.notes = ""; this.language = "English";
			this.planned = ""; this.idea = ""; this.channels = []; this.drafts = {}; this.active = "";
			this.dirty = false; this.findings = null; this.ack = false; this.suggest = {}; this.aiOff = false; this.busy = false;
		}

		// ---------------------------------------------------------------- loading
		load() {
			this.loadAccounts();
			const route = frappe.get_route();
			const wanted = route[1] ? decodeURIComponent(route[1]) : "";
			const opts = frappe.route_options || {};
			frappe.route_options = null;
			if (this.dirty && wanted === this.name && !Object.keys(opts).length) return Promise.resolve(); // keep what the person typed
			if (!wanted) {
				this.reset();
				this.planned = opts.planned_date && opts.planned_date >= new Date().toISOString().slice(0, 10) ? opts.planned_date + " 09:00" : "";
				this.idea = opts.idea || "";
				if (opts.channel) this.pickChannel(opts.channel, true);
				this.fromLibrary(opts);
				if (this.idea) return this.fromIdea();
				this.render();
				return Promise.resolve();
			}
			this.$root.html(C().loading());
			return C().api("get_item", { item: wanted }).then((it) => { this.reset(); this.apply(it); this.render(); if ((this.picJobs || []).length) this.pollPics(true); })
				.catch((err) => this.$root.html(C().failure(err)));
		}

		// "Use in a post" from the library: the picture, words or hashtags go into the first channel.
		fromLibrary(o) {
			if (!o.asset && !o.text && !o.tags) return;
			if (!this.channels.length) this.pickChannel(o.channel || "facebook", true);
			const d = this.drafts[this.active];
			if (o.asset) d.media.push({ asset: o.asset, revision: Number(o.revision) || 1, kind: o.kind === "video" ? "video" : "image" });
			if (o.text) d.caption = o.text;
			if (o.tags) d.hashtags = o.tags;
			this.dirty = true;
		}

		// An idea fills in the title and the channels it suggested. The post is only created when saved.
		fromIdea() {
			return C().api("list_ideas").then((r) => {
				const list = Array.isArray(r) ? r : (r && (r.items || r.rows)) || [];
				const i = list.find((x) => x.name === this.idea);
				if (i) {
					this.title = i.title || "";
					this.notes = [i.angle, i.why_now].filter(Boolean).join("\n");
					(i.suggested_channels || []).forEach((c) => this.pickChannel(c, true));
				}
				this.render();
			}).catch(() => this.render());
		}

		apply(it) {
			it = it || {};
			this.item = it; this.name = it.name || this.name; this.title = it.title || ""; this.notes = it.notes || "";
			this.language = it.language || "English"; this.planned = localText(it.planned_at);
			this.channels = []; this.drafts = {};
			(it.variants || []).forEach((v) => {
				if (this.channels.indexOf(v.channel) < 0) this.channels.push(v.channel);
				this.drafts[v.channel] = { caption: v.caption || "", hashtags: tagText(v.hashtags), link: v.link || "", media: v.media || [], account: v.account, error: v.last_error, vstatus: v.status };
			});
			if (!this.channels.length && it.channels) it.channels.forEach((c) => this.pickChannel(c, true));
			if (this.channels.indexOf(this.active) < 0) this.active = this.channels[0] || "";
			this.restoreJobs(it.media_requests);
			this.dirty = false;
		}

		pickChannel(c, on) {
			const at = this.channels.indexOf(c);
			if (on && at < 0) { this.channels.push(c); this.drafts[c] = this.drafts[c] || blank(); }
			if (!on && at >= 0) this.channels.splice(at, 1);
			if (this.channels.indexOf(this.active) < 0) this.active = this.channels[0] || "";
		}

		status() { return (this.item && this.item.status) || "Draft"; }
		isNew() { return !this.name; }

		// ---------------------------------------------------------------- drawing
		render() {
			const opt = (v, l, cur) => `<option value="${e(v)}" ${v === cur ? "selected" : ""}>${e(l)}</option>`;
			this.$root.html(`
				<div class="rsa-ct-bar"><h3 class="grow" data-focus tabindex="-1" style="margin:0">${e(this.isNew() ? __("A new post") : this.title || __("Untitled post"))}</h3>
					<span data-slot="status"></span></div>
				<div data-slot="banner"></div>
				<div class="rsa-ct-compose">
					<div>
						<div class="rsa-ct-card">
							<label class="control-label">${e(__("What is this post about?"))}</label>
							<input class="form-control" data-top="title" maxlength="140" value="${e(this.title)}" placeholder="${e(__("For example: Eid offer on cooking oil"))}">
							<label class="control-label" style="margin-top:8px">${e(__("What should it say? A few words is enough."))}</label>
							<textarea class="form-control" data-top="notes" rows="2" maxlength="2000">${e(this.notes)}</textarea>
							<div class="rsa-ct-bar" style="margin-top:8px"><label class="control-label" style="margin:0">${e(__("Language"))}</label>
								<select class="form-control input-sm" data-top="language">${LANGS.map(([v, l]) => opt(v, l, this.language)).join("")}</select>
								<label class="control-label" style="margin:0 0 0 8px">${e(__("Go out on"))}</label>
								<input class="form-control input-sm" data-top="planned" value="${e(this.planned)}" placeholder="2026-12-20 09:00" aria-label="${e(__("Planned time, year-month-day hour:minute"))}"></div>
						</div>
						<div class="rsa-ct-card"><b>${e(__("Where will it go?"))}</b>
							<div class="rsa-ct-tabs" role="group" aria-label="${e(__("Channels"))}">${R().channels().map((c) => `<label class="rsa-ct-tab ${this.channels.indexOf(c) >= 0 ? "on" : ""}">
								<input type="checkbox" data-channel="${e(c)}" ${this.channels.indexOf(c) >= 0 ? "checked" : ""} style="position:absolute;opacity:0;width:1px;height:1px"> ${e(C().channelLabel(c))}</label>`).join("")}</div>
							<div data-slot="ai"></div></div>
						<div data-slot="editor"></div>
						<div data-slot="findings"></div>
						<div data-slot="actions"></div>
					</div>
					<div><h3 style="margin-top:0">${e(__("How it will look"))}</h3><div data-slot="tabs"></div><div data-slot="preview" aria-live="polite"></div></div>
				</div>`);
			this.paintAll();
			const f = this.$root.find("[data-focus]")[0];
			if (f) f.focus({ preventScroll: true });
		}

		slot(n) { return this.$root.find(`[data-slot="${n}"]`); }
		paintAll() { this.paintStatus(); this.paintBanner(); this.paintAi(); this.paintEditor(); this.paintTabs(); this.paintPreview(); this.paintFindings(); this.paintActions(); }

		paintStatus() {
			this.slot("status").html(`${this.isNew() ? "" : C().badge(this.status()) + ` <span class="rsa-ct-muted">${e(__("Version {0}", [(this.item && this.item.revision) || 1]))}</span>`}
				${this.dirty ? `<span class="rsa-ct-badge warn">${e(__("Not saved yet"))}</span>` : ""}`);
		}

		// Editing an approved post sends it back to draft. Say so before it happens.
		paintBanner() {
			const st = this.status();
			let html = "";
			if (LOCKED_AFTER_APPROVAL.indexOf(st) >= 0) {
				html = `<div class="rsa-ct-note warn" role="status"><b>${e(st === "Approved" ? __("This post is approved.") : __("This post is scheduled."))}</b>
					${e(this.dirty ? __("You changed the words or pictures. When you save, the approval is cleared and the post goes back to draft. A manager must approve it again.") : __("If you change the words, pictures, channels, link or hashtags, the approval is cleared and the post goes back to draft."))}</div>`;
			}
			const cur = this.item && this.item.superseded ? `<div class="rsa-ct-note warn">${e(__("The approval was cleared because the post was changed."))}</div>` : "";
			this.slot("banner").html(html + cur);
		}

		paintAi() {
			this.slot("ai").html(this.aiOff ? C().aiLimitHtml() : `<div class="rsa-ct-bar">
				<button class="btn btn-default btn-sm" data-ai="write" ${this.channels.length ? "" : "disabled"}>${e(__("Write it for me"))}</button>
				<button class="btn btn-default btn-sm" data-ai="repurpose">${e(__("Start from a web page or text"))}</button></div>`);
		}

		editorHtml(ch) {
			const d = this.drafts[ch] || blank();
			const r = R().ruleFor(ch);
			const sug = (this.suggest[ch] || []).map((s, i) => `<div class="rsa-ct-card" data-sug="${i}"><div class="rsa-ct-muted">${e(__("A suggestion from the AI"))}</div>
				<div style="white-space:pre-wrap">${e(s.caption || "")}</div>${s.hashtags && s.hashtags.length ? `<div class="rsa-ct-muted">${e(tagText(s.hashtags))}</div>` : ""}
				<div class="rsa-ct-bar"><button class="btn btn-xs btn-primary" data-use="${i}">${e(__("Use this"))}</button><button class="btn btn-xs btn-default" data-drop="${i}">${e(__("Not this one"))}</button></div></div>`).join("");
			return `<div class="rsa-ct-card" role="tabpanel" aria-label="${e(C().channelLabel(ch))}">
				<b>${e(r.by_hand ? __("{0}: the text we keep ready for you", [r.label]) : __("{0} post", [r.label]))}</b>
				${d.error ? `<div class="rsa-ct-note bad">${e(d.error)}</div>` : ""}
				<label class="control-label" for="rsa-ct-cap">${e(__("Words"))}</label>
				<textarea id="rsa-ct-cap" class="form-control" data-f="caption" rows="7">${e(d.caption)}</textarea>
				<div class="rsa-ct-counter" data-slot="count"></div>
				<label class="control-label">${e(__("Hashtags"))} ${r.hashtag_max === 0 ? `<span class="rsa-ct-muted">${e(__("(not used here)"))}</span>` : ""}</label>
				<div class="rsa-ct-bar"><input class="form-control grow" data-f="hashtags" value="${e(d.hashtags)}" placeholder="#eid #offer">
					${this.aiOff ? "" : `<button class="btn btn-xs btn-default" data-ai="tags">${e(__("Suggest hashtags"))}</button>`}</div>
				${(() => { const list = (this.accts && this.accts[ch]) || []; if (r.by_hand || !list.length) return ""; const cur = this.accountFor(ch, d);
					return `<label class="control-label">${e(__("Post from"))}</label><select class="form-control" data-f="account">${cur ? "" : `<option value="" selected disabled>${e(__("Choose where to post"))}</option>`}${list.map((x) => `<option value="${e(x.account)}" ${x.account === cur ? "selected" : ""}>${e(x.label)}</option>`).join("")}</select>`; })()}
				<label class="control-label">${e(__("Link (optional)"))}</label>
				<input class="form-control" data-f="link" value="${e(d.link)}" placeholder="https://">
				<label class="control-label">${e(__("Pictures and videos"))}</label>
				<div class="rsa-ct-mediarow">${(d.media || []).map((m, i) => `<div class="m"><div class="pic">${C().thumb(m, __("Attached"))}</div>
					<button class="btn btn-xs btn-link" data-rm="${i}" aria-label="${e(__("Remove this picture or video"))}">${e(__("Remove"))}</button></div>`).join("")}</div>
				<div class="rsa-ct-bar"><button class="btn btn-xs btn-default" data-media="library">${e(__("Add from your library"))}</button>
					<button class="btn btn-xs btn-default" data-media="image">${e(__("Ask for a new picture"))}</button>
					<button class="btn btn-xs btn-default" data-media="carousel">${e(__("Ask for a set of slides"))}</button>
					<button class="btn btn-xs btn-default" data-media="video">${e(__("Ask for a new video"))}</button></div>
				<div class="rsa-ct-picjobs" data-slot="picjobs" aria-live="polite">${this.picJobsHtml()}</div>
				${r.media === "required" && !(d.media || []).length ? `<div class="rsa-ct-muted">${e(__("{0} needs a picture or video.", [r.label]))}</div>` : ""}
			</div>${sug}`;
		}

		paintEditor() {
			if (!this.active) { this.slot("editor").html(C().empty(__("Choose at least one channel above to start writing."))); return; }
			this.slot("editor").html(this.editorHtml(this.active));
			this.paintCount();
		}
		paintCount() {
			const p = R().preview(this.active, this.input(this.active));
			this.slot("count").text(__("{0} of {1} characters", [p.count, p.limit])).toggleClass("over", p.over);
		}

		input(ch) { return this.drafts[ch] || blank(); }

		paintTabs() {
			this.slot("tabs").html(this.channels.length ? `<div class="rsa-ct-tabs" role="tablist">${this.channels.map((c) => {
				const s = R().status(c, this.input(c));
				return `<button class="rsa-ct-tab ${c === this.active ? "on" : ""}" role="tab" aria-selected="${c === this.active}" data-tab="${e(c)}">${e(C().channelLabel(c))} · ${e(s.text)}</button>`;
			}).join("")}</div>` : "");
		}
		paintPreview() {
			if (!this.active) { this.slot("preview").html(""); return; }
			this.slot("preview").html(Vw().previewHtml(R().preview(this.active, this.input(this.active)), { name: this.title }));
		}

		paintFindings() {
			const f = this.findings;
			if (!f) { this.slot("findings").html(""); return; }
			const list = f.findings || [];
			const blocking = list.some((x) => x.severity === "blocking" || x.blocking);
			const warn = list.length && !blocking;
			this.slot("findings").html(`<div class="rsa-ct-card"><b>${e(__("Tone and facts check"))}</b>
				${list.length ? list.map(Vw().finding).join("") : `<div class="rsa-ct-note ok">${e(__("Nothing to fix. The tone fits your brand and every fact matches what you approved."))}</div>`}
				${warn ? `<label><input type="checkbox" data-ack="1" ${this.ack ? "checked" : ""}> ${e(__("I have read these and still want to send it."))}</label>` : ""}</div>`);
		}

		// What the buttons are allowed to do right now, and why not.
		gate() {
			const issues = [];
			this.channels.forEach((c) => { const p = R().preview(c, this.input(c)); if (!p.ok) issues.push(C().channelLabel(c) + ": " + (p.notes.find((n) => n.tone === "bad") || {}).text); if (!String(this.input(c).caption).trim()) issues.push(__("{0} has no words yet.", [C().channelLabel(c)])); });
			if (!this.channels.length) issues.push(__("Choose a channel."));
			this.missingWhere().forEach((c) => issues.push(__("{0}: choose where to post.", [C().channelLabel(c)])));
			const list = (this.findings && this.findings.findings) || [];
			if (list.some((x) => x.severity === "blocking" || x.blocking)) issues.push(__("The tone and facts check found something to fix."));
			else if (list.length && !this.ack) issues.push(__("Read the check results and tick the box."));
			return issues;
		}

		paintActions() {
			const st = this.status();
			const mgr = C().isManager();
			const issues = this.gate();
			const noWhere = this.missingWhere().length > 0;
			const b = (act, label, cls, off) => `<button class="btn btn-sm ${cls || "btn-default"}" data-act="${act}" ${off ? "disabled" : ""}>${e(label)}</button>`;
			const saved = !this.isNew() && !this.dirty;
			this.slot("actions").html(`<div class="rsa-ct-card"><div class="rsa-ct-bar">
				${b("save", __("Save"), "btn-primary", false)}
				${b("check", __("Check tone and facts"), "", this.aiOff || this.busy || !this.channels.length)}
				${st === "Draft" ? b("submit", __("Send for approval"), "btn-default", !saved || issues.length > 0) : ""}
				${mgr && st === "Pending Approval" ? b("approve", __("Approve this version"), "btn-primary", !saved || noWhere) : ""}
				${mgr && st === "Approved" ? b("schedule", __("Choose a time and schedule"), "btn-primary", !saved || noWhere) : ""}
				${mgr && st === "Approved" ? b("publish", __("Post it now"), "", !saved || noWhere) : ""}
				${mgr && st === "Failed" ? b("publish", __("Try again"), "btn-primary", !saved || noWhere) : ""}
				${!this.isNew() ? b("duplicate", __("Make a copy"), "") : ""}
				${this.active && this.input(this.active).caption.trim() ? b("savecaption", __("Save this caption to your library"), "") : ""}
				${this.active && R().tagList(this.input(this.active).hashtags).length ? b("savetags", __("Save these hashtags to your library"), "") : ""}
				${!this.isNew() && ["Draft", "Pending Approval", "Approved", "Scheduled", "Failed"].indexOf(st) >= 0 ? b("cancel", __("Cancel this post"), "") : ""}
				</div>
				${!saved && !this.isNew() ? `<div class="rsa-ct-muted">${e(__("Save your changes first."))}</div>` : this.isNew() ? `<div class="rsa-ct-muted">${e(__("Save once to keep this post. Then you can check it and send it for approval."))}</div>` : ""}
				${st === "Draft" && saved && issues.length ? `<ul class="rsa-ct-muted">${issues.map((i) => `<li>${e(i)}</li>`).join("")}</ul>` : ""}
				${!mgr ? `<div class="rsa-ct-muted">${e(__("A manager approves posts and chooses when they go out."))}</div>` : ""}</div>`);
		}

		// ---------------------------------------------------------------- events
		bind() {
			const $r = this.$root;
			$r.on("input", "[data-f]", (ev) => {
				const f = ev.currentTarget.dataset.f;
				this.drafts[this.active][f] = ev.currentTarget.value;
				this.touch(true);
			});
			$r.on("input change", "[data-top]", (ev) => {
				const f = ev.currentTarget.dataset.top;
				this[f] = ev.currentTarget.value;
				this.touch(false);
			});
			$r.on("change", "[data-channel]", (ev) => {
				this.pickChannel(ev.currentTarget.dataset.channel, ev.currentTarget.checked);
				this.touch(false); this.findings = null;
				this.render();
			});
			$r.on("click", "[data-tab]", (ev) => { this.active = ev.currentTarget.dataset.tab; this.paintEditor(); this.paintTabs(); this.paintPreview(); });
			$r.on("click", "[data-rm]", (ev) => { this.drafts[this.active].media.splice(Number(ev.currentTarget.dataset.rm), 1); this.touch(false); this.paintEditor(); });
			$r.on("click", "[data-use]", (ev) => this.useSuggestion(Number(ev.currentTarget.dataset.use)));
			$r.on("click", "[data-drop]", (ev) => { this.suggest[this.active].splice(Number(ev.currentTarget.dataset.drop), 1); this.paintEditor(); });
			$r.on("change", "[data-ack]", (ev) => { this.ack = ev.currentTarget.checked; this.paintActions(); });
			$r.on("click", "[data-retry]", () => this.load());
			$r.on("click", "[data-media]", (ev) => this.media(ev.currentTarget.dataset.media));
			$r.on("click", "[data-usepic]", (ev) => this.usePictures(ev.currentTarget.dataset.usepic));
			$r.on("click", "[data-openapprovals]", () => C().go("approval-inbox"));
			$r.on("click", "[data-checkpic]", (ev) => this.recheckPic(ev.currentTarget.dataset.checkpic));
			$r.on("click", "[data-droppic]", (ev) => { this.markDone(ev.currentTarget.dataset.droppic); this.picJobs = (this.picJobs || []).filter((j) => j.job_id !== ev.currentTarget.dataset.droppic); this.paintPicJobs(); });
			$r.on("click", "[data-dropproblem]", (ev) => { (this.picProblems || []).splice(Number(ev.currentTarget.dataset.dropproblem), 1); this.paintPicJobs(); });
			$r.on("click", "[data-go]", (ev) => C().go(ev.currentTarget.dataset.go));
			$r.on("click", "[data-retrycheck]", () => this.act("check"));
			$r.on("click", "[data-ai]", (ev) => this.ai(ev.currentTarget.dataset.ai));
			$r.on("click", "[data-act]", (ev) => this.act(ev.currentTarget.dataset.act));
		}

		// A change: redraw only what depends on it, never the box the person is typing in.
		touch(typing) {
			this.dirty = true; this.findings = null; this.ack = false;
			this.paintStatus(); this.paintBanner(); this.paintFindings(); this.paintActions();
			if (typing) { this.paintCount(); this.paintTabs(); }
			this.paintPreview();
		}

		useSuggestion(i) {
			const s = (this.suggest[this.active] || [])[i];
			if (!s) return;
			const d = this.drafts[this.active];
			d.caption = s.caption || d.caption;
			if (s.hashtags && s.hashtags.length) d.hashtags = tagText(s.hashtags);
			this.suggest[this.active].splice(i, 1);
			this.touch(false); this.paintEditor();
		}

		// ---------------------------------------------------------------- saving
		payload() {
			return {
				title: this.title, notes: this.notes, language: this.language, planned_at: this.planned || "",
				variants: this.channels.map((c) => {
					const d = this.input(c);
					return { channel: c, caption: d.caption, hashtags: R().tagList(d.hashtags), link: d.link, media: d.media || [], account: this.accountFor(c, d) };
				}),
			};
		}

		save() {
			if (!String(this.title).trim()) { frappe.msgprint(__("Say what the post is about first.")); return Promise.reject(new Error("title")); }
			const before = this.status();
			const call = this.isNew()
				? C().api("create_item", Object.assign({ idea: this.idea }, this.payload()))
				: C().api("update_item", Object.assign({ item: this.name }, this.payload()));
			this.busy = true;
			return call.then((it) => {
				this.busy = false;
				const active = this.active;
				const wasNew = this.isNew();
				this.apply(it);
				this.active = this.channels.indexOf(active) >= 0 ? active : this.active;
				if (wasNew && this.name) frappe.set_route("content-studio", this.name);
				C().toast(before !== this.status() && LOCKED_AFTER_APPROVAL.indexOf(before) >= 0 ? __("Saved. The approval was cleared, so it needs approving again.") : __("Saved."));
				this.render();
				return it;
			}).catch((err) => { this.busy = false; throw err; });
		}

		// Save first when there is something unsaved, then run the next step.
		saved(next) { return (this.dirty || this.isNew() ? this.save() : Promise.resolve()).then(next); }

		act(a) {
			if (this.busy) return;
			const run = {
				save: () => this.save(),
				check: () => this.saved(() => this.check()),
				submit: () => this.saved(() => C().api("submit_for_approval", { item: this.name }).then((it) => { C().toast(__("Sent for approval.")); this.apply(it); this.render(); })),
				approve: () => this.approve(),
				schedule: () => this.schedule(),
				publish: () => this.confirm(__("Post it now?"), __("It goes out right away on every channel you chose."), __("Post it now"), () => C().api("publish_now", { item: this.name }).then((it) => { C().toast(__("Going out now.")); this.apply(it); this.render(); }), true),
				cancel: () => this.confirm(__("Cancel this post?"), __("It will not go out. You can make a copy of it later."), __("Cancel this post"), () => C().api("cancel_item", { item: this.name }).then((it) => { C().toast(__("Cancelled.")); this.apply(it); this.render(); })),
				savecaption: () => this.saveToLibrary(__("Save this caption"), (name) => C().api("save_template", { name, kind: "caption", body: this.input(this.active).caption.trim(), channels: [this.active], language: this.language })),
				savetags: () => this.saveToLibrary(__("Save these hashtags"), (name) => C().api("save_hashtag_set", { name, tags: R().tagList(this.input(this.active).hashtags), channel: this.active, language: this.language })),
				duplicate: () => C().api("duplicate_item", { item: this.name }).then((it) => { C().toast(__("A copy was made.")); frappe.set_route("content-studio", it.name); }),
			}[a];
			if (run) Promise.resolve(run()).catch((err) => { if (err && err.message !== "title") { /* the server explained it */ } });
		}

		// Ask for a name, then save a caption or hashtag set into the library (the Library page lists it).
		saveToLibrary(title, send) {
			const d = new frappe.ui.Dialog({ title, fields: [{ fieldtype: "Data", fieldname: "name", label: __("Give it a name"), reqd: 1, default: (this.title || "").slice(0, 60) }],
				primary_action_label: __("Save"),
				primary_action: (v) => { d.hide(); Promise.resolve(send(v.name)).then(() => C().toast(__("Saved to your library."))).catch(() => {}); } });
			d.show();
		}

		confirm(title, message, label, done, withWhere) {
			const where = withWhere ? this.whereHtml() : "";
			const d = new frappe.ui.Dialog({ title, fields: [{ fieldtype: "HTML", fieldname: "m", options: `${where}<p>${e(message)}</p>` }], primary_action_label: label,
				primary_action: () => { d.hide(); this.busy = true; Promise.resolve(done()).catch(() => {}).then(() => { this.busy = false; }); } });
			d.show();
		}

		approve() {
			const needsRead = !!(this.item && this.item.ai_generated && !this.item.human_reviewed);
			const d = new frappe.ui.Dialog({
				title: __("Approve this version?"),
				fields: [{ fieldtype: "HTML", fieldname: "m", options: `${this.whereHtml()}<p>${e(__("You are approving these exact words, pictures, link and channels. If anyone changes them later, the approval is cleared."))}</p>` },
					{ fieldtype: "Small Text", fieldname: "comment", label: __("Comment (optional)") }]
					.concat(needsRead ? [{ fieldtype: "Check", fieldname: "reviewed", label: __("I have read it and checked it"), reqd: 1 }] : []),
				primary_action_label: __("Approve"),
				primary_action: (v) => {
					d.disable_primary_action();
					C().api("approve_item", { item: this.name, revision: Number((this.item && this.item.revision) || 1), comment: v.comment || "", reviewed: v.reviewed ? 1 : 0 }).then((it) => { d.hide(); C().toast(__("Approved.")); this.apply(it); this.render(); }).catch(() => d.enable_primary_action());
				},
			});
			d.show();
		}

		schedule() {
			const d = new frappe.ui.Dialog({
				title: __("When should it go out?"),
				fields: [{ fieldtype: "HTML", fieldname: "m", options: this.whereHtml() }, { fieldtype: "Data", fieldname: "when", label: __("Date and time"), reqd: 1, description: __("Year-month-day hour:minute, for example 2026-12-20 09:00"), default: this.planned || "" }],
				primary_action_label: __("Schedule it"),
				primary_action: (v) => {
					const ok = window.rsa_content_cal.check(C().parse(v.when));
					if (!ok.ok) { frappe.msgprint(ok.message); return; }
					d.disable_primary_action();
					C().api("schedule_item", { item: this.name, when: ok.iso }).then((it) => { d.hide(); C().toast(__("Scheduled.")); this.apply(it); this.render(); }).catch(() => d.enable_primary_action());
				},
			});
			d.show();
		}

		// ---------------------------------------------------------------- checks and AI
		check() {
			return C().api("check_tone", { item: this.name }).then((r) => {
				this.findings = r || { findings: [] }; this.ack = false; this.paintFindings(); this.paintActions();
			}).catch((err) => this.aiError(err));
		}

		aiError(err) {
			if (C().isAiLimit(err)) { this.aiOff = true; this.paintAi(); this.paintEditor(); this.paintActions(); return; }
			this.slot("findings").html(C().failure(err, "data-retrycheck"));
		}

		ai(kind) {
			if (kind === "repurpose") return this.repurpose();
			this.busy = true;
			const run = kind === "tags"
				? () => C().api("suggest_hashtags", { channel: this.active, topic: [this.title, this.input(this.active).caption].filter(Boolean).join(". ").slice(0, 1000), language: this.language }).then((r) => {
					const tags = R().tagList((r && (r.hashtags || r.tags)) || []);
					if (tags.length) { const d = this.drafts[this.active]; d.hashtags = R().tagList(d.hashtags.split(/[\s,]+/).concat(tags)).join(" "); this.touch(false); this.paintEditor(); }
					else C().toast(__("No hashtags to suggest yet."), "orange");
				})
				: () => C().api("generate_variants", { item: this.name, channels: this.channels }).then((r) => this.takeVariants(r));
			return this.saved(run).catch((err) => { if (err && err.message !== "title") this.aiError(err); }).then(() => { this.busy = false; });
		}

		takeVariants(r) {
			const list = (r && (r.variants || r.items)) || [];
			list.forEach((v) => { (this.suggest[v.channel] = this.suggest[v.channel] || []).push(v); });
			this.paintEditor();
			if (!list.length) C().toast(__("The AI had nothing to suggest. Try adding a few more words about the post."), "orange");
		}

		repurpose() {
			const d = new frappe.ui.Dialog({
				title: __("Start from a web page or text"),
				fields: [
					{ fieldtype: "HTML", fieldname: "m", options: `<p>${e(__("Paste the text, or the address of a web page. The AI writes a post for each channel you chose. Nothing is posted."))}</p>` },
					{ fieldtype: "Data", fieldname: "url", label: __("Web page address") },
					{ fieldtype: "Small Text", fieldname: "text", label: __("Or paste text") },
				],
				primary_action_label: __("Write the posts"),
				primary_action: (v) => {
					if (!v.url && !v.text) { frappe.msgprint(__("Add a web address or some text.")); return; }
					d.disable_primary_action();
					const send = () => C().api("repurpose", { url: v.url || "", source_text: v.text || "", channels: this.channels, language: this.language });
					this.saved(send).then((r) => { d.hide(); this.takeVariants(r); }).catch((err) => { d.hide(); this.aiError(err); });
				},
			});
			d.show();
		}

		// ---------------------------------------------------------------- pictures
		// Asking for a new picture, set of slides or video. The first call only asks what it would cost; nothing is made until the
		// person says yes. Every way it can fail ends in a plain card with Try again, never in silence.
		media(kind) {
			if (kind === "library") return this.libraryDialog();
			return this.saved(() => C().api("request_media", { item: this.name, kind, confirm: 0 })).then((r) => {
				if (!r) return;
				if (r.open_page) { this.problem(kind, __("Videos are made in Video Studio. Open it to make this one."), "", r.open_page); return; }
				const est = r.estimate || {};
				if (est.available === false) { this.problem(kind, this.budgetText(est.reason), ""); return; }
				if (r.job_id) { this.startJob(kind, r.job_id); return; }
				this.costDialog(kind, est);
			}).catch((err) => this.mediaFailed(kind, err));
		}

		budgetText(reason) {
			const text = String(reason || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
			return text && text.length <= 200 && !/traceback|exception|\.py\b/i.test(text) ? text
				: __("Your picture budget is used up for now. Ask a manager to raise it, or add a picture from your library.");
		}

		costDialog(kind, est) {
			const what = { image: __("a picture"), carousel: __("a set of slides"), video: __("a video") }[kind] || __("a picture");
			const cost = est && Number(est.estimated_cost) > 0 ? __("It will cost about {0} {1}.", [Number(est.estimated_cost).toFixed(2), est.currency || "USD"]) : __("It uses your AI allowance.");
			this.confirm(__("Ask for {0}?", [what]), `${cost} ${__("You look at the result before anything is used. Nothing is posted.")}`, __("Yes, ask for it"),
				() => C().api("request_media", { item: this.name, kind, confirm: 1 }).then((r) => {
					if (r && r.job_id) this.startJob(kind, r.job_id);
					else this.problem(kind, __("It could not be started. Please try again."), kind);
				}).catch((err) => this.mediaFailed(kind, err)));
		}

		startJob(kind, id) {
			this.picJobs = (this.picJobs || []).filter((j) => j.job_id !== id).concat([{ job_id: id, kind, state: "working", pictures: [], notes: [], error: "", tries: 0 }]);
			this.paintPicJobs(); this.pollPics();
		}

		// The request itself was refused: the budget is used up, the AI allowance is used up, or the service did not answer.
		mediaFailed(kind, err) {
			if (err && err.message === "title") return;
			if (C().isAiLimit(err)) { this.aiOff = true; this.paintAi(); this.problem(kind, __("You have used this month’s AI allowance. You can still add a picture from your library."), ""); return; }
			this.problem(kind, C().plainError(err), kind);
		}

		problem(kind, text, retry, page) {
			this.picProblems = (this.picProblems || []).concat([{ id: String(Date.now()) + Math.random(), kind, text, retry, page }]);
			this.paintPicJobs();
		}

		// ---------------------------------------------------------------- a picture being made for this post
		// Requests already made for this post come back with it from the server, so a reload shows them again. A request that was
		// used or put away is remembered in this browser so it does not come back.
		doneIds() { try { return JSON.parse(localStorage.getItem("rsa_ct_picdone") || "[]"); } catch (x) { return []; } }
		markDone(id) {
			try { localStorage.setItem("rsa_ct_picdone", JSON.stringify(this.doneIds().concat([id]).slice(-50))); } catch (x) { /* private window: it may show again after a reload */ }
		}
		restoreJobs(list) {
			const have = {};
			(this.picJobs || []).forEach((j) => { have[j.job_id] = 1; });
			const done = this.doneIds();
			(list || []).forEach((r) => {
				const age = Date.now() - Date.parse(r.requested_at || "");
				if (!r || !r.job_id || have[r.job_id] || done.indexOf(r.job_id) >= 0 || r.kind === "video" || (age > 86400000)) return;
				this.picJobs.push({ job_id: r.job_id, kind: r.kind, state: "working", pictures: [], notes: [], error: "", tries: 0 });
			});
		}
		qualityFailed(j) {
			const q = j.quality;
			return !!q && (q === "failed" || q.passed === false || q.state === "failed" || q.status === "failed");
		}

		picJobsHtml() {
			const retry = (kind) => `<button class="btn btn-xs btn-primary" data-media="${e(kind)}">${e(__("Try again"))}</button>`;
			const problems = (this.picProblems || []).map((p, i) => `<div class="rsa-ct-picjob" role="alert"><div class="rsa-ct-muted">${e(p.text)}</div>
				<div class="rsa-ct-bar">${p.page ? `<button class="btn btn-xs btn-primary" data-go="${e(p.page)}">${e(__("Open Video Studio"))}</button>` : ""}${p.retry ? retry(p.retry) : ""}
				<button class="btn btn-xs btn-default" data-dropproblem="${i}">${e(__("Dismiss"))}</button></div></div>`).join("");
			return problems + (this.picJobs || []).map((j) => {
				const notes = (j.notes || []).length ? `<ul class="rsa-ct-muted">${j.notes.map((n) => `<li>${e(n)}</li>`).join("")}</ul>` : "";
				const pics = (j.pictures || []).map((m) => `<div class="m"><div class="pic">${C().thumb(m, __("New picture"))}</div></div>`).join("");
				const drop = `<button class="btn btn-xs btn-default" data-droppic="${e(j.job_id)}">${e(__("Not this one"))}</button>`;
				if (j.state === "ready" && j.needs_approval) return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(__("Your picture is ready. It needs to be approved before it can go on a post."))}</div><div class="rsa-ct-mediarow">${pics}</div>${notes}
					<div class="rsa-ct-bar"><button class="btn btn-xs btn-primary" data-openapprovals="1">${e(__("Open approvals"))}</button>
					<button class="btn btn-xs btn-default" data-checkpic="${e(j.job_id)}">${e(__("I approved it, check again"))}</button>${drop}</div></div>`;
				if (j.state === "ready") {
					const bad = this.qualityFailed(j);
					return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(j.kind === "carousel" ? __("Your slides are ready. Look at them, then decide.") : __("Your picture is ready. Look at it, then decide."))}</div>
						${bad ? `<div class="rsa-ct-note warn" role="alert">${e(__("The quality check found problems with this one. Look at it closely, or ask for another."))}</div>` : ""}
						<div class="rsa-ct-mediarow">${pics}</div>${notes}
						<div class="rsa-ct-bar"><button class="btn btn-xs ${bad ? "btn-default" : "btn-primary"}" data-usepic="${e(j.job_id)}">${e((j.pictures || []).length > 1 ? __("Use these pictures") : __("Use this picture"))}</button>
						${bad ? retry(j.kind) : ""}${drop}</div></div>`;
				}
				if (j.state === "failed") return `<div class="rsa-ct-picjob" role="alert"><div class="rsa-ct-muted">${e(C().errorText({ message: j.error }) === __("That did not work. Please try again.") ? __("The picture could not be made.") : C().errorText({ message: j.error }))}</div>
					<div class="rsa-ct-bar">${retry(j.kind)}<button class="btn btn-xs btn-default" data-droppic="${e(j.job_id)}">${e(__("Dismiss"))}</button></div></div>`;
				if (j.tries >= 60) return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(__("This is taking longer than usual."))}</div>
					<div class="rsa-ct-bar"><button class="btn btn-xs btn-primary" data-checkpic="${e(j.job_id)}">${e(__("Check again"))}</button>${drop}</div></div>`;
				return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(j.kind === "carousel" ? __("Making your slides. This can take a minute.") : __("Making your picture. This can take a minute."))}</div></div>`;
			}).join("");
		}

		paintPicJobs() { this.slot("picjobs").html(this.picJobsHtml()); }

		pollPics(now) {
			if (this.picTimer) return;
			const tick = () => {
				this.picTimer = null;
				const open = (this.picJobs || []).filter((j) => j.state === "working" && j.tries < 60);
				if (!open.length || !this.$root.closest("body").length) return;
				Promise.all(open.map((j) => { j.tries += 1; return C().api("get_media_request", { item: this.name, job_id: j.job_id }).then((r) => { if (r) Object.assign(j, r, { tries: j.tries }); }).catch(() => {}); }))
					.then(() => { this.paintPicJobs(); if ((this.picJobs || []).some((j) => j.state === "working" && j.tries < 60)) this.picTimer = setTimeout(tick, 4000); });
			};
			this.picTimer = setTimeout(tick, now ? 0 : 3000);
		}

		recheckPic(id) {
			const j = (this.picJobs || []).find((x) => x.job_id === id);
			if (!j) return;
			j.tries = 0;
			C().api("get_media_request", { item: this.name, job_id: id }).then((r) => {
				if (r) Object.assign(j, r, { tries: 0 });
				this.paintPicJobs();
				if (j.state === "working") this.pollPics();
				if (j.needs_approval) C().toast(__("It is still waiting for approval."));
			}).catch(() => { this.picProblems = (this.picProblems || []).concat([{ id: "r" + id, kind: j.kind, text: __("Could not check on it. Please try again."), retry: "" }]); this.paintPicJobs(); });
		}

		usePictures(id) {
			const j = (this.picJobs || []).find((x) => x.job_id === id);
			if (!j || !(j.pictures || []).length || !this.active) return;
			const run = (list) => list.reduce((p, m) => p.then(() => C().api("attach_media", { item: this.name, asset: m.asset, revision: m.revision, channel: this.active })), Promise.resolve());
			this.saved(() => run(j.pictures)).then((it) => {
				this.markDone(id);
				this.picJobs = this.picJobs.filter((x) => x.job_id !== id);
				if (it && it.variants) { const a = this.active; this.apply(it); this.active = a; }
				this.render();
				C().toast(__("Added. If the post was approved, it needs approving again."));
			}).catch((err) => { if (err && err.message === "title") return; this.problem(j.kind, C().plainError(err), ""); });
		}

		libraryDialog() {
			const d = new frappe.ui.Dialog({ title: __("Add from your library"), fields: [{ fieldtype: "HTML", fieldname: "list" }] });
			d.show();
			const $b = $(d.fields_dict.list.wrapper);
			$b.html(C().loading());
			C().api("library", { kind: "", q: "", page: 1 }).then((r) => {
				const rows = ((Array.isArray(r) ? r : (r && (r.rows || r.items)) || [])).map((x) => (x.kind === "media" && x.media ? { asset: x.media.asset, revision: x.media.revision, kind: x.media.asset_type, title: x.title } : x)).filter((x) => x.asset && (x.kind === "image" || x.kind === "video" || x.kind === "carousel"));
				$b.html(rows.length ? `<div class="rsa-ct-grid">${rows.map((x, i) => `<button class="rsa-ct-tilecard" data-pick="${i}" aria-label="${e(x.title || __("Picture"))}"><div class="pic">${C().thumb({ asset: x.asset, revision: x.revision, kind: x.kind === "video" ? "video" : "image" }, x.title)}</div><div class="meta">${e(x.title || "")}</div></button>`).join("")}</div>`
					: C().empty(__("Your library has no approved pictures or videos yet. Make one in Media Studio first.")));
				$b.off("click").on("click", "[data-pick]", (ev) => {
					const x = rows[Number(ev.currentTarget.dataset.pick)];
					d.hide();
					const m = { asset: x.asset, revision: x.revision || 1, kind: x.kind === "video" ? "video" : "image" };
					this.drafts[this.active].media.push(m);
					this.touch(false);
					this.saved(() => C().api("attach_media", { item: this.name, asset: m.asset, revision: m.revision, channel: this.active })).then((it) => { if (it && it.variants) { const a = this.active; this.apply(it); this.active = a; this.render(); } }).catch(() => {});
				});
			}).catch((err) => $b.html(C().failure(err)));
		}
	}
})();
