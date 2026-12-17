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
const pics = require(path.join(dir, "content_pics.js"));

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

	await test("library: a picture named like a file gets a readable title, a caption keeps its own", () => {
		const pic = { kind: "media", title: "media-tfvhq2itn7-r1.png", mediaType: "image", media: { asset: "A1", asset_type: "image", created: "2026-12-12 10:00:00" }, asset: "A1" };
		const t = views.libraryTitle(pic);
		must(!/media-|\.png/.test(t) && /12/.test(t), t);
		must(views.libraryTitle(Object.assign({}, pic, { mediaType: "video", media: { asset_type: "video", created: "2026-12-12 10:00:00" } })).includes("Video"), "video");
		eq(views.libraryTitle({ kind: "caption", title: "media-x-r1.png" }), "media-x-r1.png");
		eq(views.libraryTitle({ kind: "media", title: "Eid banner" }), "Eid banner");
		must(!views.libraryCard(pic).includes("media-tfvhq2itn7"), "the card no longer shows the file name");
	});
	await test("a dialog's missing text is said under the box, once, and never as a separate message", () => {
		const set = {}; let focused = 0;
		const dlg = { set_df_property: (f, k, v) => { set[f + "." + k] = v; }, get_field: () => ({ $input: { trigger: () => { focused += 1; } } }) };
		must(core.needText(dlg, "name", "   ", "<b>Give it a name.</b>") === false, "blank is refused");
		must(set["name.description"].includes("&lt;b&gt;") && focused === 1, "message escaped, focus returned to the box");
		must(core.needText(dlg, "name", " ok ", "x") === true && set["name.description"] === "", "text clears the message");
	});

	// ---- performance page extras
	await test("performance: freshness line says the age plainly and warns when stale", () => {
		must(views.freshness({ has_data: true, age_hours: 72, stale: true }).includes("3 days old"), "days");
		must(/warn/.test(views.freshness({ has_data: true, age_hours: 72, stale: true })), "stale warns");
		must(/ok/.test(views.freshness({ has_data: true, age_hours: 5, stale: false })) && views.freshness({ has_data: true, age_hours: 5 }).includes("5 hours old"));
		eq(views.freshness({ has_data: false }), ""); eq(views.freshness(null), "");
		must(!views.freshness({ has_data: true, age_hours: 1, message: "<script>x</script>" }).includes("<script"), "server text not echoed");
	});
	await test("performance: weekly list shows each week, the change sentence, and nothing when no posts", () => {
		const w = { weeks: [{ week_start: "2026-12-07", posts: 2, engagement: 40 }, { week_start: "2026-12-14", posts: 3, engagement: 60, in_progress: true }], change: { engagement_pct: -12.4 } };
		const h = views.weekly(w);
		must(h.includes("Week of 2026-12-07") && h.includes("(so far)") && h.includes("down 12%"), h);
		must(views.weekly({ weeks: [{ week_start: "2026-12-07", posts: 0 }] }) === "", "no posts, no list");
		must(views.weekly({ weeks: w.weeks, change: null }).includes("Week of"), "no change is fine");
		must(!views.weekly({ weeks: [{ week_start: "<img onerror=x>", posts: 1, engagement: 1 }] }).includes("<img"), "escaped");
	});
	await test("performance: notes are escaped and capped; an unknown rate says not reported, never 0%", () => {
		must(!views.notes(["<b>x</b>"]).includes("<b>x"), "escaped");
		eq((views.notes(Array.from({ length: 9 }, (_, i) => "n" + i)).match(/<li/g) || []).length, 6);
		eq(views.notes(null), "");
		eq(views.rateText({ rate_known: false, engagement_rate: 0 }), "not reported");
		eq(views.rateText({ rate_known: true, engagement_rate: 0.052 }), "5.2%");
	});

	// ---- composer: where to post
	await test("where to post: several accounts means empty until chosen, one account is chosen for you, a stale choice is dropped", () => {
		const two = [{ account: "A1" }, { account: "A2" }];
		eq(pics.accountFor(two, ""), ""); eq(pics.accountFor(two, "A2"), "A2"); eq(pics.accountFor(two, "GONE"), "");
		eq(pics.accountFor([{ account: "A1" }], ""), "A1"); eq(pics.accountFor([], "A1"), "");
	});
	await test("where to post: Approve, Schedule and Post now stay off until an account is chosen", () => {
		const accts = { facebook: [{ account: "A1" }, { account: "A2" }], linkedin: [{ account: "L1" }], tiktok: [{ account: "T1" }, { account: "T2" }] };
		const handFor = (ch) => ch === "tiktok";
		const miss = (saved) => pics.missingWhere(["facebook", "linkedin", "tiktok"], accts, (ch) => saved[ch], handFor);
		eq(miss({}), ["facebook"]); eq(miss({ facebook: "A2" }), []);
		const st = (status, missing) => pics.actionState({ status, manager: true, saved: true, issues: [], missing });
		must(st("Pending Approval", ["facebook"]).approve.off && !st("Pending Approval", []).approve.off, "approve");
		must(st("Approved", ["facebook"]).schedule.off && st("Approved", ["facebook"]).publish.off, "schedule and post now");
		must(!st("Approved", []).schedule.off && !st("Approved", []).publish.off);
		must(st("Failed", ["facebook"]).publish.off, "try again for a failed post");
		must(pics.actionState({ status: "Approved", manager: false, saved: true, missing: [] }).schedule === null, "writers get no schedule button");
		must(pics.actionState({ status: "Approved", manager: true, saved: false, missing: [] }).schedule.off, "unsaved changes switch it off");
		must(pics.actionState({ status: "Draft", manager: true, saved: true, issues: ["x"], missing: [] }).submit.off, "open issues block sending");
	});

	// ---- composer: pictures
	const refuse = (code, message, extra) => Object.assign({ responseJSON: { _server_messages: JSON.stringify([JSON.stringify({ title: code, message: message || "" })]) } }, extra || {});
	await test("pictures: first reply decides the next step (video page, budget, job already running, ask the cost)", () => {
		eq(pics.nextStep({ open_page: "video-studio" }), { step: "open_page", page: "video-studio" });
		const b = pics.nextStep({ estimate: { available: false, reason: "Budget used up" } });
		must(b.step === "budget" && b.text === "Budget used up");
		eq(pics.nextStep({ job_id: "J1", estimate: { available: true } }), { step: "job", id: "J1" });
		eq(pics.nextStep({ estimate: { available: true, estimated_cost: 0.2 } }).step, "ask");
		eq(pics.nextStep(null).step, "ask");
	});
	await test("pictures: a budget reason that is long, markup or a stack trace is replaced by plain words", () => {
		for (const bad of ["<b>x</b>".repeat(5) + "y".repeat(300), "Traceback (most recent call) foo.py", ""]) must(pics.budgetText(bad).startsWith("Your picture budget"), bad.slice(0, 20));
		eq(pics.budgetText("<i>Monthly limit</i> reached"), "Monthly limit reached");
	});
	await test("pictures: a refused request becomes a card with plain words and Try again (not for budget or AI limit)", () => {
		const budget = pics.requestProblem("image", refuse("content_budget"));
		must(budget.retry === "" && /budget/i.test(budget.text), "budget: no retry");
		const lim = pics.requestProblem("carousel", refuse("content_ai_limit"));
		must(lim.aiLimit === true && lim.retry === "" && /allowance/.test(lim.text), "ai limit");
		const other = pics.requestProblem("carousel", refuse("content_media_failed", "The picture service did not answer."));
		eq(other.retry, "carousel"); must(other.text.length > 0 && !other.text.includes("content_"), "plain");
		const html = pics.problemsHtml([other, budget]);
		eq((html.match(/data-media="carousel"/g) || []).length, 1); must(html.includes("Try again") && (html.match(/data-dropproblem/g) || []).length === 2);
		must(!/Try again/.test(pics.problemsHtml([budget])), "no Try again after a budget refusal");
	});
	await test("pictures: a card with an Open Video Studio page and no raw address", () => {
		const h = pics.problemsHtml([{ text: "Videos are made elsewhere", page: "video-studio", retry: "" }]);
		must(h.includes('data-go="video-studio"') && h.includes("Open Video Studio"));
	});
	await test("pictures: failed request offers Try again for its own kind; the error text is escaped", () => {
		const f = (kind) => pics.jobsHtml([{ job_id: "J1", kind, state: "failed", error: "<img src=x onerror=1>" }], []);
		must(f("image").includes('data-media="image"') && f("carousel").includes('data-media="carousel"'), "retry per kind");
		must(!f("image").includes("<img"), "escaped");
		must(pics.jobsHtml([{ job_id: "J1", kind: "image", state: "failed", error: "" }], []).includes("could not be made"), "plain fallback");
		must(pics.jobsHtml([{ job_id: "J1", kind: "carousel", state: "failed", error: "" }], []).includes("slides could not be made"));
	});
	await test("pictures: a failed quality check warns, offers Try again, and the picture can still be looked at", () => {
		for (const q of ["failed", { passed: false }, { state: "failed" }, { status: "failed" }]) must(pics.qualityFailed({ quality: q }), JSON.stringify(q));
		for (const q of [null, "passed", { passed: true }]) must(!pics.qualityFailed({ quality: q }));
		const h = pics.jobsHtml([{ job_id: "J1", kind: "image", state: "ready", quality: { passed: false }, pictures: [{ asset: "A1", revision: "R1", kind: "image" }] }], []);
		must(h.includes("quality check found problems") && h.includes('data-media="image"') && h.includes('data-usepic="J1"'), h);
		const ok = pics.jobsHtml([{ job_id: "J1", kind: "image", state: "ready", pictures: [{ asset: "A1", revision: "R1" }] }], []);
		must(!ok.includes("quality check") && !ok.includes("Try again"), "a good picture has no warning");
	});
	await test("pictures: slides are numbered, use the plural button, and have their own words in every state", () => {
		const two = [{ asset: "A1", revision: "R1" }, { asset: "A2", revision: "R2" }];
		const ready = pics.jobsHtml([{ job_id: "J1", kind: "carousel", state: "ready", pictures: two }], []);
		must(ready.includes("Slide 1") && ready.includes("Slide 2") && ready.includes("Use these pictures") && ready.includes("slides are ready"), ready);
		must(pics.jobsHtml([{ job_id: "J1", kind: "carousel", state: "working", tries: 0 }], []).includes("Making your slides"));
		must(pics.jobsHtml([{ job_id: "J1", kind: "carousel", state: "ready", needs_approval: true, pictures: two }], []).includes("slides are ready. They need to be approved"));
		must(pics.jobsHtml([{ job_id: "J1", kind: "image", state: "working", tries: 0 }], []).includes("Making your picture"));
	});
	await test("pictures: a request that is stuck offers Check again, and the poller stops asking", () => {
		const stuck = { job_id: "J1", kind: "image", state: "working", tries: pics.WORKING_LIMIT };
		must(pics.jobsHtml([stuck], []).includes('data-checkpic="J1"') && !pics.stillWorking(stuck));
		must(pics.stillWorking({ state: "working", tries: 3 }) && !pics.stillWorking({ state: "ready", tries: 0 }));
	});
	await test("pictures: after a reload the panel is restored from the post, minus finished, video and old requests", () => {
		const now = Date.parse("2026-12-17T10:00:00Z");
		const list = [{ job_id: "NEW", kind: "image", requested_at: "2026-12-17T09:00:00Z" }, { job_id: "OLD", kind: "image", requested_at: "2026-12-15T09:00:00Z" },
			{ job_id: "DONE", kind: "image", requested_at: "2026-12-17T09:30:00Z" }, { job_id: "VID", kind: "video", requested_at: "2026-12-17T09:30:00Z" },
			{ job_id: "SLIDES", kind: "carousel", requested_at: "2026-12-17T08:00:00Z" }, { job_id: "HAVE", kind: "image", requested_at: "2026-12-17T08:00:00Z" }, null, { kind: "image" }];
		const out = pics.restore([pics.newJob("HAVE", "image")], list, ["DONE"], now);
		eq(out.map((j) => j.job_id), ["HAVE", "NEW", "SLIDES"]);
		must(out.every((j) => j.state === "working" && j.tries === 0), "restored requests start by checking");
		eq(pics.restore(null, null, null, now), []);
	});
	await test("pictures: a picture card shows no signed address or token", () => {
		const h = pics.jobsHtml([{ job_id: "J1", kind: "image", state: "ready", pictures: [{ asset: "A1", revision: "R1", kind: "image", url: "https://drive.example/x?token=SECRET" }] }], []);
		must(!/SECRET|token=|drive\.example/.test(h), "no secret");
		must(h.includes("api_v1_media.asset_file"), "goes through the server file route");
	});

	process.stdout.write(JSON.stringify(results));
})();
