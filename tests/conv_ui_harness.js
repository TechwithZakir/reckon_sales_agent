/* Node harness for the Conversations screens (run by tests/test_ui_conv_node.py). Prints one JSON object: {name: "ok" | message}.
 * A fake server stands in for Frappe, so the pure builders, the function table and the live-update fallback run with no
 * browser. */
"use strict";
const path = require("path");
const dir = path.resolve(__dirname, "..", "reckon_sales_agent", "public", "js", "conv");
global.window = global;
global.document = { hidden: false, addEventListener() {}, removeEventListener() {} };
global.__ = (s, a) => String(s).replace(/\{(\d+)\}/g, (m, i) => (a && a[i] != null ? a[i] : m));
const rc = (global.rsa_conv = {});
const load = (f) => require(path.join(dir, f));
load("conv_i18n.js"); load("conv_api.js"); const Live = load("conv_live.js"); load("conv_list.js"); load("conv_thread.js"); load("conv_contact.js");
global.rsa_conv.permissions = () => ({}); load("conv_app.js");
global.$ = () => ({ appendTo() { return {}; }, on() {} }); const REP = load("conv_reports.js");
	const SETS = load("conv_settings.js");

const results = {};
const test = async (name, fn) => { try { await fn(); results[name] = "ok"; } catch (err) { results[name] = String(err && err.stack || err); } };
const must = (c, m) => { if (!c) throw new Error(m || "assertion failed"); };
const eq = (a, b, m) => must(JSON.stringify(a) === JSON.stringify(b), `${m || ""} expected ${JSON.stringify(b)} got ${JSON.stringify(a)}`);

