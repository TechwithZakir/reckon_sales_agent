// Agent Studio: the AI sales team works here; a person only decides.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["sales-agent"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Home"), single_column: true });
		page.add_inner_button(__("Find customers"), () => frappe.set_route("lead-finder"));
		page.add_inner_button(__("Review new leads"), () => frappe.set_route("sales-review"));
		page.add_inner_button(__("Analytics"), () => frappe.set_route("sales-analytics"));
		page.add_inner_button(__("Integrations"), () => frappe.set_route("sales-channels"));
		page.add_inner_button(__("Open CRM"), () => (window.location.href = "/crm"));
		wrapper.studio = new AgentStudio(page);
	};
	frappe.pages["sales-agent"].on_page_show = (wrapper) => wrapper.studio && wrapper.studio.start();
	frappe.pages["sales-agent"].on_page_hide = (wrapper) => wrapper.studio && wrapper.studio.stop();

	const API = "reckon_sales_agent.api_agent_studio.";
	const POLL_MS = 8000;
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const ICONS = {
		Research: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
		Content: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
		Governance: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
		Engagement: '<path d="M4 5h16v11H8l-4 4z"/><path d="M8 9h8M8 12h5"/>',
		Analytics: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
		"Data Quality": '<path d="M4 6h16M4 12h10M4 18h6"/><path d="m15 17 2 2 4-4"/>',
		CRM: '<path d="M4 6h16v12H4z"/><path d="M8 10h8M8 14h5"/>',
		Conversations: '<path d="M3 5h12v8H7l-4 3z"/><path d="M9 16v1h8l4 3V9h-4"/>',
		Meetings: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
		Compliance: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="M9 9l6 6M15 9l-6 6"/>',
		Deals: '<path d="M3 12l4-4 4 4 4-4 6 6"/><path d="M3 20h18"/>',
		Customers: '<circle cx="9" cy="8" r="3"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 4a3 3 0 0 1 0 6M21 20c0-2.6-1.7-4.9-4-5.7"/>',
		Social: '<circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="m8.2 10.8 7.6-3.6M8.2 13.2l7.6 3.6"/>',
		spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>',
	};
	const icon = (name, size = 18) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor"
		stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.spark}</svg>`;
	// Where each agent's work lives; the first link is the one on the card.
	const AGENT_LINKS = {
		Research: [["Lead Finder", "lead-finder"], ["Review new leads", "sales-review"]],
		"Data Quality": [["Review new leads", "sales-review"], ["All leads", ["List", "Sales Prospect"]]],
		Content: [["Message templates", "sales-templates"], ["Campaigns", "campaign-studio"]],
		Governance: [["Messages sent", ["List", "Sales Outreach Message"]], ["Campaigns", "campaign-studio"]],
		Engagement: [["Campaigns", "campaign-studio"], ["Automations", "automation-studio"]],
		Conversations: [["Inbox", "sales-inbox"], ["Channels", "sales-channels"]],
		Meetings: [["Meetings", "sales-meetings"]],
		Social: [["Social posts", ["List", "Sales Social Post"]], ["Signup forms", "capture-studio"]],
		Compliance: [["Do-not-contact list", ["List", "Sales Suppression Entry"]], ["Messages sent", ["List", "Sales Outreach Message"]]],
		Deals: [["Deals in CRM", "/crm/deals"], ["Campaigns", "campaign-studio"]],
		Customers: [["Customer audiences", "campaign-studio"], ["Open CRM", "/crm"]],
		Analytics: [["Analytics", "sales-analytics"], ["Campaigns", "campaign-studio"]],
		CRM: [["Open CRM", "/crm"], ["Deals in CRM", "/crm/deals"]],
	};
	const AGENT_ABOUT = {
		Research: "Searches your chosen sources, researches each business and scores how well it fits.",
		"Data Quality": "Cleans phone numbers, merges duplicates and flags bounced emails.",
		Content: "Drafts campaign messages using only facts you approved.",
		Governance: "Makes sure a person approves launches and that sending stays within limits.",
		Engagement: "Runs your sequences, call tasks and follow-ups.",
		Conversations: "Reads replies on every channel and drafts answers for you to approve.",
		Meetings: "Proposes times, books meetings and sends reminders.",
		Social: "Writes posts for your pages and publishes the ones you approve.",
		Compliance: "Enforces opt-outs and calling hours on every message.",
		Deals: "Spots stuck deals and drafts proposals to move them on.",
		Customers: "Finds customers who are due to re-order or growing.",
		Analytics: "Measures pilots and recommends what to change.",
		CRM: "Keeps CRM deals moving with next steps and summaries.",
	};
	const STATUS = { working: __("Working"), needs_you: __("Needs you"), idle: __("Idle") };
	const ACTIONS = {
		autopilot_run: __("Autopilot run"), autopilot_on: __("Autopilot switched on"), autopilot_off: __("Autopilot switched off"),
		market_onboarding_started: __("Started reading your website"), market_profile_filled: __("Filled in your business profile"),
		market_profile_failed: __("Could not read your website"), market_research_started: __("Started market research"),
		market_brief_ready: __("Market brief ready"), market_brief_approved: __("Segments chosen"),
		discovery_queued: __("Lead search queued"), discovery_completed: __("Lead search finished"),
		research_done: __("Researched a lead's website"), research_partial: __("Researched a lead's website"),
		qualified: __("Scored a lead"), prospect_auto_approved: __("Approved a strong lead"), prospect_approved: __("Lead approved"),
		prospect_rejected: __("Lead rejected"), crm_synced: __("Added a lead to the CRM"), website_found: __("Found a lead's website"),
		content_sequence_written: __("Wrote a campaign"), campaign_submitted: __("Campaign ready for approval"),
		campaign_approved: __("Campaign approved"), campaign_paused: __("Campaign paused"), message_approved: __("Message approved"),
		reply_question: __("Classified a reply: question"), reply_interested: __("Classified a reply: interested"),
		reply_escalated: __("Handed a question to a person"), reply_answer_drafted: __("Drafted an answer"),
		reply_answered: __("Answered a question"), reply_complaint: __("Complaint: needs a person"), pilot_measured: __("Measured a pilot"),
		prospect_triaged: __("Judged a lead"), targeting_learned: __("Learned from your decisions"),
		contact_found: __("Found a business email"), contact_not_found: __("No email on the website"),
		call_task_done: __("Call done"), call_interested: __("Call: interested"), call_callback: __("Call: call back"),
		call_not_interested: __("Call: not interested"), call_wrong_number: __("Call: wrong number"),
		call_no_answer: __("Call: no answer"), digest_manager: __("Sent the daily digest"),
		digest_caller: __("Sent today's calls"), chat_received: __("A lead wrote in a chat"), comment_received: __("A buying comment on a post"),
		reply_auto_answered: __("Answered a chat at once"), fast_answers_set: __("Fast answers changed"),
		deals_coached: __("Coached stuck deals"), forecast_ready: __("Forecast ready"), proposal_drafted: __("Drafted a proposal"),
		compliance_enforced: __("Applied do-not-contact"), signals_recheck: __("Re-checked leads for signals"),
		competitors_checked: __("Checked competitors"), customer_checkins: __("Found customers to call"),
		call_summarized: __("Summarised a call"), meta_lead_ads_received: __("New Meta ad lead"),
		linkedin_lead_gen_received: __("New LinkedIn ad lead"),
		leadcapture_switched_on: __("Switched on the Chrome extension"), leadcapture_switched_off: __("Switched off the Chrome extension"),
		library_deleted: __("Deleted a content library"),
		social_connected: __("Connected social accounts"), reply_drafted_omni: __("Drafted a reply"),
		content_created: __("Created a post"),
		content_edited: __("Edited a post"),
		content_media_requested: __("Asked for a picture for a post"),
		content_submitted: __("Sent a post for approval"),
		content_sent_back: __("Sent a post back for changes"),
		content_approved: __("Approved a post"),
		content_cancelled: __("Cancelled a post"),
		content_duplicated: __("Copied a post"),
		content_marked_posted: __("Marked a post as posted"),
		content_rescheduled: __("Moved a post to a new time"),
		content_scheduled: __("Scheduled a post"),
		content_published_now: __("Posted now"),
		content_ideas_saved: __("Saved content ideas"),
		content_template_saved: __("Saved a post template"),
		content_library_copied: __("Copied a content library"),
		content_checked: __("Checked campaign messages"),
		campaign_created: __("Created a campaign"),
		campaign_needs_approval: __("A campaign needs your approval"),
		meeting_booked: __("Booked a meeting"),
		meeting_proposed: __("Proposed meeting times"),
		extension_token_issued: __("Connected a computer to the Chrome extension"),
		extension_token_revoked: __("Disconnected a computer from the Chrome extension"),
		prospect_merged: __("Merged two leads"),
		prospect_merge_undone: __("Undid a lead merge"),
		social_approved: __("Approved a social post"),
		social_published: __("Published a social post"),
		social_submitted: __("Sent a social post for approval"),
		conversation_deleted: __("Deleted a conversation"),
		contact_erased: __("Erased a contact's data"),
		capture_notified: __("Sent a lead capture summary"),
		message_auto_approved: __("Approved a message by your rules"),
		crm_proposed: __("Proposed a CRM change"),
		crm_decided: __("Decided a CRM change"),
		crm_automatic: __("Changed the CRM by your rules"),
		qualification_overridden: __("Changed a lead's score by hand"),
		reply_sent_by_person: __("A person sent a reply"),
		market_research_ready: __("Market research is ready"),
		data_quality_cleaned: __("Cleaned lead data"),
		enrichment_applied: __("Added details to a lead"),
		automation_paused: __("Paused an automation"),
		automation_switched_on: __("Switched on an automation"),
		call_started: __("Started a call"),
		discovery_query_failed: __("A lead search failed"),
		discovery_query_retried: __("A lead search was tried again"),
	};
	const label = (a) => ACTIONS[a] || __((a || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()));
	const plain = (html) => $("<div>").html(html || "").text();
	// Each agent's colour, from the CSS variable named after it ("Data Quality" -> --Data-Quality).
	const tint = (agent) => `style="background: var(--${String(agent || "Governance").replace(/[^A-Za-z]+/g, "-")}, var(--Governance))"`;

	class AgentStudio {
		constructor(page) {
			this.page = page;
			this.$root = $('<div class="ags"></div>').appendTo(page.main);
			this.inboxKey = null;
		}

		call(method, args) {
			return frappe.xcall(API + method, args || {});
		}

		start() {
			this.stop();
			// Until setup is complete, a shortcut to the guided setup sits in the header.
			frappe.xcall("reckon_sales_agent.api_setup.status").then((s) => {
				this.setup = s.progress;
				if (this.data) this.render_hero(this.data);
			}).catch(() => {});
			this.refresh();
		}

		stop() {
			clearTimeout(this.timer);
			this.timer = null;
		}

		refresh() {
			return this.call("state").then((s) => {
				this.data = s;
				this.render();
			}).finally(() => {
				clearTimeout(this.timer);
				this.timer = setTimeout(() => this.refresh(), POLL_MS);
			});
		}

		// A section that folds away, remembering whether it was left open.
		section(id, title, inner, cls = "") {
			let open = true;
			try { open = localStorage.getItem(`ags_open_${id}`) !== "0"; } catch (err) { /* private window */ }
			return `<details class="ags-sec ${cls}" data-sec="${id}" ${open ? "open" : ""}><summary>${e(title)}<span class="ags-sec-count" data-count></span></summary>
				<div class="ags-sec-body">${inner}</div></details>`;
		}

		// A list with search, sort and pages. The toolbar is built once per host, so a refresh only swaps the rows and
		// never takes the typing away. items: [{ html, text, ... }]; sorts: [[label, compare]].
		listing(id, $host, items, opts = {}) {
			const views = (this.views = this.views || {});
			const v = (views[id] = views[id] || { q: "", sort: 0, page: 1, size: opts.size || 10 });
			const sorts = opts.sorts || [];
			if (!$host.data("ags-built")) {
				$host.data("ags-built", true).html(`
					${opts.chips || opts.views ? '<div class="ags-chipbar"><div class="ags-chips"></div><div class="ags-views"></div></div>' : ""}
					<div class="ags-tools"><input type="search" class="form-control input-xs ags-q" placeholder="${__("Search")}" value="${e(v.q)}" aria-label="${__("Search")}">
						${sorts.length ? `<select class="form-control input-xs ags-sortby" aria-label="${__("Sort")}">${sorts.map((x, i) => `<option value="${i}" ${i === v.sort ? "selected" : ""}>${e(x[0])}</option>`).join("")}</select>` : ""}
						<select class="form-control input-xs ags-size" aria-label="${__("Rows per page")}">${[...new Set([5, 10, 25, 50, v.size])].sort((x, y) => x - y).map((n) => `<option value="${n}" ${n === v.size ? "selected" : ""}>${__("{0} per page", [n])}</option>`).join("")}</select></div>
					<div class="ags-items ${opts.cls || ""}"></div>
					<div class="ags-pager"><span class="ags-muted ags-info"></span><span class="ags-pages"></span></div>`);
				$host.on("input", ".ags-q", (ev) => { v.q = ev.currentTarget.value; v.page = 1; this.paint_listing($host, id); });
				$host.on("change", ".ags-sortby", (ev) => { v.sort = Number(ev.currentTarget.value); v.page = 1; this.paint_listing($host, id); });
				$host.on("change", ".ags-size", (ev) => { v.size = Number(ev.currentTarget.value) || 10; v.page = 1; this.paint_listing($host, id); });
				$host.on("click", ".ags-pg:not([disabled])", (ev) => { v.page = Number(ev.currentTarget.dataset.page); this.paint_listing($host, id); });
				$host.on("click", ".ags-chip", (ev) => { v.chip = ev.currentTarget.dataset.chip; v.page = 1; this.paint_listing($host, id); });
				$host.on("click", ".ags-view", (ev) => {
					v.view = ev.currentTarget.dataset.view;
					try { localStorage.setItem(`ags_view_${id}`, v.view); } catch (err) { /* private window */ }
					this.paint_listing($host, id);
				});
			}
			if (v.view == null) {
				try { v.view = localStorage.getItem(`ags_view_${id}`) || "cards"; } catch (err) { v.view = "cards"; }
			}
			$host.data("ags-items", items).data("ags-opts", opts);
			this.paint_listing($host, id);
		}

		page_buttons(page, pages) {
			if (pages <= 1) return "";
			const near = [...new Set([1, pages, page - 1, page, page + 1])].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
			let last = 0;
			const name = (label, to) => (label === "‹" ? __("Previous page") : label === "›" ? __("Next page") : __("Page {0}", [to]));
			const btn = (label, to, extra = "") => `<button type="button" class="btn btn-xs btn-default ags-pg ${extra}" data-page="${to}" aria-label="${name(label, to)}" ${to === page && label !== "‹" && label !== "›" ? 'aria-current="page"' : ""} ${extra.includes("off") ? "disabled" : ""}>${label}</button>`;
			return btn("‹", page - 1, page === 1 ? "off" : "")
				+ near.map((n) => { const gap = n - last > 1 ? '<span class="ags-gap">…</span>' : ""; last = n; return gap + btn(n, n, n === page ? "btn-primary" : ""); }).join("")
				+ btn("›", page + 1, page === pages ? "off" : "");
		}

		// The records inside one ask card: the latest five, then pages. rows are html strings; after($rows) binds
		// the row buttons again after every page change.
		paged($slot, key, rows, after, size = 5) {
			this.views = this.views || {};
			const st = (this.views[`ask_${key}`] = this.views[`ask_${key}`] || { page: 1 });
			const $m = $(`<div class="ags-mini"><div class="ags-rows"></div><div class="ags-pager"><span class="ags-muted ags-info"></span><span class="ags-pages"></span></div></div>`).appendTo($slot);
			const paint = () => {
				const pages = Math.max(1, Math.ceil(rows.length / size));
				st.page = Math.min(Math.max(1, st.page), pages);
				const from = (st.page - 1) * size;
				const $r = $m.find(".ags-rows").html(rows.slice(from, from + size).join(""));
				$m.find(".ags-info").text(rows.length > size ? __("{0}–{1} of {2}", [from + 1, Math.min(from + size, rows.length), rows.length]) : "");
				$m.find(".ags-pages").html(this.page_buttons(st.page, pages));
				if (after) after($r);
			};
			$m.on("click", ".ags-pg:not([disabled])", (ev) => { st.page = Number(ev.currentTarget.dataset.page); paint(); });
			paint();
		}

		paint_listing($host, id) {
			const v = this.views[id];
			const items = $host.data("ags-items") || [];
			const opts = $host.data("ags-opts") || {};
			const q = v.q.trim().toLowerCase();
			let rows = q ? items.filter((it) => String(it.text || "").toLowerCase().includes(q)) : items.slice();
			if (opts.chips) {
				// Counts follow the search; the chosen chip narrows what is listed.
				const chip = v.chip || opts.chips[0][0];
				$host.find(".ags-chips").html(opts.chips.map(([key, name, test]) => `<button type="button" class="ags-chip ${key === chip ? "on" : ""}" data-chip="${key}">${e(name)}
					<b>${rows.filter(test).length}</b></button>`).join(""));
				const active = opts.chips.find((c) => c[0] === chip) || opts.chips[0];
				rows = rows.filter(active[2]);
			}
			if (opts.views) {
				$host.find(".ags-views").html([["cards", __("Cards")], ["compact", __("List")]].map(([key, name]) =>
					`<button type="button" class="ags-view ${v.view === key ? "on" : ""}" data-view="${key}" aria-pressed="${v.view === key}">${e(name)}</button>`).join(""));
				$host.find(".ags-items").toggleClass("compact", v.view === "compact");
			}
			const sort = (opts.sorts || [])[v.sort];
			if (sort && sort[1]) rows.sort(sort[1]);
			const pages = Math.max(1, Math.ceil(rows.length / v.size));
			v.page = Math.min(Math.max(1, v.page), pages);
			const from = (v.page - 1) * v.size;
			const slice = rows.slice(from, from + v.size);
			$host.find(".ags-items").html(slice.length ? slice.map((it) => it.html).join("")
				: `<div class="ags-empty">${q ? __("Nothing matches your search.") : (opts.empty || __("Nothing here yet."))}</div>`);
			$host.find(".ags-info").text(rows.length ? __("{0}–{1} of {2}", [from + 1, from + slice.length, rows.length]) : __("0 rows"));
			$host.find(".ags-pages").html(this.page_buttons(v.page, pages));
			if (opts.after) opts.after($host.find(".ags-items"), slice);
			$host.find(".ags-tools").toggle(!opts.hide_tools_under || items.length > opts.hide_tools_under);
			$host.closest("details").find("[data-count]").first().text(items.length ? ` ${items.length}` : "");
		}

		// ---------------------------------------------------------------- layout
		render() {
			const s = this.data;
			if (!this.$root.children().length) {
				// What needs a person comes first; the thirteen agents are one click away, not the first thing seen.
				// The pipeline comes first, then the agents, then the two lists side by side. Every section folds away, and
				// stays folded (or open) the next time.
				this.$root.html(`<div class="ags-hero"></div>
					${this.section("pipeline", __("Your pipeline at a glance"), '<div class="ags-funnel"></div>')}
					<div class="ags-setup"></div>
					<div class="ags-limits"></div>
					${this.section("agents", __("See what each AI agent is doing"), '<div class="ags-lanes-host"></div>', "ags-agents")}
					<div class="ags-cols">
						<div class="ags-col">${this.section("needs", __("Needs you today"), '<div class="ags-inbox"></div>', "ags-needs")}</div>
						<div class="ags-col">
							${this.section("calls", __("Calls and follow-ups"), '<div class="ags-calls"></div>', "ags-callsec")}
							${this.section("activity", __("Live activity"), '<div class="ags-feed"></div>', "ags-activity")}
						</div>
					</div>`);
				if (window.rsa_limits) window.rsa_limits.mount(this.$root.find(".ags-limits"), ["capture", "ai", "sending"]);
				this.$root.on("toggle", "details.ags-sec", (ev) => {
					try { localStorage.setItem(`ags_open_${ev.currentTarget.dataset.sec}`, ev.currentTarget.open ? "1" : "0"); } catch (err) { /* private window */ }
				});
			}
			this.render_hero(s);
			this.render_setup(s);
			this.render_lanes(s);
			this.render_conv_auto(s);
			this.render_funnel(s);
			this.render_feed(s);
			// Re-draw the inbox only when its content changed, so ticks and typing survive the poll.
			const key = JSON.stringify(s.asks.map((a) => [a.key, a.ref, a.detail, (a.messages || []).length,
				(a.prospects || []).map((p) => p.name + (p.ai_triage_verdict || "")), a.ai_counts]));
			if (key !== this.inboxKey) {
				this.inboxKey = key;
				this.render_inbox(s);
			}
		}

		render_hero(s) {
			const ap = s.autopilot;
			const pill = (cls, text) => `<span class="ags-pill ${cls}"><span class="dot"></span>${e(text)}</span>`;
			this.$root.find(".ags-hero").html(`
				<div><h2>${__("Your AI sales team")}</h2>
					<p>${__("{0} agents find, research, write, talk to leads and follow up. You only approve what goes out.", [s.lanes.length])}</p></div>
				<div class="ags-pills">
					${pill(ap.enabled ? "ok" : "", ap.enabled ? __("Autopilot on") : __("Autopilot off"))}
					${pill(s.ai ? "ok" : "warn", (s.ai ? __("AI on") : __("AI off")) + (s.ai_label ? ` · ${s.ai_label}` : ""))}
					${s.kill_switch ? pill("bad", __("Kill switch on")) : pill(s.outbound_enabled ? "ok" : "warn",
						s.outbound_enabled ? __("Sending live") : __("Dry run: nothing is sent"))}
					${ap.last_run ? pill("", __("Last run {0}", [frappe.datetime.prettyDate(ap.last_run)])) : ""}
					${this.setup != null && this.setup < 100 ? `<button class="btn btn-default btn-sm ags-finish">${__("Finish setup ({0}%)", [this.setup])}</button>` : ""}
					<button class="btn btn-default btn-sm ags-digest">${__("Send me today's digest")}</button>
					${s.can_manage ? `<button class="btn btn-primary btn-sm ags-run">${icon("spark", 14)} ${__("Run agents now")}</button>` : ""}
				</div>`);
			this.$root.find(".ags-finish").on("click", () => frappe.set_route("sales-setup"));
			this.$root.find(".ags-digest").on("click", (ev) => {
				$(ev.currentTarget).prop("disabled", true);
				this.call("act", { action: "send_digest", args: "{}" }).then((r) => frappe.show_alert({
					message: r.manager || r.caller ? __("Digest sent to your email and notifications") : __("No digest for you today"),
					indicator: r.manager || r.caller ? "green" : "blue" }))
					.finally(() => $(ev.currentTarget).prop("disabled", false));
			});
			this.$root.find(".ags-run").on("click", (ev) => {
				$(ev.currentTarget).prop("disabled", true);
				this.call("run_now").then(() => frappe.show_alert({ message: __("The agents are on it."), indicator: "green" }))
					.finally(() => setTimeout(() => this.refresh(), 2500));
			});
		}

		// Onboarding (one line) and the autopilot switch.
		render_setup(s) {
			const el = this.$root.find(".ags-setup");
			const onboard = s.asks.find((a) => a.key === "onboard");
			const ap = s.autopilot;
			const sig = JSON.stringify([!!onboard, ap.enabled, s.can_manage]);
			if (sig === this.setupKey) return;
			this.setupKey = sig;
			let html = "";
			if (onboard) {
				html += `<div class="ags-card ags-onboard"><div class="ags-onboard-icon">${icon("spark", 22)}</div><div class="grow">
					<h3>${__("Start with your website")}</h3>
					<p>${__("The Research agent reads your site, fills in your business profile and researches your market. No forms.")}</p>
					<div class="ags-row"><input class="form-control ags-web" placeholder="${__("yourcompany.com")}">
						<input class="form-control ags-note" placeholder="${__("Optional: what you sell, in one sentence")}">
						<button class="btn btn-primary ags-go" ${s.can_manage ? "" : "disabled"}>${__("Start")}</button></div>
					${s.can_manage ? "" : `<div class="ags-muted">${__("Ask a Sales Agent admin or manager to start.")}</div>`}</div></div>`;
			}
			if (s.can_manage && !ap.enabled) {
				html += `<div class="ags-card ags-autopilot"><div class="grow"><h3>${__("Let the agents run on their own")}</h3>
					<p>${__("With autopilot on, the agents research your market, choose the best segments, find leads every week, approve leads that meet your thresholds and write pilot campaigns. Launching a campaign and sending any message always wait for you.")}</p>
					<label class="ags-check"><input type="checkbox" class="ags-consent"> ${__("I agree the agents may use our enabled lead sources and create leads, CRM records and draft campaigns on their own.")}</label></div>
					<button class="btn btn-primary ags-on">${__("Turn on autopilot")}</button></div>`;
			} else if (s.can_manage && ap.enabled) {
				html += `<details class="ags-card ags-tune"><summary>${__("Autopilot settings")}</summary><div class="ags-row">
					<label>${__("Leads per week")} <input type="number" class="form-control ags-weekly" min="5" max="1000" value="${e(ap.weekly_leads)}"></label>
					<label>${__("Approved leads before a campaign")} <input type="number" class="form-control ags-min" min="1" max="200" value="${e(ap.min_prospects)}"></label>
					<label>${__("Auto-approve leads at fit score")} <input type="number" class="form-control ags-fit" min="0" max="100" value="${e(ap.auto_approve_min_fit)}"></label>
					<label class="ags-check"><input type="checkbox" class="ags-segs" ${ap.auto_segments ? "checked" : ""}> ${__("Choose segments automatically")}</label>
					<label>${__("Give calls and follow-ups to (user)")} <input class="form-control ags-assignee" value="${e(ap.task_assignee)}" placeholder="${__("salesperson@yourcompany.com")}"></label>
					<label class="ags-check"><input type="checkbox" class="ags-daily" ${ap.daily_digest ? "checked" : ""}> ${__("Daily digest at 08:00")}</label>
					<label>${__("Also send the manager digest to")} <textarea class="form-control ags-recipients" rows="2" placeholder="${__("one user or email per line")}">${e(ap.digest_recipients)}</textarea></label>
					<label class="ags-check"><input type="checkbox" class="ags-triage" ${ap.ai_triage ? "checked" : ""}> ${__("Let AI decide clear-cut leads")}</label>
					<button class="btn btn-default btn-sm ags-save">${__("Save")}</button>
					<button class="btn btn-default btn-sm ags-off">${__("Turn autopilot off")}</button></div>
					<div class="ags-muted">${__("Qualified leads at or above this score are approved and added to the CRM without you. Leads that score below your review threshold are set aside; approve one in Prospect Review to bring it back.")}</div></details>`;
			}
			el.html(html);
			el.find(".ags-go").on("click", (ev) => {
				const website = el.find(".ags-web").val().trim();
				const note = el.find(".ags-note").val().trim();
				if (!website && !note) return frappe.msgprint(__("Type your website, or a sentence about what you sell."));
				$(ev.currentTarget).prop("disabled", true);
				this.call("onboard", { website, note }).then(() => {
					frappe.show_alert({ message: __("Reading your website…"), indicator: "blue" });
					this.setupKey = null;
					this.refresh();
				}).catch(() => $(ev.currentTarget).prop("disabled", false));
			});
			el.find(".ags-on").on("click", () => {
				if (!el.find(".ags-consent").is(":checked")) return frappe.msgprint(__("Tick the box to confirm first."));
				this.set_autopilot({ enabled: 1, consent: 1 });
			});
			el.find(".ags-off").on("click", () => this.set_autopilot({ enabled: 0 }));
			el.find(".ags-save").on("click", () => this.set_autopilot({
				enabled: 1, weekly_leads: Number(el.find(".ags-weekly").val()), min_prospects: Number(el.find(".ags-min").val()),
				auto_segments: el.find(".ags-segs").is(":checked") ? 1 : 0, min_fit: Number(el.find(".ags-fit").val()),
				ai_triage: el.find(".ags-triage").is(":checked") ? 1 : 0, task_assignee: el.find(".ags-assignee").val().trim(),
				daily_digest: el.find(".ags-daily").is(":checked") ? 1 : 0, digest_recipients: el.find(".ags-recipients").val(),
			}));
		}

		set_autopilot(data) {
			return this.call("set_autopilot", { data: JSON.stringify(data) }).then((r) => {
				frappe.show_alert({ message: r.enabled ? __("Autopilot is on") : __("Autopilot is off"), indicator: r.enabled ? "green" : "orange" });
				this.setupKey = null;
				this.refresh();
			});
		}

		render_conv_auto(s) {
			this.$root.find(".ags-auto").remove();
			this.$root.find(".ags-lanes-host").before(`<label class="ags-auto sch-switch"><input type="checkbox" ${s.conversations_autopilot ? "checked" : ""}><span></span>${__("Conversations on autopilot: the agent answers routine messages on its own, and waits for you on anything unusual")}</label>`);
			this.$root.find(".ags-auto input").on("change", (ev) => this.call("set_conversations_autopilot", { on: ev.currentTarget.checked ? 1 : 0 })
				.then((d) => { this.data = d; this.render(); }));
		}

		render_lanes(s) {
			const rank = { needs_you: 0, working: 1, idle: 2 };
			const done = (l) => l.metrics.reduce((n, [, x]) => n + (Number(x) || 0), 0);
			const $host = this.$root.find(".ags-lanes-host");
			if (!$host.data("ags-lane-events")) {
				$host.data("ags-lane-events", true);
				const agentOf = (ev) => $(ev.currentTarget).closest(".ags-lane").data("agent");
				$host.on("click", ".ags-lane", (ev) => { if (!$(ev.target).closest("a, button, .ags-status").length) this.agent_dialog(agentOf(ev)); });
				$host.on("keydown", ".ags-lane", (ev) => {
					if ((ev.key === "Enter" || ev.key === " ") && ev.target === ev.currentTarget) { ev.preventDefault(); this.agent_dialog(agentOf(ev)); }
				});
				$host.on("click", ".ags-lane-details", (ev) => this.agent_dialog(agentOf(ev)));
				$host.on("click", ".ags-lane-go", (ev) => { ev.preventDefault(); this.go_link(((AGENT_LINKS[agentOf(ev)] || [])[0] || [])[1]); });
				$host.on("click", ".ags-status.needs_you", (ev) => this.show_asks(agentOf(ev)));
			}
			this.listing("lanes", $host, s.lanes.map((l) => ({ l, text: [l.agent, l.title, STATUS[l.status], (l.now || []).join(" ")].join(" "), html: `
				<div class="ags-lane ${e(l.status)}" data-agent="${e(l.agent)}" role="button" tabindex="0" aria-label="${e(__("{0}: open details", [__(l.agent)]))}">
					<div class="ags-lane-head"><span class="ags-lane-icon" ${tint(l.agent)}>${icon(l.agent)}</span>
						<div class="grow"><b>${e(__(l.agent))}</b><div class="ags-muted">${e(l.title)}</div></div>
						<span class="ags-status ${e(l.status)}" ${l.status === "needs_you" ? `role="button" title="${e(__("Show what needs you"))}"` : ""}>${e(STATUS[l.status])}</span></div>
					<div class="ags-lane-now">${l.now.length ? l.now.map((n) => `<div>${l.status === "working" ? '<span class="ags-spin"></span>' : ""}${e(__(n))}</div>`).join("")
						: `<div class="ags-muted">${l.last ? e(label(l.last.action)) + " · " + e(frappe.datetime.prettyDate(l.last.creation)) : __("Nothing yet")}</div>`}</div>
					<div class="ags-metrics">${l.metrics.map(([k, v]) => `<span><b>${e(v)}</b> ${e(__(k))}</span>`).join("")}</div>
					<div class="ags-lane-foot"><button type="button" class="btn btn-default btn-xs ags-lane-details">${__("Details")}</button>
						${(AGENT_LINKS[l.agent] || [])[0] ? `<button type="button" class="btn btn-default btn-xs ags-lane-go">${e(__((AGENT_LINKS[l.agent] || [])[0][0]))} →</button>` : ""}</div>
				</div>` })), {
				cls: "ags-lanes", size: 10, views: true,
				chips: [["all", __("All"), () => true], ["needs_you", __("Needs you"), (it) => it.l.status === "needs_you"],
					["working", __("Working"), (it) => it.l.status === "working"], ["idle", __("Idle"), (it) => it.l.status === "idle"]],
				sorts: [
					[__("Needs you first"), (a, b) => rank[a.l.status] - rank[b.l.status] || a.l.agent.localeCompare(b.l.agent)],
					[__("Agent A–Z"), (a, b) => a.l.agent.localeCompare(b.l.agent)],
					[__("Most work done"), (a, b) => done(b.l) - done(a.l)],
				],
			});
		}

		// Open a place in the desk: a Page or List by name, a path under the CRM app, or a full route.
		go_link(target) {
			if (!target) return;
			if (typeof target === "string" && target.startsWith("/")) window.location.href = target;
			else if (Array.isArray(target)) frappe.set_route(...target);
			else frappe.set_route(target);
		}

		show_asks(agent) {
			const $c = this.$root.find(`.ags-ask[data-agent="${CSS.escape(agent)}"]`).first();
			if (!$c.length) return this.agent_dialog(agent);
			$c.closest("details").prop("open", true);
			$c[0].scrollIntoView({ behavior: "smooth", block: "center" });
			$c.addClass("ags-flash");
			setTimeout(() => $c.removeClass("ags-flash"), 2200);
		}

		// One agent in full: what it does, what it is doing, what waits for you, its latest work and where to go next.
		agent_dialog(agent) {
			const s = this.data || {};
			const l = (s.lanes || []).find((x) => x.agent === agent);
			if (!l) return;
			const asks = (s.asks || []).filter((a) => a.agent === agent && a.key !== "onboard");
			const feed = (s.feed || []).filter((a) => (a.agent || "Governance") === agent).slice(0, 8);
			const dialog = new frappe.ui.Dialog({ title: __(agent), size: "large", fields: [{ fieldname: "body", fieldtype: "HTML" }] });
			const $b = dialog.fields_dict.body.$wrapper;
			$b.html(`<div class="ags">
				<div class="ags-lane-head"><span class="ags-lane-icon" ${tint(agent)}>${icon(agent)}</span>
					<div class="grow"><b>${e(l.title)}</b><div class="ags-muted">${e(__(AGENT_ABOUT[agent] || ""))}</div></div>
					<span class="ags-status ${e(l.status)}">${e(STATUS[l.status])}</span></div>
				<h4>${__("Right now")}</h4>
				<div>${l.now.length ? l.now.map((n) => `<div>${l.status === "working" ? '<span class="ags-spin"></span>' : ""}${e(__(n))}</div>`).join("")
					: `<div class="ags-muted">${l.last ? e(label(l.last.action)) + " · " + e(frappe.datetime.prettyDate(l.last.creation)) : __("Nothing yet")}</div>`}</div>
				<div class="ags-metrics" style="margin-top:10px">${l.metrics.map(([k, v]) => `<span><b>${e(v)}</b> ${e(__(k))}</span>`).join("")}</div>
				${asks.length ? `<h4>${__("Waiting for you")}</h4>${asks.map((a) => `<div class="ags-dlg-ask"><div><b>${e(__(a.title))}</b><div class="ags-muted">${e(__(a.detail || ""))}</div></div>
					<button type="button" class="btn btn-primary btn-xs ags-dlg-show" data-agent="${e(agent)}">${__("Show me")}</button></div>`).join("")}` : ""}
				<h4>${__("Latest work")}</h4>
				${feed.length ? feed.map((a) => `<div class="ags-event"><div class="grow"><div><b>${e(label(a.action))}</b>${a.reference_name ? ` · <a href="/desk/${frappe.router.slug(a.reference_doctype || "")}/${encodeURIComponent(a.reference_name)}">${e(a.reference_name)}</a>` : ""}</div>
					${a.summary ? `<div class="ags-muted ags-clip">${e(__(a.summary))}</div>` : ""}</div><span class="ags-muted ags-when">${e(frappe.datetime.prettyDate(a.creation))}</span></div>`).join("")
					: `<div class="ags-muted">${__("No recent work from this agent.")}</div>`}
				<h4>${__("Go to")}</h4>
				<div class="ags-links">${(AGENT_LINKS[agent] || []).map(([name, target], i) => `<button type="button" class="btn btn-default btn-sm ags-dlg-go" data-i="${i}">${e(__(name))} →</button>`).join("")}</div>
			</div>`);
			$b.on("click", ".ags-dlg-go", (ev) => { dialog.hide(); this.go_link(AGENT_LINKS[agent][Number(ev.currentTarget.dataset.i)][1]); });
			$b.on("click", ".ags-dlg-show", () => { dialog.hide(); setTimeout(() => this.show_asks(agent), 250); });
			dialog.show();
		}

		render_funnel(s) {
			const max = Math.max(1, ...s.funnel.map(([, v]) => v));
			this.$root.find(".ags-funnel").html(s.funnel.map(([k, v]) => `<div class="ags-stage">
				<div class="ags-bar"><div style="height:${Math.max(4, Math.round((100 * v) / max))}%"></div></div>
				<b>${e(v)}</b><span>${e(__(k))}</span></div>`).join(""));
		}

		render_feed(s) {
			const items = s.feed.map((a, i) => ({
				i, a, text: [label(a.action), a.agent, a.reference_name, a.summary].join(" "),
				html: `<div class="ags-event">
				<span class="ags-dot" ${tint(a.agent)} title="${e(__(a.agent || "Governance"))}">${icon(a.agent || "Governance", 13)}</span>
				<div class="grow"><div><b>${e(label(a.action))}</b>${a.reference_name ? ` · <a href="/desk/${frappe.router.slug(a.reference_doctype || "")}/${encodeURIComponent(a.reference_name)}">${e(a.reference_name)}</a>` : ""}</div>
					${a.summary ? `<div class="ags-muted ags-clip">${e(__(a.summary))}</div>` : ""}</div>
				<span class="ags-muted ags-when">${e(frappe.datetime.prettyDate(a.creation))}</span></div>`,
			}));
			this.listing("feed", this.$root.find(".ags-feed"), items, {
				size: 10, empty: __("The agents' work will appear here as it happens."),
				sorts: [
					[__("Newest first"), (x, y) => x.i - y.i],
					[__("Oldest first"), (x, y) => y.i - x.i],
					[__("Agent A–Z"), (x, y) => String(x.a.agent || "").localeCompare(String(y.a.agent || "")) || x.i - y.i],
					[__("Action A–Z"), (x, y) => label(x.a.action).localeCompare(label(y.a.action)) || x.i - y.i],
				],
			});
		}

		// ---------------------------------------------------------------- the Needs-you inbox
		render_inbox(s) {
			const el = this.$root.find(".ags-inbox");
			const asks = s.asks.filter((a) => a.key !== "onboard" && a.key !== "followups");
			// Calls and follow-ups have their own section on the right, next to the live activity.
			const fu = s.asks.find((a) => a.key === "followups");
			const $calls = this.$root.find(".ags-calls").empty();
			this.$root.find(".ags-callsec").toggle(!!fu);
			if (fu) {
				const $c = $(`<div class="ags-ask" data-agent="${e(fu.agent)}"><div class="ags-ask-head"><span class="ags-dot" ${tint(fu.agent)}>${icon(fu.agent, 13)}</span>
					<div class="grow"><b>${e(__(fu.title))}</b><div class="ags-muted">${e(__(fu.detail || ""))}</div></div></div>
					<div class="ags-ask-body"></div></div>`).appendTo($calls);
				this.ask_followups($c.find(".ags-ask-body"), fu);
			}
			const LISTS = ["review", "followups", "deals", "signals", "approve_drafts", "approve_segments", "approve_campaign"];
			const WAITING = ["conversations", "meetings", "hot_recipients"];
			const rank = (a) => (WAITING.includes(a.key) ? 0 : LISTS.includes(a.key) ? 2 : 1);
			const items = asks.map((a, i) => ({ i, a, text: [a.title, a.detail, a.agent].join(" "), html: `<div class="ags-ask-slot" data-i="${i}"></div>` }));
			this.listing("needs", el, items, {
				size: 5, hide_tools_under: 4,
				empty: __("Nothing needs you right now. The agents will ask here when a decision is yours."),
				sorts: [
					// People waiting for an answer and one-click asks come first; the long lists to work through come last.
					[__("Quick actions first"), (x, y) => rank(x.a) - rank(y.a) || x.i - y.i],
					[__("Agent order"), (x, y) => x.i - y.i],
					[__("Title A–Z"), (x, y) => String(x.a.title).localeCompare(String(y.a.title))],
					[__("Agent A–Z"), (x, y) => String(x.a.agent || "").localeCompare(String(y.a.agent || "")) || x.i - y.i],
				],
				after: ($items) => $items.find(".ags-ask-slot").each((_, slot) => {
					const a = asks[Number(slot.dataset.i)];
					const $c = $(`<div class="ags-ask" data-agent="${e(a.agent)}"><div class="ags-ask-head"><span class="ags-dot" ${tint(a.agent)}>${icon(a.agent, 13)}</span>
						<div class="grow"><b>${e(__(a.title))}</b><div class="ags-muted">${e(__(a.detail || ""))}</div></div></div>
						<div class="ags-ask-body"></div></div>`);
					$(slot).replaceWith($c);
					const body = $c.find(".ags-ask-body");
					const fn = this[`ask_${a.key}`];
					if (fn) fn.call(this, body, a);
					else if (["research_market", "start_discovery", "draft_campaign", "auto_review", "ai_triage", "learn_targeting",
						"find_contacts", "compliance"].includes(a.key)) this.ask_do(body, a);
				}),
			});
		}

		act(action, args, done) {
			return this.call("act", { action, args: JSON.stringify(args || {}) }).then((r) => {
				frappe.show_alert({ message: done || __("Done"), indicator: "green" });
				this.inboxKey = null;
				setTimeout(() => this.refresh(), 1200);
				return r;
			});
		}

		ask_do(body, a) {
			if (!this.data.can_manage) return body.html(`<div class="ags-muted">${__("A manager can start this.")}</div>`);
			$(`<button class="btn btn-primary btn-xs">${icon("spark", 12)} ${__("Do it")}</button>`).appendTo(body)
				.on("click", (ev) => {
					$(ev.currentTarget).prop("disabled", true);
					this.act(a.key, a.ref, __("Started; follow it in Live activity."));
				});
		}

		ask_approve_segments(body, a) {
			body.html(`${a.summary ? `<p class="ags-muted">${e(a.summary)}</p>` : ""}${a.segments.map((g) => `
				<label class="ags-seg"><input type="checkbox" value="${e(g.name)}" ${g.priority <= 2 ? "checked" : ""}>
					<div><b>${e(g.segment_name)}</b> <span class="ags-badge">P${e(g.priority)}</span>
					<div class="ags-muted">${e(g.fit_reason || "")}</div>
					<div class="ags-chips">${g.keywords.map((k) => `<span>${e(k)}</span>`).join("")}</div></div></label>`).join("")}
				<button class="btn btn-primary btn-xs ags-keep">${__("Target these segments")}</button>`);
			body.find(".ags-keep").on("click", () => {
				const keep = body.find("input:checked").map((_, x) => x.value).get();
				if (!keep.length) return frappe.msgprint(__("Keep at least one segment."));
				this.act("approve_segments", { brief: a.ref.brief, keep }, __("Segments chosen; the agents start finding leads."));
			});
		}

		ask_approve_campaign(body, a) {
			const c = a.campaign;
			body.html(`<div class="ags-kv"><span>${__("Offer")}</span><b>${e(c.offer || "-")}</b></div>
				<div class="ags-kv"><span>${__("Pilot")}</span><b>${c.pilot ? __("{0}% hold-out, up to {1} leads, {2} a day", [c.holdout, c.pilot_max, c.daily_limit]) : __("No")}</b></div>
				${c.steps.map((st) => `<details class="ags-msg"><summary>${__("Step {0}", [st.step_no])} · ${e(st.channel)} · ${__("day +{0}", [st.delay_days])}
					${st.subject ? ` · <b>${e(st.subject)}</b>` : ""}</summary><pre>${e(st.body)}</pre></details>`).join("")}
				${c.issues.length ? `<div class="ags-warn"><b>${__("The content check found:")}</b><ul>${c.issues.map((i) => `<li>${e(i)}</li>`).join("")}</ul>
					<label class="ags-check"><input type="checkbox" class="ags-ack"> ${__("I have read these and the campaign is accurate.")}</label></div>`
					: `<div class="ags-ok">${__("Content check passed: every claim is in your approved knowledge.")}</div>`}
				<div class="ags-row"><button class="btn btn-primary btn-xs ags-approve">${__("Approve and launch the pilot")}</button>
					<a class="btn btn-default btn-xs" href="/desk/sales-campaign/${encodeURIComponent(c.name)}">${__("Edit")}</a></div>`);
			body.find(".ags-approve").on("click", (ev) => {
				if (c.issues.length && !body.find(".ags-ack").is(":checked")) return frappe.msgprint(__("Confirm you have read the issues."));
				$(ev.currentTarget).prop("disabled", true);
				this.act("approve_campaign", { campaign: c.name, acknowledge_issues: c.issues.length ? 1 : 0 },
					__("Pilot launched; the agents draft the first messages.")).catch(() => $(ev.currentTarget).prop("disabled", false));
			});
		}

		ask_approve_drafts(body, a) {
			body.html(`${a.messages.map((m) => `<label class="ags-draft"><input type="checkbox" value="${e(m.name)}" checked>
				<details class="grow"><summary>${e(m.channel)} → ${e(m.recipient || "")}${m.is_reply ? ` <span class="ags-badge">${__("answer")}</span>` : ""}
					${m.subject ? ` · <b>${e(m.subject)}</b>` : ""}</summary><pre>${e(plain(m.body))}</pre></details></label>`).join("")}
				<div class="ags-row"><button class="btn btn-primary btn-xs ags-ok-msgs">${__("Approve selected")}</button>
				<span class="ags-muted">${this.data.outbound_enabled ? __("Approved messages go out within your daily limit.") : __("Dry run: approved messages are logged, not sent.")}</span></div>`);
			body.find(".ags-ok-msgs").on("click", () => {
				const messages = body.find("input:checked").map((_, x) => x.value).get();
				if (!messages.length) return;
				this.act("approve_messages", { messages }, __("{0} message(s) approved", [messages.length]));
			});
		}

		ask_review(body, a) {
			const ai = a.ai_counts || { approve: 0, reject: 0 };
			body.html(`${ai.approve + ai.reject ? `<div class="ags-bulk">${icon("spark", 14)}
				<div class="grow">${__("The AI suggests approving {0} and setting aside {1}. Leads it is unsure about stay here.", [ai.approve, ai.reject])}</div>
				<button class="btn btn-primary btn-xs ags-accept">${__("Accept the AI's suggestions")}</button></div>` : ""}
				<div class="ags-slot"></div>
				<a class="btn btn-default btn-xs" href="/desk/sales-review">${__("Open the full review")}</a>`);
			const rows = a.prospects.map((p) => `<div class="ags-lead" data-name="${e(p.name)}">
				<div class="grow"><a href="/desk/sales-prospect/${encodeURIComponent(p.name)}"><b>${e(p.business_name)}</b></a>
					<div class="ags-muted">${e([p.city, p.website && p.website.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")].filter(Boolean).join(" · "))}</div>
					${p.ai_triage_verdict ? `<div class="ags-ai ${e(p.ai_triage_verdict)}">${icon("spark", 11)} <b>${e(p.ai_business_type || "")}</b>
						${e({ approve: __("looks like a fit"), reject: __("looks like a misfit"), unsure: __("unsure") }[p.ai_triage_verdict])}
						(${Math.round((p.ai_triage_confidence || 0) * 100)}%): ${e(p.ai_triage_reason || "")}</div>` : ""}</div>
				<span class="ags-score" title="${__("Fit: how well they match your ideal customer. Chance: how likely they are to buy. Match: how sure we are this is the right business.")}"><b>${__("Fit")}</b> ${Math.round(p.fit_score || 0)} · <b>${__("Chance")}</b> ${Math.round(p.deal_probability || 0)}% · <b>${__("Match")}</b> ${Math.round(p.identity_confidence || 0)}%</span>
				<button class="btn btn-default btn-xs" data-d="approve">${__("Approve")}</button>
				<button class="btn btn-default btn-xs" data-d="reject">${__("Reject")}</button></div>`);
			body.find(".ags-accept").on("click", (ev) => frappe.confirm(
				__("Approve {0} lead(s) and add them to the CRM, and set aside {1}? You can reverse any of them in Prospect Review.", [ai.approve, ai.reject]),
				() => {
					$(ev.currentTarget).prop("disabled", true);
					this.act("accept_ai", {}).then((r) => frappe.show_alert({
						message: __("{0} approved, {1} set aside", [r.approved, r.rejected]), indicator: "green" }));
				}));
			this.paged(body.find(".ags-slot"), "review", rows, ($r) => $r.find(".ags-lead button").on("click", (ev) => {
				const row = $(ev.currentTarget).closest(".ags-lead");
				row.find("button").prop("disabled", true);
				this.act("review", { prospects: [row.data("name")], decision: ev.currentTarget.dataset.d },
					ev.currentTarget.dataset.d === "approve" ? __("Approved and added to the CRM") : __("Rejected"));
			}));
		}

		ask_followups(body, a) {
			// CRM tasks carry a datetime; the date is enough (live test: "due 27-10-2026 00:00:00").
			const due = (d) => (d ? " · " + __("due {0}", [frappe.datetime.str_to_user(String(d).slice(0, 10))]) : "");
			// A call's outcome decides the next step (CRM lead and demo task, callback, retry or stop).
			const OUTCOMES = [["interested", __("Interested")], ["callback", __("Call back")], ["no_answer", __("No answer")],
				["not_interested", __("Not interested")], ["wrong_number", __("Wrong number")]];
			const outcomeButtons = (doctype, name) => `<div class="ags-outcomes" data-doctype="${e(doctype)}" data-task="${e(name)}">
				${OUTCOMES.map(([k, l]) => `<button class="btn btn-default btn-xs" data-outcome="${k}">${e(l)}</button>`).join("")}</div>`;
			// A salesperson sees their own calls first; managers see the whole team (each row says whose it is).
			if (this.onlyMine == null) this.onlyMine = !this.data.can_manage;
			const mine = (who) => !this.onlyMine || who === a.me;
			const todos = (a.todos || []).filter((t) => mine(t.assignee));
			const crmTasks = (a.tasks || []).filter((t) => mine(t.assigned_to));
			const calls = todos.map((t) => `<div class="ags-lead ags-call" data-todo="${e(t.name)}"><div class="grow"><details>
				<summary><b>${e(t.business || t.prospect)}</b>
					${t.phone ? ` · <a href="tel:${e(t.phone)}" title="${__("Call")}">${e(t.phone)}</a>` : ""}
					<span class="ags-muted">${e(due(t.due_date))} · ${e(t.assignee || "")}</span></summary>
				<pre>${e(t.script)}</pre></details>
				${t.is_call && this.data.office_phone && t.phone ? `<button class="btn btn-xs btn-default ags-dial" data-p="${e(t.prospect)}">${__("Call via office phone")}</button>` : ""}
				${t.is_call ? outcomeButtons("ToDo", t.name) : ""}</div>
				${t.is_call ? "" : `<button class="btn btn-default btn-xs ags-done">${__("Mark done")}</button>`}</div>`);
			const tasks = crmTasks.map((t) => `<div class="ags-lead ags-call"><div class="grow"><b>${e(t.title)}</b>
				<div class="ags-muted">${e(t.business || "")}${e(due(t.due_date))}${t.assigned_to ? " · " + e(t.assigned_to) : ""}</div>
				${t.is_call ? outcomeButtons("CRM Task", t.name) : ""}</div>
				<a class="btn btn-default btn-xs" href="/crm/leads/${encodeURIComponent(t.reference_docname)}">${__("Open in CRM")}</a></div>`);
			// Power dialer: ring the next due call, and after each outcome the one after (within calling hours).
			const dialer = this.data.office_phone && (a.todos || []).some((t) => t.is_call)
				? `<div class="ags-dialer">${this.dialing
					? `<span class="ags-spin"></span> ${__("Calling {0}", [e(this.dialing.business)])}
						<button class="btn btn-default btn-xs ags-stop">${__("Stop calling")}</button>`
					: `<button class="btn btn-primary btn-xs ags-start">${__("Start calling")}</button>
						<span class="ags-muted">${__("Rings your phone for each due call in turn; log the outcome to move on.")}</span>`}</div>` : "";
			const toggle = `<label class="ags-check ags-mine"><input type="checkbox" ${this.onlyMine ? "checked" : ""}> ${__("Only my calls and follow-ups")}</label>`;
			body.html(toggle + dialer + '<div class="ags-slot"></div>');
			const callRows = [...calls, ...tasks];
			if (!callRows.length) body.find(".ags-slot").html(`<div class="ags-muted">${this.onlyMine ? __("Nothing assigned to you right now.") : __("Open your ToDo list to see them.")}</div>`);
			body.find(".ags-mine input").on("change", (ev) => { this.onlyMine = ev.currentTarget.checked; this.inboxKey = null; this.render_inbox(this.data); });
			body.find(".ags-start").on("click", () => this.dial_next());
			body.find(".ags-stop").on("click", () => { this.dialing = null; this.inboxKey = null; this.refresh(); });
			if (callRows.length) this.paged(body.find(".ags-slot"), "followups", callRows, ($r) => {
			if (this.dialing) $r.find(`.ags-call[data-todo="${CSS.escape(this.dialing.todo)}"]`).addClass("ags-active").find("details").attr("open", true);
			$r.find(".ags-done").on("click", (ev) => {
				const row = $(ev.currentTarget).closest(".ags-lead");
				$(ev.currentTarget).prop("disabled", true);
				this.act("task_done", { todo: row.data("todo") }, __("Marked done"));
			});
			$r.find(".ags-dial").on("click", (ev) => {
				$(ev.currentTarget).prop("disabled", true);
				frappe.xcall("reckon_sales_agent.api_telephony.call", { prospect: ev.currentTarget.dataset.p })
					.then(() => frappe.show_alert({ message: __("Your phone is ringing; answer to connect the lead."), indicator: "green" }))
					.finally(() => $(ev.currentTarget).prop("disabled", false));
			});
			$r.find(".ags-outcomes button").on("click", (ev) => {
				const box = $(ev.currentTarget).closest(".ags-outcomes");
				const outcome = ev.currentTarget.dataset.outcome;
				const send = (extra) => {
					box.find("button").prop("disabled", true);
					this.act("call_outcome", { doctype: box.data("doctype"), task: box.data("task"), outcome, ...extra },
						{ interested: __("Added to the CRM with a 'book the demo' task"), callback: __("Callback scheduled"),
							no_answer: __("Noted; the agent will retry"), not_interested: __("Noted; the sequence stops"),
							wrong_number: __("Number removed from the lead") }[outcome])
						.then(() => { if (this.dialing && this.dialing.todo === box.data("task")) setTimeout(() => this.dial_next(), 2500); })
						.catch(() => box.find("button").prop("disabled", false));
				};
				if (outcome === "callback") {
					frappe.prompt([{ fieldname: "callback_on", fieldtype: "Date", label: __("Call back on"), reqd: 1,
						default: frappe.datetime.add_days(frappe.datetime.get_today(), 1) },
					{ fieldname: "note", fieldtype: "Small Text", label: __("Note (what they said)") }],
					(v) => send(v), __("Call back"), __("Schedule"));
				} else if (outcome === "interested" || outcome === "not_interested") {
					frappe.prompt([{ fieldname: "note", fieldtype: "Small Text", label: __("Note (what they said)") }],
						(v) => send(v), outcome === "interested" ? __("Interested") : __("Not interested"), __("Save"));
				} else {
					send({});
				}
			});
			});
		}

		dial_next() {
			return frappe.xcall("reckon_sales_agent.api_telephony.next_call").then((r) => {
				this.dialing = r || null;
				this.inboxKey = null;
				frappe.show_alert(r ? { message: __("Your phone is ringing: {0}", [r.business]), indicator: "green" }
					: { message: __("No more calls due today."), indicator: "blue" });
				this.refresh();
			}).catch(() => { this.dialing = null; });
		}

		ask_hot_recipients(body) {
			$(`<button class="btn btn-primary btn-xs">${__("Open Campaign Studio")}</button>`).appendTo(body)
				.on("click", () => {
					try { localStorage.setItem("cst_tab", "recipients"); } catch (err) { /* private window */ }
					frappe.set_route("campaign-studio");
				});
		}

		ask_conversations(body) {
			$(`<button class="btn btn-primary btn-xs">${__("Open Conversations")}</button>`).appendTo(body)
				.on("click", () => frappe.set_route("sales-inbox"));
		}

		ask_meetings(body, a) {
			$(`<button class="btn btn-primary btn-xs">${__("Open Meetings")}</button>`).appendTo(body)
				.on("click", () => frappe.set_route("sales-meetings"));
		}

		ask_deals(body, a) {
			const rows = (a.deals || []).map((d) => `<div class="ags-lead"><div class="grow"><b>${e(d.organization)}</b>
				<span class="ags-muted">${e(d.status)} · ${e(d.problem === "overdue" ? __("{0} days past closing date", [d.days]) : __("quiet {0} days", [d.days]))}${d.owner ? " · " + e(d.owner) : ""}</span>
				<div class="ags-muted">${e(d.action)}</div></div>
				<div class="ags-actions">${this.data.can_manage ? `<button class="btn btn-default btn-xs ags-proposal" data-deal="${e(d.name)}">${__("Draft proposal")}</button>` : ""}
				<a class="btn btn-default btn-xs" href="/crm/deals/${encodeURIComponent(d.name)}">${__("Open in CRM")}</a></div></div>`);
			this.paged(body, "deals", rows, ($r) => $r.find(".ags-proposal").on("click", (ev) => {
				$(ev.currentTarget).prop("disabled", true);
				this.act("draft_proposal", { deal: ev.currentTarget.dataset.deal }, __("Proposal drafted as a note on the deal"))
					.catch(() => $(ev.currentTarget).prop("disabled", false));
			}));
		}

		ask_signals(body, a) {
			const rows = a.prospects || [];
			this.paged(body, "signals", rows.map((p) => `<div class="ags-lead"><div class="grow"><a href="/desk/sales-prospect/${encodeURIComponent(p.name)}"><b>${e(p.business_name)}</b></a>
				<span class="ags-muted">${e(p.city || "")} · ${__("buying signals {0} → {1}", [e(p.previous_buying_score), e(p.buying_signal_score)])}</span></div></div>`));
			$(`<button class="btn btn-default btn-xs ags-seen">${__("Seen")}</button>`).appendTo(body);
			body.find(".ags-seen").on("click", () => this.act("signals_seen", { prospects: rows.map((p) => p.name) }, __("Marked as seen")));
		}

		ask_compliance_review(body) {
			$(`<a class="btn btn-default btn-xs" href="/desk/sales-outreach-message?status=Sent">${__("Review sent messages")}</a>`).appendTo(body);
		}

		ask_approve_competitor(body) {
			$(`<a class="btn btn-primary btn-xs" href="/desk/sales-knowledge-item?category=Competitor&status=Draft">${__("Review battlecard facts")}</a>`).appendTo(body);
		}

		ask_approve_social(body) {
			$(`<a class="btn btn-primary btn-xs" href="/desk/sales-social-post?status=Pending%20Approval">${__("Review the posts")}</a>`).appendTo(body);
		}

		ask_channels(body) {
			$(`<button class="btn btn-primary btn-xs">${__("Open Integrations")}</button>`).appendTo(body)
				.on("click", () => frappe.set_route("sales-channels"));
		}

		ask_pause_campaign(body, a) {
			$(`<button class="btn btn-default btn-xs">${__("Pause the campaign")}</button>`).appendTo(body)
				.on("click", () => this.act("pause_campaign", { campaign: a.ref.campaign }, __("Campaign paused")));
		}

		ask_scale_campaign(body, a) {
			body.html(`<a class="btn btn-default btn-xs" href="/desk/sales-campaign/${encodeURIComponent(a.ref.campaign)}">${__("Open the campaign to widen it")}</a>`);
		}
	}
})();
