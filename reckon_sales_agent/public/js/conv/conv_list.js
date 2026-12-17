/* Conversations: the left rail and the middle list (cards, tabs, filters, paging).
 *
 * `rc.list` holds pure functions that return HTML text (every server value escaped) and the rules that turn a rail
 * choice and filter chips into the server's filter schema. The page controller (conv_app.js) does the wiring.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const { e, icon, avatar, channelIcon, relTime, slaChip, plain } = rc;

	const DEFAULT_STATUS = "Open";
	const PAGE = 30;
	const SORTS = () => [["", __("Latest activity")], ["created", __("Newest first")], ["waiting", __("Waiting longest")], ["priority", __("Highest priority")]];
	const SLA_STATES = () => [["At risk", __("At risk")], ["Breached", __("Late")]];

	// ---- which conversations does a rail entry mean ---------------------------------------------------------------
	// key: my | all | mentions | participating | unattended | view:<id> | team:<id> | label:<id> | inbox:<id>
	function viewFor(key, model) {
		const k = String(key || "my");
		const [kind, id] = k.includes(":") ? [k.slice(0, k.indexOf(":")), k.slice(k.indexOf(":") + 1)] : [k, ""];
		switch (kind) {
			case "my": return { tab: "mine", filters: {} };
			case "all": return { tab: "all", filters: {} };
			case "mentions": return { tab: "all", filters: { mentioned: true } };
			case "participating": return { tab: "all", filters: { participating: true } };
			case "unattended": return { tab: "all", filters: { waiting: true } };
			case "team": return { tab: "all", filters: { team: id } };
			case "label": return { tab: "all", filters: { label: [id] } };
			case "inbox": return { tab: "all", filters: { inbox: [id] } };
			case "view": {
				const v = ((model && model.views) || []).find((x) => x.name === id);
				const saved = rc.obj(v && (v.filters || v.filters_json));
				return { tab: "all", filters: Object.assign({}, saved), saved: true };
			}
			default: return { tab: "mine", filters: {} };
		}
	}

	// The filter state of the page -> what the server is asked. Unknown fields are never sent.
	function buildQuery(f) {
		const v = viewFor(f.view, f.model);
		const out = Object.assign({}, v.filters);
		const status = f.status == null ? DEFAULT_STATUS : f.status;
		if (status && status !== "All" && !out.status) out.status = [status];
		const x = f.extra || {};
		if (f.text) out.text = String(f.text).trim();
		if (x.assignee) out.assignee = x.assignee;
		for (const k of ["priority", "channel", "sla_state"]) if (x[k] && x[k].length) out[k] = x[k].slice();
		if (x.label && x.label.length) out.label = Array.from(new Set([...(out.label || []), ...x.label]));
		if (x.waiting) out.waiting = true;
		if (f.sort) out.sort = f.sort;
		return { tab: f.tab || v.tab, filters: out };
	}

	// Chips that say what is filtered, each with the key to clear.
	function chips(f, model) {
		const out = [];
		const x = f.extra || {};
		const lab = (arr, pairs) => arr.map((a) => (pairs.find((p) => p[0] === a) || [0, a])[1]);
		if (x.assignee) out.push({ key: "assignee", text: x.assignee === "me" ? __("Assigned to me") : x.assignee === "unassigned" ? __("Not assigned") : x.assignee });
		if (x.priority && x.priority.length) out.push({ key: "priority", text: lab(x.priority, rc.PRIORITIES()).join(", ") });
		if (x.channel && x.channel.length) out.push({ key: "channel", text: x.channel.map((c) => rc.channelLabel(c)).join(", ") });
		if (x.label && x.label.length) {
			const map = labelMap(model);
			out.push({ key: "label", text: x.label.map((l) => (map[l] ? map[l].title : l)).join(", ") });
		}
		if (x.sla_state && x.sla_state.length) out.push({ key: "sla_state", text: lab(x.sla_state, SLA_STATES()).join(", ") });
		if (x.waiting) out.push({ key: "waiting", text: __("Waiting for our reply") });
		if (f.text) out.push({ key: "text", text: `“${plain(f.text, 24)}”` });
		return out;
	}

	const labelMap = (model) => { const m = {}; for (const l of (model && model.labels) || []) m[l.name] = l; return m; };
	const inboxMap = (model) => { const m = {}; for (const i of (model && model.inboxes) || []) m[i.name] = i; return m; };
	const agentMap = (model) => { const m = {}; for (const a of (model && model.agents) || []) m[a.user || a.name] = a; return m; };
	const agentName = (model, user) => {
		if (!user) return "";
		const a = agentMap(model)[user];
		return plain((a && (a.full_name || a.name_display)) || String(user).split("@")[0], 40);
	};

	// ---- the rail ----------------------------------------------------------------------------------------------------
	const count = (n) => (n ? `<span class="cv-count">${e(n > 999 ? "999+" : n)}</span>` : "");
	const navBtn = (key, ic, text, n, active, extra) =>
		`<li><button type="button" class="cv-nav${active === key ? " on" : ""}" data-view="${e(key)}"${active === key ? ' aria-current="true"' : ""}${extra || ""}>${ic}<span class="cv-nav-t">${e(text)}</span>${count(n)}</button></li>`;
	const group = (id, title, body, closed, note) =>
		`<section class="cv-rg${closed ? " closed" : ""}"><button type="button" class="cv-rg-h" data-group="${e(id)}" aria-expanded="${closed ? "false" : "true"}">${icon("chev-down", "cv-rg-i")}<span>${e(title)}</span></button>${
			closed ? "" : (body ? `<ul>${body}</ul>` : `<p class="cv-rg-empty">${e(note || "")}</p>`)}</section>`;

	function railHtml(m) {
		const c = m.counts || {};
		const active = m.active || "my";
		const closed = m.closed || {};
		const status = m.me && m.me.status ? m.me.status : "Offline";
		const items = (arr, kind, ic, nfn) => arr.map((x) => navBtn(`${kind}:${x.name}`, ic(x), x.title || x.name, nfn ? nfn(x) : 0, active)).join("");
		return `<div class="cv-rail-top">
			<div class="cv-company" title="${e(__("Your company"))}">${avatar(m.companyName || "·", "s")}<span class="cv-company-n">${e(m.companyName || __("Conversations"))}</span></div>
			<button type="button" class="cv-ibtn cv-rail-fold cv-wide-only" data-act="fold-rail" aria-expanded="true" aria-label="${e(__("Hide the menu"))}" title="${e(__("Hide the menu"))}">${icon("collapse")}</button>
			<button type="button" class="cv-ibtn cv-rail-unfold" data-act="unfold-rail" aria-expanded="false" aria-label="${e(__("Show the menu"))}" title="${e(__("Show the menu"))}">${icon("panel-left")}</button>
		</div>
		<div class="cv-rail-search">
			<label class="cv-search"><span class="cv-sr">${e(__("Search conversations"))}</span>${icon("search")}<input type="search" data-role="search" placeholder="${e(__("Search conversations"))}" value="${e(m.text || "")}" autocomplete="off" maxlength="120"></label>
			<button type="button" class="cv-ibtn cv-primary" data-act="compose" aria-label="${e(__("Start a new conversation"))}" title="${e(__("Start a new conversation"))}">${icon("compose")}</button>
		</div>
		<div class="cv-rail-scroll">
			<ul class="cv-rg-list">${navBtn("my", icon("inbox"), __("My conversations"), c.my_unread != null ? c.my_unread : c.mine, active)}</ul>
			${group("conv", __("Conversations"),
				navBtn("all", icon("all"), __("All conversations"), c.all, active) + navBtn("mentions", icon("mention"), __("Mentions"), c.mentions, active)
				+ navBtn("participating", icon("people"), __("Taking part"), c.participating, active) + navBtn("unattended", icon("unattended"), __("Waiting for a reply"), c.unattended, active), closed.conv)}
			${group("views", __("Folders"), items(m.views || [], "view", () => icon("folder")), closed.views, __("Filter the list, then choose “Save as folder” to keep it here."))}
			${group("teams", __("Teams"), items(m.teams || [], "team", () => icon("team"), (x) => (c.teams || {})[x.name]), closed.teams, __("No teams yet."))}
			${group("labels", __("Labels"), (m.labels || []).map((l) => navBtn(`label:${l.name}`, `<span class="cv-dot cv-lab-${e(rc.labelColour(l.colour))}"></span>`, l.title || l.name, (c.labels || {})[l.name], active)).join(""), closed.labels, __("No labels yet."))}
			${group("inbox", __("Channels"), (m.inboxes || []).map((i) => navBtn(`inbox:${i.name}`, channelIcon(i.channel_type || i.channel), i.title || i.name, (c.inboxes || {})[i.name], active)).join(""), closed.inbox, __("No channels connected yet."))}
		</div>
		<div class="cv-me">
			<button type="button" class="cv-me-btn" data-act="my-status" aria-haspopup="menu" aria-label="${e(__("Change my availability"))}">
				<span class="cv-me-av">${avatar((m.me && m.me.name) || "?", "s")}<span class="cv-pres cv-pres-${e(String(status).toLowerCase())}" title="${e(statusText(status))}"></span></span>
				<span class="cv-me-t"><b>${e((m.me && m.me.name) || "")}</b><small>${e(statusText(status))}</small></span>${icon("chev-down")}</button>
			<button type="button" class="cv-ibtn" data-act="shortcuts" aria-label="${e(__("Keyboard shortcuts"))}" title="${e(__("Keyboard shortcuts"))}">${icon("keyboard")}</button>
		</div>`;
	}
	const statusText = (s) => (s === "Online" ? __("Online") : s === "Busy" ? __("Busy") : __("Offline"));

	// ---- the list ----------------------------------------------------------------------------------------------------
	function prioIcon(p) {
		if (!p || p === "None") return "";
		return `<span class="cv-prio cv-prio-${e(String(p).toLowerCase())}" title="${e(rc.priorityLabel(p))}">${icon("flag")}<span class="cv-sr">${e(rc.priorityLabel(p))}</span></span>`;
	}
	function slaHtml(chip) {
		if (!chip) return "";
		return `<span class="cv-sla cv-sla-${e(chip.tone)}" title="${e(__("Time left to answer"))}">${icon("clock")}<span>${e(chip.text)}</span></span>`;
	}

	function cardHtml(row, ctx) {
		const c = ctx || {};
		const model = c.model;
		const inbox = inboxMap(model)[row.inbox] || {};
		const inboxTitle = row.inbox_title || inbox.title || "";
		const labels = labelMap(model);
		const mine = row.last_direction === "Outgoing" || row.last_message_type === "Outgoing";
		const unread = Number(row.unread) || 0;
		const chip = slaChip(row, c.now);
		const assignee = row.assigned_to ? agentName(model, row.assigned_to) : "";
		const labelChips = (row.labels || []).slice(0, 3).map((n) => {
			const l = labels[n];
			return `<span class="cv-chip cv-lab-${e(rc.labelColour(l && l.colour))}">${e(plain(l ? l.title : n, 18))}</span>`;
		}).join("") + ((row.labels || []).length > 3 ? `<span class="cv-chip cv-lab-gray">+${e((row.labels || []).length - 3)}</span>` : "");
		const name = plain(row.contact_name, 60) || __("Visitor");
		return `<li><button type="button"${c.selected ? ' aria-current="true"' : ""} class="cv-card${c.selected ? " on" : ""}${unread ? " unread" : ""}" data-id="${e(row.name)}">
			<span class="cv-card-top"><span class="cv-card-ch">${channelIcon(row.channel)}<span>${e(plain(inboxTitle, 28))}</span></span>${assignee ? `<span class="cv-card-as" title="${e(__("Assigned to"))}">${icon("user")}${e(assignee)}</span>` : `<span class="cv-card-as none">${e(__("Not assigned"))}</span>`}</span>
			<span class="cv-card-main">${avatar(row.contact_name, "m", row.channel)}
				<span class="cv-card-body">
					<span class="cv-card-line"><b class="cv-card-name" title="${e(name)}">${e(name)}</b><span class="cv-card-id">#${e(row.display_id)}</span><time datetime="${e(row.last_activity_at)}">${e(relTime(row.last_activity_at, c.now))}</time></span>
					<span class="cv-card-prev">${mine ? icon("reply", "cv-prev-i") : ""}<span class="cv-card-prev-t">${e(plain(row.preview, 140)) || `<i>${e(__("No messages yet"))}</i>`}</span>${unread ? `<span class="cv-unread" aria-label="${e(__("{0} unread", [unread]))}">${e(unread > 99 ? "99+" : unread)}</span>` : ""}</span>
				</span></span>
			<span class="cv-card-foot">${prioIcon(row.priority)}${row.status && row.status !== "Open" ? `<span class="cv-chip cv-st-${e(String(row.status).toLowerCase())}">${e(rc.statusLabel(row.status))}</span>` : ""}${labelChips}${slaHtml(chip)}</span>
		</button></li>`;
	}

	function tabsHtml(tab, counts) {
		const c = counts || {};
		const t = (key, text) => `<button type="button" role="tab" class="cv-tab${tab === key ? " on" : ""}" data-tab="${key}" aria-selected="${tab === key}">${e(text)}<span class="cv-tab-n">${e(c[key] != null ? c[key] : 0)}</span></button>`;
		return `<div class="cv-tabs" role="tablist" aria-label="${e(__("Which conversations"))}">${t("mine", __("Mine"))}${t("unassigned", __("Not assigned"))}${t("all", __("All"))}</div>`;
	}

	function headHtml(f, model, shown) {
		const status = f.status == null ? DEFAULT_STATUS : f.status;
		const sc = chips(f, model);
		const canSave = sc.length || (f.view && f.view !== "my" && f.view !== "all" && !String(f.view).startsWith("view:"));
		return `<div class="cv-list-head">
			<div class="cv-list-title"><button type="button" class="cv-ibtn cv-only-mid" data-act="show-rail" aria-label="${e(__("Show the menu"))}">${icon("panel-left")}</button><h2 data-focus tabindex="-1">${e(__("Conversations"))}</h2>
				<button type="button" class="cv-statuschip" data-act="status-menu" aria-haspopup="menu" title="${e(__("Choose which status to show"))}">${e(status === "All" ? __("All statuses") : rc.statusLabel(status))}${icon("chev-down")}</button></div>
			<div class="cv-list-tools">
				<button type="button" class="cv-ibtn${sc.length ? " on" : ""}" data-act="filter-menu" aria-haspopup="dialog" aria-label="${e(__("Filter"))}" title="${e(__("Filter"))}">${icon("filter")}</button>
				<button type="button" class="cv-ibtn${f.sort ? " on" : ""}" data-act="sort-menu" aria-haspopup="menu" aria-label="${e(__("Sort"))}" title="${e(__("Sort"))}">${icon("sort")}</button>
				<button type="button" class="cv-ibtn cv-wide-only" data-act="collapse-list" aria-label="${e(__("Hide the list"))}" title="${e(__("Hide the list"))}">${icon("collapse")}</button>
			</div></div>
			${tabsHtml(f.tab || viewFor(f.view, model).tab, f.counts)}
			${sc.length || canSave ? `<div class="cv-chips">${sc.map((c) => `<span class="cv-fchip">${e(c.text)}<button type="button" data-clear="${e(c.key)}" aria-label="${e(__("Remove this filter"))}">${icon("close")}</button></span>`).join("")}${
				canSave ? `<button type="button" class="cv-linkbtn" data-act="save-view">${e(__("Save as folder"))}</button>` : ""}</div>` : ""}
			<p class="cv-sr" role="status" aria-live="polite">${e(__("{0} conversations shown", [shown]))}</p>`;
	}

	function bodyHtml(st) {
		if (st.loading && !st.rows.length) return `<div class="cv-skel" role="status" aria-label="${e(__("Loading"))}">${"<div class=\"cv-skel-card\"></div>".repeat(5)}</div>`;
		if (st.error) return `<div class="cv-state cv-state-bad" role="alert"><p>${e(st.error)}</p><button type="button" class="cv-btn" data-act="reload">${e(__("Try again"))}</button></div>`;
		if (!st.rows.length) return `<div class="cv-state" role="status">${icon("inbox", "cv-state-i")}<p>${e(st.emptyText || __("Nothing here yet."))}</p></div>`;
		return `<ul class="cv-cards" aria-label="${e(__("Conversations"))}">${st.rows.map((r) => cardHtml(r, { model: st.model, now: st.now, selected: st.current === r.name })).join("")}</ul>${
			st.more ? `<div class="cv-more" role="status">${st.loading ? e(__("Loading more...")) : `<button type="button" class="cv-linkbtn" data-act="more">${e(__("Show more"))}</button>`}</div>` : ""}`;
	}

	// The filter form (a small panel under the filter button).
	function filterFormHtml(f, model) {
		const x = f.extra || {};
		const check = (name, val, text, on) => `<label class="cv-check"><input type="checkbox" name="${name}" value="${e(val)}"${on ? " checked" : ""}> ${e(text)}</label>`;
		return `<form class="cv-filterform" data-role="filter-form">
			<fieldset><legend>${e(__("Assigned to"))}</legend>
				${["", "me", "unassigned"].map((v) => `<label class="cv-check"><input type="radio" name="assignee" value="${v}"${(x.assignee || "") === v ? " checked" : ""}> ${e(v === "" ? __("Anyone") : v === "me" ? __("Me") : __("Not assigned"))}</label>`).join("")}</fieldset>
			<fieldset><legend>${e(__("Priority"))}</legend>${rc.PRIORITIES().filter((p) => p[0] !== "None").map((p) => check("priority", p[0], p[1], (x.priority || []).includes(p[0]))).join("")}</fieldset>
			<fieldset><legend>${e(__("Channel"))}</legend>${Object.keys(rc.CHANNELS()).map((c) => check("channel", c, rc.CHANNELS()[c], (x.channel || []).includes(c))).join("")}</fieldset>
			${(model.labels || []).length ? `<fieldset><legend>${e(__("Labels"))}</legend>${model.labels.map((l) => check("label", l.name, l.title || l.name, (x.label || []).includes(l.name))).join("")}</fieldset>` : ""}
			<fieldset><legend>${e(__("Time to answer"))}</legend>${SLA_STATES().map((s) => check("sla_state", s[0], s[1], (x.sla_state || []).includes(s[0]))).join("")}${check("waiting", "1", __("Waiting for our reply"), !!x.waiting)}</fieldset>
			<div class="cv-form-actions"><button type="button" class="cv-btn" data-act="filter-clear">${e(__("Clear"))}</button><button type="submit" class="cv-btn cv-btn-primary">${e(__("Apply"))}</button></div>
		</form>`;
	}
	function readFilterForm(formEl) {
		const fd = new FormData(formEl);
		const all = (n) => fd.getAll(n).map(String);
		return { assignee: fd.get("assignee") || "", priority: all("priority"), channel: all("channel"), label: all("label"), sla_state: all("sla_state"), waiting: fd.get("waiting") === "1" };
	}

	rc.list = { PAGE, DEFAULT_STATUS, SORTS, SLA_STATES, viewFor, buildQuery, chips, labelMap, inboxMap, agentMap, agentName, railHtml, cardHtml, headHtml, bodyHtml, tabsHtml,
		filterFormHtml, readFilterForm, statusText, prioIcon, slaHtml };
	if (typeof module === "object" && module.exports) module.exports = rc.list;
})();
