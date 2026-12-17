/* Social Content Agent: the pieces of HTML the pages are built from. Every function returns a string and escapes every value
 * it was given (server text, captions and comments are untrusted). Nothing here touches the page or the server.
 */
(function (root) {
	"use strict";
	const C = () => root.rsa_content;
	const R = () => root.rsa_content_rules;
	const e = (v) => C().e(v);

	function channelNames(list) {
		return (list || []).map((c) => C().channelLabel(c)).join(", ");
	}
	const itemChannels = (it) => (it.channels && it.channels.length ? it.channels : it.channel ? [it.channel] : (it.variants || []).map((v) => v.channel));

	function tile(label, value, attr, hot, hint) {
		return `<button class="rsa-ct-tile ${hot ? "hot" : ""}" ${attr || ""} ${hint ? `title="${e(hint)}"` : ""}><b>${e(value)}</b><span>${e(label)}</span></button>`;
	}

	// A post as one row in a list.
	function itemRow(it) {
		const when = it.scheduled_for || it.planned_at;
		return `<li data-item="${e(it.name)}"><div><b>${e(it.title || __("Untitled post"))}</b>
			<div class="rsa-ct-muted">${e(channelNames(itemChannels(it)))}${when ? " · " + e(C().whenText(when)) : ""}${it.legacy ? " · " + e(__("Older post")) : ""}</div>
			${it.last_error ? `<div class="rsa-ct-muted">${e(it.last_error)}</div>` : ""}</div>
			<div>${C().badge(it.status)} ${it.legacy ? "" : `<button class="btn btn-xs btn-default" data-open="${e(it.name)}">${e(__("Open"))}</button>`}</div></li>`;
	}

	// A post as a small button on the calendar. Draggable unless it is locked.
	function chip(it, locked) {
		const when = it.scheduled_for || it.planned_at;
		const d = C().parse(when);
		const time = d ? C().pad(d.getHours()) + ":" + C().pad(d.getMinutes()) : "";
		const title = it.title || __("Untitled post");
		const label = `${title}. ${(C().STATUS[it.status] || [it.status])[0]}. ${channelNames(itemChannels(it))}. ${time}. ${__("Press Enter for choices.")}`;
		return `<button type="button" class="rsa-ct-chip ${it.legacy ? "legacy" : ""} ${e(it.status || "")}" data-chip="${e(it.name)}"
			${locked ? "" : 'draggable="true"'} aria-label="${e(label)}" title="${e(title)}">${e(time)} ${e(title)}</button>`;
	}

	function previewHtml(p, opts) {
		opts = opts || {};
		const shown = e(p.shown).replace(/\n/g, "<br>");
		const pic = p.media && p.media.length ? `<div class="pic">${C().thumb(p.media[0], __("First picture"))}</div>` : p.media_needed ? `<div class="rsa-ct-note warn">${e(__("Add a picture or video."))}</div>` : "";
		const card = p.link_card ? `<div class="linkcard">${e(p.link)}</div>` : "";
		const rest = p.truncated && p.hidden ? `<details><summary>${e(__("What readers see after “See more”"))}</summary><div class="rsa-ct-muted rsa-ct-pre">${e(p.hidden)}</div></details>` : "";
		return `<div class="rsa-ct-phone" role="group" aria-label="${e(__("Preview of the post on {0}", [p.label]))}">
			<div class="who">${e(opts.name || __("Your business"))} · ${e(p.label)}</div>
			<div class="text">${p.shown ? shown : `<span class="rsa-ct-muted">${e(__("Your words appear here as you type."))}</span>`}${p.truncated ? ` <span class="see">… ${e(__("See more"))}</span>` : ""}</div>
			${pic}${card}</div>${rest}
			<p class="rsa-ct-muted">${e(__("Close, not exact: each network changes how it looks from time to time."))}</p>
			<div class="rsa-ct-counter ${p.over ? "over" : ""}" aria-live="polite">${e(__("{0} of {1} characters", [p.count, p.limit]))}</div>
			${(p.notes || []).map((n) => `<div class="rsa-ct-note ${e(n.tone === "info" ? "" : n.tone)}">${e(n.text)}</div>`).join("")}`;
	}

	// One finding from the tone and facts check.
	function finding(f) {
		const blocking = f.severity === "blocking" || f.blocking;
		return `<div class="rsa-ct-finding ${blocking ? "bad" : ""}"><b>${e(blocking ? __("Fix before sending") : __("Worth a look"))}</b>: ${e(f.text || f.message || "")}
			${f.suggestion ? `<div class="rsa-ct-muted">${e(__("Try this"))}: ${e(f.suggestion)}</div>` : ""}</div>`;
	}

	function idea(i) {
		const st = i.status || "New";
		const btn = (act, label, cls) => `<button class="btn btn-xs ${cls || "btn-default"}" data-act="${act}">${e(label)}</button>`;
		const buttons = {
			New: btn("make", __("Make a post"), "btn-primary") + btn("save", __("Save for later")) + btn("dismiss", __("Not now")),
			Saved: btn("make", __("Make a post"), "btn-primary") + btn("new", __("Move back to new ideas")) + btn("dismiss", __("Not now")),
			Used: i.item ? btn("open", __("Open the post"), "btn-primary") : "",
			Dismissed: btn("new", __("Bring it back"), "btn-primary"),
		}[st] || "";
		const tone = { Saved: "ok", Used: "info", Dismissed: "muted" }[st] || "muted";
		const label = { Saved: __("Saved"), Used: __("Used"), Dismissed: __("Not now") }[st] || __("New");
		return `<div class="rsa-ct-card" data-idea="${e(i.name)}" data-item="${e(i.item || "")}">
			<div class="rsa-ct-bar"><b class="grow">${e(i.title)}</b><span class="rsa-ct-badge ${e(tone)}">${e(label)}</span></div>
			${i.angle ? `<div>${e(i.angle)}</div>` : ""}
			${i.why_now ? `<div class="rsa-ct-muted">${e(__("Why now"))}: ${e(i.why_now)}</div>` : ""}
			<div class="rsa-ct-muted">${e(channelNames(i.suggested_channels))}${i.suggested_format ? " · " + e(i.suggested_format) : ""}${i.effort ? " · " + e(i.effort) : ""}${i.planned_date ? " · " + e(i.planned_date) : ""}</div>
			<div class="rsa-ct-bar">${buttons}</div></div>`;
	}

	// A picture or video made in Media Studio is titled with its file name ("media-tfvhq2itn7-r1.png"): say what it is and when.
	const FILE_NAME = /^media-[a-z0-9]+-r\d+\.\w+$|\.(png|jpe?g|webp|gif|mp4|mov|webm)$/i;
	function libraryTitle(r) {
		const t = String(r.title || "");
		if (r.kind !== "media" || !FILE_NAME.test(t)) return t;
		const d = C().parse((r.media && r.media.created) || r.created);
		const when = d ? d.toLocaleDateString(C().localeTag(), { day: "numeric", month: "short" }) : "";
		const video = (r.mediaType || (r.media && r.media.asset_type)) === "video";
		return when ? (video ? __("Video from {0}", [when]) : __("Picture from {0}", [when])) : (video ? __("Video") : __("Picture"));
	}
	const KINDS = { image: __("Picture"), video: __("Video"), carousel: __("Slides"), caption: __("Caption"), template: __("Template"), hashtag_set: __("Hashtags") };
	function libraryCard(r) {
		const media = r.asset ? `<div class="pic">${C().thumb({ asset: r.asset, revision: r.revision, kind: (r.mediaType || r.kind) === "video" ? "video" : "image" }, libraryTitle(r))}</div>` : "";
		const text = r.text || (r.tags || []).join(" ");
		return `<div class="rsa-ct-tilecard" >${media}<div class="meta">
			<div><span class="rsa-ct-badge info">${e(KINDS[r.kind === "media" ? r.mediaType : r.kind] || KINDS[r.kind] || r.kind || "")}</span></div>
			<div><b>${e(libraryTitle(r))}</b></div>
			${text ? `<div class="rsa-ct-muted">${e(String(text).slice(0, 140))}${String(text).length > 140 ? "…" : ""}</div>` : ""}
			<div class="rsa-ct-bar"><button class="btn btn-xs btn-primary" data-act="use">${e(__("Use in a post"))}</button>
			${r.kind === "template" || r.kind === "caption" || r.kind === "hashtag_set" ? `<button class="btn btn-xs btn-default" data-act="copy">${e(__("Copy"))}</button><button class="btn btn-xs btn-default" data-act="delete">${e(__("Delete"))}</button>` : ""}</div></div></div>`;
	}

	// A simple bar for comparing channels. The width is a whole percentage, never text from the server.
	function bar(label, value, max, shown) {
		const pct = max > 0 ? Math.max(2, Math.min(100, Math.round((100 * (Number(value) || 0)) / max))) : 0;
		return `<div class="rsa-ct-barrow"><div class="rsa-ct-row-top"><span>${e(label)}</span><b>${e(shown == null ? value : shown)}</b></div>
			<div class="rsa-ct-meter" role="img" aria-label="${e(label + ": " + (shown == null ? value : shown))}"><span style="width:${pct}%"></span></div></div>`;
	}


	// Performance extras. Every server value goes through e(); numbers are coerced, never printed raw.
	const nz = (n) => Number(n) || 0;
	const whole = (n) => nz(n).toLocaleString();
	function freshness(f) {
		if (!f || f.has_data === false) return "";
		const h = nz(f.age_hours);
		const age = h < 1 ? __("less than an hour old") : h < 48 ? __("{0} hours old", [Math.round(h)]) : __("{0} days old", [Math.floor(h / 24)]);
		const text = f.stale ? __("These numbers are {0}. The channel connection may need attention.", [age]) : __("These numbers are {0}.", [age]);
		return `<div class="rsa-ct-note ${f.stale ? "warn" : "ok"}" role="${f.stale ? "alert" : "status"}">${e(text)}</div>`;
	}
	function rateText(x) {
		if (x && x.rate_known === false) return __("not reported");
		const r = nz(x && x.engagement_rate);
		return `${Math.round(r * (r <= 1 ? 1000 : 10)) / 10}%`;
	}
	function weekly(w) {
		const weeks = (w && w.weeks) || [];
		if (!weeks.some((x) => nz(x.posts) > 0)) return "";
		const max = Math.max.apply(null, [1].concat(weeks.map((x) => nz(x.engagement))));
		const c = w.change;
		const change = c && c.engagement_pct != null
			? `<div class="rsa-ct-note ${nz(c.engagement_pct) >= 0 ? "ok" : "warn"}">${e(nz(c.engagement_pct) >= 0
				? __("Reactions are up {0}% on the week before.", [Math.abs(Math.round(nz(c.engagement_pct)))])
				: __("Reactions are down {0}% on the week before.", [Math.abs(Math.round(nz(c.engagement_pct)))]))}</div>` : "";
		return change + weeks.map((x) => bar(
			__("Week of {0}", [String(x.week_start || "")]) + (x.in_progress ? " " + __("(so far)") : "") + " · " + __("{0} posts", [whole(x.posts)]),
			x.engagement, max, __("{0} reactions", [whole(x.engagement)]))).join("");
	}
	function notes(list) {
		const l = (Array.isArray(list) ? list : []).filter((x) => typeof x === "string" && x);
		return l.length ? `<ul class="rsa-ct-list">${l.slice(0, 6).map((x) => `<li class="rsa-ct-muted">${e(x)}</li>`).join("")}</ul>` : "";
	}

	const api = { libraryTitle, freshness, weekly, notes, rateText, itemChannels, channelNames, tile, itemRow, chip, previewHtml, finding, idea, libraryCard, bar, KINDS };
	root.rsa_content_views = api;
	if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
