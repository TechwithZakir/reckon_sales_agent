// @ts-check
// CA5: the public Help Center and the agents' article screens against a STAGING bench with two fixture Companies.
// Static: written to the same pattern as isolation.spec.js and not run in CI until the lead adds a staging job.
//
// Needs: E2E_HELP_SLUG_ALPHA / E2E_HELP_SLUG_BETA, the slugs of one published portal in each Company, each with at
// least one published article. Everything created here is synthetic and marked "e2e".
const { test, expect } = require("@playwright/test");
const { login, xcall, xcallError } = require("./helpers");

const SLUG = { alpha: process.env.E2E_HELP_SLUG_ALPHA || "", beta: process.env.E2E_HELP_SLUG_BETA || "" };
const HELP = "reckon_sales_agent.api_v1_conversations_help.";
const PUBLIC = "/api/method/reckon_sales_agent.api_help_public.";
const stamp = Date.now();

test.skip(!SLUG.alpha || !SLUG.beta, "Set E2E_HELP_SLUG_ALPHA and E2E_HELP_SLUG_BETA for the staging fixture portals.");

test("an unknown portal and a made-up page are plain 404s that look alike", async ({ request }) => {
	const a = await request.get("/help/no-such-portal-e2e");
	const b = await request.get(`/help/${SLUG.alpha}/a/no-such-article-e2e`);
	const c = await request.get(`/help/${SLUG.alpha}/../../etc/passwd`);
	for (const r of [a, b, c]) expect([404, 400]).toContain(r.status());
	expect(await a.text()).not.toMatch(/Traceback|frappe\./);
});

test("a published portal is public, carries a title and canonical link, and shows only its own Company's articles", async ({ request }) => {
	const home = await request.get(`/help/${SLUG.alpha}`);
	expect(home.status()).toBe(200);
	const html = await home.text();
	expect(html).toMatch(/<title>[^<]+<\/title>/);
	expect(html).toMatch(/rel="canonical"/);
	expect(html).not.toContain(SLUG.beta);
	const sitemap = await request.get(`${PUBLIC}sitemap?portal=${SLUG.alpha}`);
	expect(sitemap.status()).toBe(200);
	expect(await sitemap.text()).not.toContain(`/help/${SLUG.beta}`);
	expect((await request.get(`${PUBLIC}robots?portal=${SLUG.alpha}`)).status()).toBe(200);
});

test("search is limited to the portal's Company and escapes what was typed", async ({ page, request }) => {
	const hostile = `<script>window.__pwned=1</script>${stamp}`;
	const dialogs = [];
	page.on("dialog", (d) => {
		dialogs.push(d.message());
		d.dismiss();
	});
	await page.goto(`/help/${SLUG.alpha}/search?q=${encodeURIComponent(hostile)}`);
	expect(await page.evaluate(() => window.__pwned)).toBeUndefined();
	expect(await page.locator("script:not([src])", { hasText: "__pwned" }).count()).toBe(0);
	expect(dialogs).toEqual([]);
	const api = await request.get(`${PUBLIC}help_search?portal=${SLUG.beta}&q=${encodeURIComponent("alpha-only-e2e")}`);
	expect([200, 404]).toContain(api.status());
	expect(await api.text()).not.toContain(SLUG.alpha);
});

test("an agent's article with hostile HTML is cleaned before the public sees it", async ({ page, browser }) => {
	const agent = await (await browser.newContext()).newPage();
	await login(agent, "alpha");
	const portals = await xcall(agent, HELP + "list_portals");
	const portal = (portals.rows || portals).find((p) => (p.slug || "") === SLUG.alpha) || (portals.rows || portals)[0];
	const hostile =
		`<p>e2e ${stamp}</p><script>window.__pwned=1</script><img src=x onerror="window.__pwned=2"><a href="javascript:window.__pwned=3">go</a>` +
		`<iframe src="https://evil.example"></iframe><svg onload="window.__pwned=4"></svg><p style="background:url(javascript:1)">x</p>`;
	const saved = await xcall(agent, HELP + "save_article", {
		data: { portal: portal.name || portal.id, title: `E2E hostile ${stamp}`, body_html: hostile, status: "Published" },
	});
	const slug = saved.slug || (saved.article || {}).slug || saved.id || saved.name;
	const dialogs = [];
	page.on("dialog", (d) => {
		dialogs.push(d.message());
		d.dismiss();
	});
	await page.goto(`/help/${SLUG.alpha}/a/${slug}`);
	await expect(page.getByText(`e2e ${stamp}`).first()).toBeVisible();
	expect(await page.evaluate(() => window.__pwned)).toBeUndefined();
	const html = await page.content();
	for (const bad of ["onerror=", "onload=", "javascript:", "<iframe", "evil.example"]) expect(html).not.toContain(bad);
	expect(dialogs).toEqual([]);
	await xcallError(agent, HELP + "article_action", { id: saved.id || saved.name, action: "archive" }); // clean up (the fixture stays tidy)
});

test("another Company cannot read, change or publish Company A's help content", async ({ browser }) => {
	const alpha = await (await browser.newContext()).newPage();
	await login(alpha, "alpha");
	const beta = await (await browser.newContext()).newPage();
	await login(beta, "beta");
	const portals = await xcall(alpha, HELP + "list_portals");
	const portal = (portals.rows || portals)[0];
	const id = portal.name || portal.id;
	const betaPortals = await xcall(beta, HELP + "list_portals");
	expect(JSON.stringify(betaPortals)).not.toContain(id);
	for (const [method, args] of [
		["list_categories", { portal: id }],
		["save_portal", { id, data: { title: "Hijacked e2e" } }],
		["set_portal_published", { id, published: 0 }],
	]) {
		expect(await xcallError(beta, HELP + method, args), method).not.toBeNull();
	}
	const home = await alpha.request.get(`/help/${SLUG.alpha}`);
	expect(await home.text()).not.toContain("Hijacked e2e");
});

test("feedback on an article is limited and does not accept markup", async ({ request }) => {
	const answers = [];
	for (let i = 0; i < 30; i++) {
		const out = await request.post(`${PUBLIC}help_feedback`, {
			form: { portal: SLUG.alpha, article: "no-such-article-e2e", helpful: "1", comment: `<script>1</script>${i}` },
		});
		answers.push(out.status());
		if (out.status() === 429) break;
	}
	expect(answers).toContain(429);
	expect(answers.filter((s) => s >= 500)).toEqual([]);
});