const ATTACKS = [
	'<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '"><svg onload=alert(1)>', "'><iframe src=javascript:alert(1)>",
	'[x](javascript:alert(1))', 'javascript:alert(1)', 'https://a.example/"onmouseover="alert(1)', '<a href="javascript:alert(1)">x</a>',
	'**<b onclick=1>bold</b>**', '`<script>`', '@<img src=x onerror=alert(1)>', '- <style>*{}</style>', '&lt;script&gt;', '<!--', '\u202e<script>',
];
// After escaping, a "<" may only start one of our own tags.
const OWN = /^(b|strong|i|em|code|a|ul|li|br|span|\/b|\/strong|\/i|\/em|\/code|\/a|\/ul|\/li|\/span)\b/;
function onlyOwnTags(html) {
	const re = /<([^>]*)>?/g; let m;
	while ((m = re.exec(html))) if (!OWN.test(m[1])) return false;
	return !/\son[a-z]+\s*=/i.test(html.replace(/&quot;|&#39;/g, "")) || !/<[^>]*\son[a-z]+\s*=/i.test(html);
}
// For whole cards and bubbles (which hold our own structural tags): nothing the attacker typed may appear as a tag.
function clean(html, label) {
	must(!/<(script|img|iframe|style|svg onload|x|l|a href="javascript)[\s>]/i.test(html.replace(/<svg class="cv-i[^>]*>/g, "")), `${label}: attacker tag in ${html}`);
	must(!/href="\s*javascript:/i.test(html), `${label}: javascript link`);
	must(!/<[^>]*\son[a-z]+\s*=/i.test(html), `${label}: event handler attribute`);
}

(async () => {
	await test("escape", () => { eq(rc.e('<a href="x">&\'`'), "&lt;a href=&quot;x&quot;&gt;&amp;&#39;&#96;"); eq(rc.e(null), ""); });
	await test("safeUrl", () => {
		eq(rc.safeUrl("https://a.example/x"), "https://a.example/x"); eq(rc.safeUrl("javascript:alert(1)"), "");
		eq(rc.safeUrl("data:text/html,x"), ""); eq(rc.safeUrl("https://a.example/ x"), "");
	});
	await test("formatText xss", () => { for (const a of ATTACKS) { const h = rc.formatText(a); clean(h, a); must(onlyOwnTags(h), "foreign tag: " + h); } });
	await test("formatText marks", () => {
		must(rc.formatText("**hi**").includes("<b>hi</b>") || rc.formatText("**hi**").includes("<strong>"), "bold");
		const link = rc.formatText("see https://a.example/p?x=1&y=2 now");
		must(link.includes('rel="noopener noreferrer nofollow ugc"') && link.includes("&amp;y=2"), link);
		must(rc.formatText("- a\n- b").includes("<ul>"), "list");
	});
	await test("card xss", () => {
		const row = { name: "C1", display_id: '1"><b>', inbox: "I1", channel: '<x>', contact_name: ATTACKS[1], preview: ATTACKS[0], status: "Open",
			labels: ['<l>'], assigned_to: "a@b.c", priority: "<p>", unread: 3, sla_state: "Breached", last_activity_at: "2026-12-14 10:00:00" };
		const model = { inboxes: [{ name: "I1", title: ATTACKS[2] }], labels: [{ name: "<l>", title: ATTACKS[3], colour: "red" }], agents: [{ user: "a@b.c", full_name: ATTACKS[1] }] };
		const html = rc.list.cardHtml(row, { model, now: new Date("2026-12-14T12:00:00Z") });
		clean(html, "card"); must(html.includes("&lt;"), "escaped");
	});
	await test("message xss", () => {
		const base = { name: "M1", body_text: ATTACKS.join("\n"), sent_at: "2026-12-14 10:00:00", sender_name: ATTACKS[1], sender_user: "a@b.c" };
		for (const t of ["Incoming", "Outgoing", "Note", "Activity"]) {
			clean(rc.thread.messageHtml(Object.assign({}, base, { message_type: t }), { model: { agents: [] }, contactName: ATTACKS[0], grouped: false }), t);
		}
		clean(rc.thread.messageHtml(Object.assign({}, base, { message_type: "Outgoing", sender_type: "Assistant", delivery_status: "Pending approval", sources: [{ title: ATTACKS[1], url: "javascript:alert(1)" }] }), { model: { agents: [] }, contactName: "x" }), "draft");
		clean(rc.thread.messageHtml(Object.assign({}, base, { message_type: "Incoming", attachments: [{ name: ATTACKS[1], size: 5, drive_file_id: "SECRET-ID" }] }), { model: { agents: [] }, contactName: "x" }), "attach");
	});
	await test("attachments never expose a drive id or link", () => {
		const html = rc.thread.messageHtml({ name: "M", message_type: "Incoming", body_text: "x", sent_at: "2026-12-14 10:00:00", attachments: [{ name: "a.pdf", size: 2048, drive_file_id: "SECRET-ID", url: "https://signed.example/?sig=1" }] }, { model: {}, contactName: "x" });
		must(!html.includes("SECRET-ID") && !html.includes("signed.example"), html);
	});
	await test("contact card xss", () => {
		const html = rc.contact.cardHtml({ name: ATTACKS[1], email: ATTACKS[0], phone: '"><x>', bio: ATTACKS[1], social: { x: "javascript:alert(1)", y: ATTACKS[7], z: "https://ok.example/u" } }, { manage: true });
		clean(html, "contact"); must(html.includes("https://ok.example/u") && !/href="javascript/i.test(html), html);
	});
	await test("relTime", () => {
		const now = new Date("2026-12-14T12:00:00Z");
		eq(rc.relTime("2026-12-14 11:59:30", now), "now"); eq(rc.relTime("2026-12-14 11:55:00", now), "5m");
		eq(rc.relTime("2026-12-14 09:00:00", now), "3h"); eq(rc.relTime("2026-12-12 12:00:00", now), "2d");
		eq(rc.relTime("2026-11-01 12:00:00", now), "2026-11-01"); eq(rc.relTime("nonsense", now), ""); eq(rc.relTime(null, now), "");
	});
	await test("duration", () => { eq(rc.duration(0), "0m"); eq(rc.duration(351), "5h 51m"); eq(rc.duration(1500), "1d 1h"); eq(rc.duration(-4), "0m"); });
	await test("slaChip", () => {
		const now = new Date("2026-12-14T12:00:00Z");
		eq(rc.slaChip({ sla_state: "None" }, now), null); eq(rc.slaChip(null, now), null);
		const ok = rc.slaChip({ sla_state: "On time", sla_due_at: "2026-12-14 14:00:00" }, now); eq([ok.text, ok.tone, ok.breached], ["2h 0m", "ok", false]);
		const late = rc.slaChip({ sla_state: "Breached", sla_due_at: "2026-12-14 11:00:00" }, now); eq([late.text, late.tone, late.breached], ["-1h 0m", "bad", true]);
		eq(rc.slaChip({ sla_state: "Breached" }, now).breached, true); eq(rc.slaChip({ sla_state: "At risk" }, now).tone, "warn");
	});
	await test("slash and mention queries", () => {
		eq(rc.slashQuery("hello /gre"), "gre"); eq(rc.slashQuery("/"), ""); eq(rc.slashQuery("a/b"), null); eq(rc.slashQuery("see http://x"), null);
		eq(rc.mentionQuery("hi @Ra"), "Ra"); eq(rc.mentionQuery("mail a@b"), null);
	});
	await test("fillVariables", () => {
		eq(rc.fillVariables("Hi {{contact.name}} from {{ agent.name }} #{{conversation.id}} {{other}}", { "contact.name": "Sam", "agent.name": "Ann", "conversation.id": 7 }), "Hi Sam from Ann #7 {{other}}");
		eq(rc.fillVariables("{{contact.name}}", {}), "{{contact.name}}");
	});
	await test("groupMessages", () => {
		const m = (name, at, type, user) => ({ name, sent_at: at, message_type: type, sender_user: user, sender_type: "Agent" });
		const out = rc.groupMessages([m("1", "2026-12-14 10:00:00", "Outgoing", "a"), m("2", "2026-12-14 10:02:00", "Outgoing", "a"), m("3", "2026-12-14 10:30:00", "Outgoing", "a"), m("4", "2026-12-15 09:00:00", "Outgoing", "a")]);
		eq(out.map((x) => x.kind + (x.grouped ? "g" : "")), ["day", "msg", "msgg", "msg", "day", "msg"]);
	});
	await test("viewFor and buildQuery", () => {
		eq(rc.list.viewFor("my").tab, "mine"); eq(rc.list.viewFor("unattended").filters, { waiting: true });
		eq(rc.list.viewFor("label:L1").filters, { label: ["L1"] }); eq(rc.list.viewFor("team:T").filters, { team: "T" });
		eq(rc.list.viewFor("view:V", { views: [{ name: "V", filters: { priority: ["High"] } }] }).filters, { priority: ["High"] });
		const q = rc.list.buildQuery({ view: "all", status: "Open", text: " hi ", extra: { priority: ["High"], assignee: "me" }, tab: "mine" });
		eq(q, { tab: "mine", filters: { status: ["Open"], text: "hi", assignee: "me", priority: ["High"] } });
		must(!("company" in q.filters), "no company");
	});
	await test("phone chat box: between the top bar and the bottom navigation, above the keyboard", () => {
		const box = (o) => rc.phoneBox(Object.assign({ screen: 844, vvTop: 0, vvHeight: 844, barBottom: 56, navTop: 780 }, o));
		eq(box({}), { top: 56, height: 724 });
		eq(box({ barBottom: null, navTop: null }), { top: 0, height: 844 });
		eq(box({ vvHeight: 500 }), { top: 56, height: 444 }, "keyboard open");
		eq(box({ vvTop: 120, vvHeight: 500 }), { top: 120, height: 500 }, "page pushed up by the keyboard");
		eq(box({ vvHeight: 20 }), { top: 56, height: 0 });
	});
	await test("header keeps the button words and one status time for each screen size", () => {
		const html = rc.thread.headerHtml({ name: "C", display_id: 1, contact_name: "Sam", status: "Open", sla_state: "Breached", ai_mode: "Human only" }, { inboxes: [] }, {});
		must(html.includes('<span class="cv-btn-t">Resolve</span>') && html.includes("cv-sla-wide") && html.includes("data-act=\"hand-back\""), html);
	});
	// ---- the function table with a fake server
	const calls = [];
	rc.api.setTransport((method, args, http) => { calls.push({ method, args, http }); return Promise.resolve({ ok: true, data: { echo: args } }); });
	await test("reads are GET, writes are POST", async () => {
		await rc.api.call("listConversations", { filters: {} }); await rc.api.call("sendReply", { conversation: "C1", body_text: "x" });
		await rc.api.call("setStatus", { conversation: "C1", status: "Resolved" }); await rc.api.call("getCounts", {});
		eq(calls.map((c) => c.http), ["GET", "POST", "POST", "GET"]);
		must(calls[0].method.endsWith("api_v1_conversations.list_conversations"), calls[0].method);
	});
	await test("no company sent", async () => {
		for (const c of calls) must(!("company" in c.args) && !("tenant" in c.args), JSON.stringify(c.args));
	});
	await test("server error becomes a plain sentence", async () => {
		rc.api.setTransport(() => Promise.resolve({ ok: false, error: "That conversation is not yours." }));
		let msg = ""; try { await rc.api.call("assign", { conversation: "C" }); } catch (err) { msg = err.message; }
		eq(msg, "That conversation is not yours.");
		const sm = JSON.stringify([JSON.stringify({ message: "<b>Not allowed</b>" })]);
		eq(rc.api.plainError({ responseJSON: { _server_messages: sm } }), "Not allowed");
		const generic = rc.api.plainError({ responseText: "Traceback (most recent call last) secret", responseJSON: { exc: "Traceback secret" } });
		must(generic && !/Traceback|secret/.test(generic), generic);
	});
	await test("unknown endpoint is refused", async () => {
		let threw = false; try { await rc.api.call("nope", {}); } catch (err) { threw = true; } must(threw, "should throw");
	});
	await test("live: realtime hint refreshes after a short wait", async () => {
		const seen = []; rc.api.setTransport(() => Promise.resolve({ ok: true, data: { events: [], cursor: "1" } }));
		const live = new Live((ids) => seen.push(ids), () => {}); live.hint({ type: "message", conversation: "C9" }); live.hint({ conversation: "C9" });
		await new Promise((r) => setTimeout(r, 600)); eq(seen, [["C9"]]);
	});
	await test("live: polling fallback reports changes and keeps the cursor", async () => {
		const seen = []; let n = 0;
		rc.api.setTransport((method, args) => { n++; return Promise.resolve({ ok: true, data: n === 1 ? { events: [], cursor: "5" } : { events: [{ conversation: "C2" }], cursor: "6" } }); });
		const live = new Live((ids) => seen.push(ids), () => {});
		await live.poll(true); eq(live.cursor, "5"); await live.poll(); eq(seen, [["C2"]]); eq(live.cursor, "6");
	});
	await test("live: a failed poll marks the screen offline", async () => {
		const states = []; rc.api.setTransport(() => Promise.reject({ status: 0 }));
		const live = new Live(() => {}, (s) => states.push(s)); await live.poll(); eq(live.state.ok, false); must(states.length >= 1 && states[states.length - 1].ok === false, "state reported");
	});
	await test("settings: WhatsApp card shows the server's words escaped, the right buttons, no token", () => {
		const draw = (wa) => { let h = ""; SETS.ConvSettings.prototype.body_whatsapp.call({ wa }, { html: (x) => { h = x; return x; } }); return h; };
		const off = draw({ state: "not_connected", tone: "off", text: "Not connected <img src=x onerror=alert(1)>", can_connect: true, can_disconnect: false });
		must(/Connect WhatsApp/.test(off) && !/Disconnect/.test(off) && !/<img/.test(off), off);
		const old = draw({ state: "token_expired", tone: "warn", text: "Needs attention", can_connect: true, can_disconnect: true, number: "+8801", problem: "Sign in again" });
		must(/Reconnect/.test(old) && />Disconnect</.test(old) && /\+8801/.test(old) && /Sign in again/.test(old), old);
		const on = draw({ state: "connected", tone: "on", text: "Connected", can_connect: false, can_disconnect: true });
		must(/Check the connection/.test(on) && !/data-go="sales-channels"/.test(on), on);
	});
	await test("reports: busiest hours and rating trend from real shapes, empty states, no markup injection", () => {
		const hrs = Array.from({ length: 24 }, (_, h) => ({ hour: h, count: h === 9 ? 5 : 0 }));
		const h = REP.hours({ busiest_hours: hrs }); must(/09:00/.test(h) && /role="img"/.test(h), h);
		must(/no busy hour/.test(REP.hours({ busiest_hours: hrs.map((x) => ({ hour: x.hour, count: 0 })) })), "empty hours");
		const t = REP.ratingTrend({ csat_trend: [{ day: "2026-12-01", average: 4.5, count: 2 }] }); must(/4\.5/.test(t) && /role="img"/.test(t), t);
		must(/No customer ratings/.test(REP.ratingTrend({ csat_trend: [] })), "empty trend");
		const none = REP.table([{ key: "(none)", total: 2 }, { key: "(no label)", total: 1 }]); must(/Not set/.test(none) && /No label/.test(none) && !/\(none\)/.test(none), "unassigned row is plain words: " + none);
		const tbl = REP.table([{ key: "<img src=x onerror=alert(1)>", total: 3, median_first_response_minutes: 12, median_resolution_minutes: 90, sla_hit_rate: 80 }]);
		must(!/<img/.test(tbl) && /<caption/.test(tbl) && /12/.test(tbl) && /80%/.test(tbl), tbl);
		const tiles = REP.tiles({ total: 3, first_response_minutes: { median: 12 }, resolution_minutes: { median: 90 } }, { hit_rate: 80 }, { average: 4.2, count: 5 });
		must(!/–<\/b><span>typical[^]*–<\/b><span>typical/.test(tiles), "response times shown");
	});
	process.stdout.write(JSON.stringify(results));
	process.exit(0);
})();
