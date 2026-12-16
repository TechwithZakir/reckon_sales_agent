/* Node harness for the Social Content Agent screens (run by tests/test_ui_content_node.py). Prints one JSON object {name: "ok" | message}.
 * A mock transport stands in for the server, so the preview rules, calendar maths, HTML builders and call routing run with no browser. */
"use strict";
const path = require("path");
const dir = path.resolve(__dirname, "..", "reckon_sales_agent", "public", "js", "content");
global.window = global;
global.__ = (s, a) => String(s).replace(/\{(\d+)\}/g, (m, i) => (a && a[i] != null ? a[i] : m));
global.frappe = { session: { user: "a@b.c" }, user: { has_role: (r) => r === "Reckon Sales Agent Manager" } };
const rules = require(path.join(dir, "content_rules.js"));
const core = require(path.join(dir, "content_core.js"));
const cal = require(path.join(dir, "content_cal.js"));
const views = require(path.join(dir, "content_views.js"));

const results = {};
const test = async (name, fn) => { try { await fn(); results[name] = "ok"; } catch (err) { results[name] = String((err && err.stack) || err); } };
const must = (c, m) => { if (!c) throw new Error(m || "assertion failed"); };
const eq = (a, b, m) => must(JSON.stringify(a) === JSON.stringify(b), `${m || ""} expected ${JSON.stringify(b)} got ${JSON.stringify(a)}`);

