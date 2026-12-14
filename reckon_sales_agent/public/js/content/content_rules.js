/* Social Content Agent: what each channel allows, and the live preview of one post.
 *
 * Pure functions only: no page, no server call. The numbers are the same table the server keeps (channel_rules); when the
 * server sends its own table, setRules() replaces these. The preview is close, not exact: each network changes its look
 * from time to time, so the page always says so.
 */
(function (root) {
	"use strict";

	// limit: most characters the network takes. see_more: where the network cuts a long post with "see more" (0 = never).
	// hashtag_max: most tags the network allows (0 = no tags). media: "required", "optional" or "none". link: "card", "plain", "none".
	const DEFAULT_RULES = {
		facebook: { label: "Facebook", limit: 63206, see_more: 477, hashtag_max: 30, media: "optional", link: "card", ratios: ["1:1", "4:5", "1.91:1"] },
		instagram: { label: "Instagram", limit: 2200, see_more: 125, hashtag_max: 30, media: "required", link: "none", ratios: ["1:1", "4:5"] },
		linkedin: { label: "LinkedIn", limit: 3000, see_more: 210, hashtag_max: 5, media: "optional", link: "card", ratios: ["1.91:1", "1:1"] },
		x: { label: "X", limit: 280, see_more: 0, hashtag_max: 3, media: "optional", link: "plain", ratios: ["16:9", "1:1"], link_weight: 23 },
		whatsapp_status: { label: "WhatsApp status", limit: 700, see_more: 0, hashtag_max: 0, media: "required", link: "plain", ratios: ["9:16"] },
		tiktok: { label: "TikTok", limit: 2200, see_more: 90, hashtag_max: 10, media: "required", link: "none", ratios: ["9:16"], video_only: true },
		youtube_shorts: { label: "YouTube Shorts", limit: 5000, see_more: 100, hashtag_max: 15, media: "required", link: "plain", ratios: ["9:16"], video_only: true },
		email_newsletter: { label: "Email newsletter", limit: 20000, see_more: 0, hashtag_max: 0, media: "optional", link: "plain", ratios: ["16:9"], by_hand: true },
		blog: { label: "Blog", limit: 50000, see_more: 0, hashtag_max: 0, media: "optional", link: "plain", ratios: ["16:9"], by_hand: true },
	};
	const ORDER = ["facebook", "instagram", "linkedin", "x", "whatsapp_status", "tiktok", "youtube_shorts", "email_newsletter", "blog"];

	let rules = JSON.parse(JSON.stringify(DEFAULT_RULES));

	// The server's table wins where it has a value; a channel it does not know keeps ours.
	function setRules(server) {
		const next = JSON.parse(JSON.stringify(DEFAULT_RULES));
		Object.keys(server || {}).forEach((k) => {
			if (server[k] && typeof server[k] === "object") next[k] = Object.assign({}, next[k] || {}, server[k]);
		});
		rules = next;
		return rules;
	}
	const ruleFor = (channel) => rules[channel] || { label: String(channel || ""), limit: 5000, see_more: 0, hashtag_max: 30, media: "optional", link: "plain", ratios: [] };
	const channels = () => ORDER.filter((c) => rules[c]).concat(Object.keys(rules).filter((c) => ORDER.indexOf(c) < 0));

	// Count what the person sees as characters (an emoji is one, not two).
	const length = (s) => Array.from(String(s == null ? "" : s)).length;

	function tagList(tags) {
		const list = Array.isArray(tags) ? tags : String(tags == null ? "" : tags).split(/[\s,]+/);
		const seen = {};
		const out = [];
		list.forEach((t) => {
			let v = String(t || "").trim().replace(/^#+/, "").replace(/[^\p{L}\p{N}_]/gu, "");
			if (v && !seen[v.toLowerCase()]) { seen[v.toLowerCase()] = 1; out.push("#" + v); }
		});
		return out;
	}

	// Cut at a word edge so "see more" never lands in the middle of a word.
	function cut(text, at) {
		const chars = Array.from(text);
		if (!at || chars.length <= at) return { shown: text, hidden: "", cut: false };
		let head = chars.slice(0, at).join("");
		const sp = Math.max(head.lastIndexOf(" "), head.lastIndexOf("\n"));
		if (sp > at * 0.6) head = head.slice(0, sp);
		return { shown: head.replace(/\s+$/, ""), hidden: text.slice(head.length), cut: true };
	}

	const LINK_RE = /https?:\/\/\S+/gi;

	/* One post for one channel.
	 * input: { caption, hashtags (list or text), link, media: [{kind, ratio}] }
	 * Returns what to draw plus plain-language notes. Never throws on odd input. */
	function preview(channel, input) {
		input = input || {};
		const r = ruleFor(channel);
		const caption = String(input.caption == null ? "" : input.caption);
		const tags = tagList(input.hashtags);
		const link = String(input.link || "").trim();
		const media = Array.isArray(input.media) ? input.media : [];
		const noTags = r.hashtag_max === 0;
		const tagText = noTags ? "" : tags.join(" ");
		// Tags go on their own last line, which is how people usually write them.
		let full = caption;
		if (tagText) full += (full ? "\n\n" : "") + tagText;
		if (link && r.link === "plain" && caption.indexOf(link) < 0) full += (full ? "\n" : "") + link;
		let count = length(full);
		if (r.link_weight) {
			// X counts every web address as a fixed length, whatever its real length.
			const urls = full.match(LINK_RE) || [];
			count = length(full.replace(LINK_RE, "")) + urls.length * r.link_weight;
		}
		const part = cut(full, r.see_more);
		const notes = [];
		const over = count > r.limit;
		if (over) notes.push({ tone: "bad", text: __("{0} is {1} characters too long. It allows {2}.", [r.label, count - r.limit, r.limit]) });
		else if (r.limit - count <= Math.ceil(r.limit * 0.1) && r.limit < 5000) notes.push({ tone: "warn", text: __("Close to the limit: {0} left.", [r.limit - count]) });
		if (!noTags && tags.length > r.hashtag_max) notes.push({ tone: "warn", text: __("{0} allows up to {1} hashtags. You have {2}.", [r.label, r.hashtag_max, tags.length]) });
		if (noTags && tags.length) notes.push({ tone: "info", text: __("{0} does not use hashtags, so they are left out here.", [r.label]) });
		if (r.media === "required" && !media.length) notes.push({ tone: "bad", text: __("{0} needs a picture or video.", [r.label]) });
		if (r.video_only && media.length && !media.some((m) => m.kind === "video")) notes.push({ tone: "bad", text: __("{0} needs a video, not a picture.", [r.label]) });
		if (r.link === "none" && link) notes.push({ tone: "info", text: __("{0} does not make links in a post clickable. Put it in your profile.", [r.label]) });
		if (r.by_hand) notes.push({ tone: "info", text: __("This one is posted by hand. We keep the text ready for you.") });
		if (r.see_more && part.cut) notes.push({ tone: "info", text: __("Readers see the first part, then “See more”.") });
		const bad = notes.some((n) => n.tone === "bad");
		return {
			channel, label: r.label, text: full, shown: part.shown, hidden: part.hidden, truncated: part.cut, count, limit: r.limit,
			remaining: r.limit - count, over, tags, tag_count: tags.length, tags_used: !noTags, link, link_card: r.link === "card" && !!link,
			media, media_needed: r.media === "required", ratios: r.ratios || [], by_hand: !!r.by_hand, notes, ok: !bad,
		};
	}

	// A one-line summary per channel for the composer's tab strip.
	function status(channel, input) {
		const p = preview(channel, input);
		if (!String(input && input.caption || "").trim()) return { tone: "muted", text: __("Empty") };
		return p.ok ? { tone: "ok", text: __("Looks fine") } : { tone: "bad", text: __("Needs a change") };
	}

	const api = { DEFAULT_RULES, ORDER, setRules, ruleFor, channels, length, tagList, cut, preview, status };
	root.rsa_content_rules = api;
	if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