const ATTACKS = [
	"<script>alert(1)</script>", "<img src=x onerror=alert(1)>", '"><svg onload=alert(1)>', "'><iframe src=javascript:alert(1)>",
	"javascript:alert(1)", 'https://a.example/"onmouseover="alert(1)', "<a href=\"javascript:alert(1)\">x</a>", "`<script>`", "‮<script>", "<!--",
];
// After escaping, a "<" may only start one of our own tags.
const OWN = /^\/?(div|span|b|button|li|ul|details|summary|p|br|img|video|label|input)\b/;
function onlyOwnTags(html, label) {
	const re = /<([^>]*)>?/g; let m;
	while ((m = re.exec(html))) must(OWN.test(m[1]), `${label}: foreign tag <${m[1]}>`);
	// Attribute values are escaped, so a quote inside one cannot end it: blank the values, then look for handlers.
	must(!/<[^>]*\son[a-z]+\s*=/i.test(html.replace(/"[^"]*"/g, '""')), `${label}: event handler attribute`);
	must(!/(src|href)="\s*javascript:/i.test(html), `${label}: javascript address`);
}
const fx = (text) => ({ name: text, title: text, status: text, channel: "facebook", scheduled_for: "2026-12-20 09:00:00", angle: text, why_now: text, effort: text, suggested_format: text, suggested_channels: ["facebook", text], text, tags: [text], kind: text, asset: text });

(async () => {
	await test("escape", () => { eq(core.e('<a href="x">&\'`'), "&lt;a href=&quot;x&quot;&gt;&amp;&#39;&#96;"); eq(core.e(null), ""); });

	await test("preview: facebook cuts a long post at a word and keeps the rest", () => {
		const long = ("word ".repeat(200)).trim();
		const p = rules.preview("facebook", { caption: long });
		must(p.truncated && p.shown.length <= 477 && p.hidden.length > 0, "truncated");
		must(p.shown.endsWith("word"), "word edge");
		eq(p.shown + p.hidden, long.slice(0, p.shown.length) + p.hidden);
	});
	await test("preview: a short post is not cut", () => { const p = rules.preview("instagram", { caption: "Hello", media: [{ kind: "image" }] }); must(!p.truncated && p.ok); });
	await test("preview: instagram needs a picture; tiktok needs a video, not a picture", () => {
		must(!rules.preview("instagram", { caption: "x" }).ok, "instagram no media");
		must(!rules.preview("tiktok", { caption: "x", media: [{ kind: "image" }] }).ok, "tiktok image");
		must(rules.preview("tiktok", { caption: "x", media: [{ kind: "video" }] }).ok, "tiktok video");
	});
	await test("preview: X counts every web address as 23 characters", () => {
		const p = rules.preview("x", { caption: "Buy now https://example.com/" + "a".repeat(200) });
		eq(p.count, "Buy now ".length + 23); must(!p.over);
		must(rules.preview("x", { caption: "a".repeat(281) }).over, "281 is over");
	});
	await test("preview: an emoji counts as one character", () => { eq(rules.length("a😀b"), 3); eq(rules.preview("x", { caption: "😀😀" }).count, 2); });
	await test("preview: hashtags are cleaned, de-duplicated and capped by the rule", () => {
		eq(rules.tagList("#Eid, eid  #offer! ##Sale"), ["#Eid", "#offer", "#Sale"]);
		const p = rules.preview("linkedin", { caption: "x", hashtags: "a b c d e f g" });
		must(p.notes.some((n) => /allows up to 5/.test(n.text)), "limit note");
		must(rules.preview("whatsapp_status", { caption: "x", hashtags: "a", media: [{ kind: "image" }] }).tags_used === false, "no tags on whatsapp");
	});
	await test("preview: Bangla text and bad input never throw", () => {
		must(rules.preview("facebook", { caption: "ঈদ মোবারক" }).count === 9, "bangla count");
		[null, undefined, {}, { caption: 5, hashtags: 7, media: "x", link: null }].forEach((i) => rules.preview("nope", i));
	});
	await test("preview: the server table replaces ours and an unknown channel still works", () => {
		rules.setRules({ x: { limit: 100 } });
		eq(rules.ruleFor("x").limit, 100); eq(rules.ruleFor("x").label, "X");
		rules.setRules({});
		eq(rules.ruleFor("x").limit, 280);
		eq(rules.ruleFor("zzz").limit, 5000);
	});
	await test("preview: instagram does not make links clickable and says so", () => {
		must(rules.preview("instagram", { caption: "x", link: "https://a.b", media: [{ kind: "image" }] }).notes.some((n) => /clickable/.test(n.text)));
	});

	await test("html builders escape every server value", () => {
		ATTACKS.forEach((a) => {
			onlyOwnTags(views.previewHtml(rules.preview("facebook", { caption: a, hashtags: a, link: a, media: [{ asset: a, kind: "image" }] }), { name: a }), "preview");
			onlyOwnTags(views.chip(fx(a), false), "chip");
			onlyOwnTags(views.itemRow(fx(a)), "row");
			onlyOwnTags(views.idea(fx(a)), "idea");
			onlyOwnTags(views.libraryCard(fx(a)), "library");
			onlyOwnTags(views.finding({ severity: "blocking", text: a, suggestion: a }), "finding");
			onlyOwnTags(views.bar(a, 3, 5, a), "bar");
			onlyOwnTags(views.tile(a, a, "", false, a), "tile");
			onlyOwnTags(core.failure({ message: a }), "failure");
			onlyOwnTags(core.thumb({ asset: a, revision: a, kind: "video" }, a), "thumb");
		});
	});
	await test("pictures go through the server file route and carry no secret", () => {
		const u = core.mediaUrl({ asset: "A 1", revision: 2, kind: "image" });
		eq(u, "/api/method/reckon_sales_agent.api_v1_media.asset_file?asset=A%201&revision=2");
		must(!/token|sig|key|expires/i.test(u), "no secret");
		must(core.mediaUrl({ asset: "V", kind: "video" }).includes("video_file"));
		eq(core.mediaUrl({}), "");
	});
	await test("a long post's hidden part is shown only inside an escaped details block", () => {
		const h = views.previewHtml(rules.preview("instagram", { caption: "<b>" + "x".repeat(300), media: [{ kind: "image" }] }));
		must(h.includes("<details>") && !h.includes("<b>x"), "escaped");
	});

	await test("reads are GET, writes are POST, each goes to its own module", async () => {
		const seen = [];
		core.setTransport((method, args, type) => { seen.push([method, type]); return Promise.resolve({}); });
		for (const name of Object.keys(core.ENDPOINTS)) await core.api(name, {});
		for (const [method, type] of seen) {
			const short = method.split(".").pop();
			eq(type, core.ENDPOINTS[short][1], short);
			must(method.startsWith(core.ENDPOINTS[short][0] === "ai" ? "reckon_sales_agent.api_v1_content_ai." : "reckon_sales_agent.api_v1_content."), method);
		}
		for (const n of ["hub_summary", "list_items", "get_item", "calendar", "library", "performance", "recommendations", "best_times", "list_ideas"]) eq(core.ENDPOINTS[n][1], "GET", n);
		for (const n of ["reschedule", "approve_item", "submit_for_approval", "weekly_plan", "generate_variants", "import_metrics"]) eq(core.ENDPOINTS[n][1], "POST", n);
		let failed = false; await core.api("nope").catch(() => { failed = true; }); must(failed, "unknown name is refused");
	});
	await test("no call sends a company from the browser", async () => {
		const src = require("fs").readFileSync(path.join(dir, "content_core.js"), "utf8");
		must(!/company|tenant/i.test(src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "")), "company in core");
	});

	await test("errors are plain: no traceback, no code, nothing long", () => {
		must(/did not work/.test(core.errorText({ message: "Traceback (most recent call last): File x.py" })));
		must(/did not work/.test(core.errorText(new Error("x".repeat(400)))));
		eq(core.errorText({ responseJSON: { _server_messages: JSON.stringify([JSON.stringify({ message: "<b>That time has passed.</b>" })]) } }), "That time has passed.");
		must(core.isAiLimit({ message: "Your AI limit reached this month" }) && core.isAiLimit({ code: "ai_limit" }) && !core.isAiLimit({ message: "Nope" }));
	});

	const now = new Date(2026, 11, 14, 10, 0);
	await test("calendar: grids are whole weeks and cover the month", () => {
		const g = cal.monthGrid(2026, 11, 1);
		must(g.length >= 5 && g.every((w) => w.length === 7), "shape");
		must(g.flat().filter((d) => d.inMonth).length === 31, "31 days");
		eq(g[0][0].date, "2026-11-30");
		eq(cal.weekDays(new Date(2026, 11, 16), 1).map((d) => d.day), [14, 15, 16, 17, 18, 19, 20]);
		eq(cal.range("week", new Date(2026, 11, 16), 1), ["2026-12-14", "2026-12-20"]);
		eq(cal.range("month", new Date(2026, 11, 16), 1)[0], "2026-11-30");
	});
	await test("calendar: items are grouped by day in time order; unscheduled ones are left out", () => {
		const d = cal.byDay([{ name: "b", scheduled_for: "2026-12-20 15:00:00" }, { name: "a", scheduled_for: "2026-12-20 08:00:00" }, { name: "c" }]);
		eq(d["2026-12-20"].map((x) => x.name), ["a", "b"]); eq(Object.keys(d), ["2026-12-20"]);
	});
	await test("calendar: a move keeps the time of day, and refuses past times, old posts and posts already out", () => {
		const it = { name: "p", status: "Scheduled", scheduled_for: "2026-12-20 15:30:00" };
		const mv = cal.moveTo(it, "2026-12-22", now); eq(mv.when, "2026-12-22 15:30:00"); eq(new Date(mv.iso).getTime(), new Date(2026, 11, 22, 15, 30).getTime(), "iso is the same moment");
		must(!cal.moveTo(it, "2026-12-10", now).ok, "past");
		must(!cal.moveTo({ name: "l", legacy: true, status: "Scheduled" }, "2026-12-22", now).ok, "legacy");
		must(!cal.moveTo({ name: "o", status: "Published" }, "2026-12-22", now).ok, "published");
		eq(cal.moveTo({ name: "n", status: "Draft" }, "2026-12-22", now).when, "2026-12-22 09:00:00");
	});
	await test("calendar: the keyboard nudge moves whole days", () => {
		const it = { status: "Approved", scheduled_for: "2026-12-20 09:00:00" };
		eq(cal.nudge(it, 1, now).when, "2026-12-21 09:00:00"); eq(cal.nudge(it, 7, now).when, "2026-12-27 09:00:00");
		must(!cal.nudge(it, -7, now).ok, "a week back is in the past");
	});

	await test("calendar: times more than 90 days away or under a minute ahead are refused before asking the server", () => {
		must(!cal.check(new Date(2026, 11, 14, 10, 0, 30), now).ok, "30 seconds ahead");
		must(cal.check(new Date(2026, 11, 14, 10, 5), now).ok, "five minutes ahead");
		must(!cal.check(new Date(2027, 5, 1, 9, 0), now).ok, "far away");
		must(/90 days/.test(cal.check(new Date(2027, 5, 1, 9, 0), now).message), "says why");
	});
	await test("calendar: a post the server says cannot be moved is locked with a plain reason", () => {
		must(/manager/.test(cal.lockedReason({ status: "Approved", can_reschedule: false })));
		eq(cal.lockedReason({ status: "Draft", can_reschedule: true }), "");
		must(!cal.moveTo({ name: "m", status: "Approved", can_reschedule: false, scheduled_for: "2026-12-20 09:00:00" }, "2026-12-22", now).ok);
	});
	await test("calendar: an approved post whose channel has no page or account chosen is stopped with a plain reason", () => {
		must(cal.missingAccount({ status: "Approved", no_account: ["facebook"] }).message.includes("choose where it posts"));
		eq(cal.missingAccount({ status: "Draft", no_account: ["facebook"] }), null);
		eq(cal.missingAccount({ status: "Approved", no_account: [] }), null);
	});
	await test("refusal codes become plain words and never reach the screen as codes", () => {
		const err = (code, msg) => ({ responseJSON: { content_error_code: code, _server_messages: JSON.stringify([JSON.stringify({ message: msg || "x", title: code })]) } });
		must(/page or account/.test(core.plainError(err("content_account_invalid"))));
		must(/Someone else changed/.test(core.plainError(err("content_revision_changed"))));
		must(/90 days/.test(core.plainError(err("content_time_far"))));
		eq(core.errorCode({ responseJSON: { _server_messages: JSON.stringify([JSON.stringify({ message: "m", title: "content_time_past" })]) } }), "content_time_past");
		eq(core.plainError(err("content_unknown", "Pick another day.")), "Pick another day.");
		must(core.isAiLimit(err("content_ai_limit")), "ai limit by code");
		must(core.STALE.includes("content_revision_changed") && !core.STALE.includes("content_time_past"));
		must(!core.failure(err("content_account_invalid")).includes("content_"), "no code on screen");
	});
	await test("ideas: each status offers its own moves and nothing else", () => {
		const acts = (st, extra) => (views.idea(Object.assign({ name: "I1", title: "t", status: st }, extra || {})).match(/data-act="(\w+)"/g) || []).map((x) => x.slice(10, -1));
		eq(acts("New"), ["make", "save", "dismiss"]);
		eq(acts("Saved"), ["make", "new", "dismiss"]);
		eq(acts("Dismissed"), ["new"]);
		eq(acts("Used", { item: "CITEM-1" }), ["open"]);
		eq(acts("Used"), []);
	});
	await test("a library card shows no raw id", () => {
		const h = views.libraryCard({ kind: "template", id: "CTPL-0001", title: "Eid caption", text: "hi" });
		must(!h.includes("CTPL-0001"), "id hidden");
	});

	process.stdout.write(JSON.stringify(results));
})();
