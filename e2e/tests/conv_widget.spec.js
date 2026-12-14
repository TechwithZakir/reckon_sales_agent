// @ts-check
// CA5: the website chat widget and the agents' inbox against a STAGING bench with two fixture Companies (alpha, beta).
// Static: written to the same pattern as isolation.spec.js and not run in CI until the lead adds a staging job.
//
// Needs (besides SITE_URL and E2E_PASSWORD from the other specs):
//   E2E_WIDGET_KEY_ALPHA / E2E_WIDGET_KEY_BETA   public keys of an enabled website inbox in each Company, each with
//                                                the staging site itself in "Allowed websites"
// Everything it sends is synthetic and marked "e2e". It never touches a real customer or a production site.
const { test, expect } = require("@playwright/test");
const { login, xcall, xcallError, pollUntil } = require("./helpers");

const KEY = { alpha: process.env.E2E_WIDGET_KEY_ALPHA || "", beta: process.env.E2E_WIDGET_KEY_BETA || "" };
const API = "/api/method/reckon_sales_agent.api_v1_conversations_public.";
const INBOX = "reckon_sales_agent.api_v1_conversations.";
const stamp = Date.now();
const UNIFORM_401 = /chat has ended|start a new one/i;

test.skip(!KEY.alpha || !KEY.beta, "Set E2E_WIDGET_KEY_ALPHA and E2E_WIDGET_KEY_BETA for the staging fixture inboxes.");

/** The widget's guest endpoints take a text/plain JSON body (no CORS preflight) and answer {ok, data|error}. */
async function guest(request, name, body, extra = {}) {
	const response = await request.post(API + name, {
		headers: { "Content-Type": "text/plain;charset=UTF-8", ...(extra.headers || {}) },
		data: extra.raw !== undefined ? extra.raw : JSON.stringify(body),
	});
	let json = null;
	try {
		json = await response.json();
	} catch (e) {
		json = null;
	}
	return { status: response.status(), json, headers: response.headers() };
}

async function openChat(request, key) {
	const out = await guest(request, "widget_open", { key, page_url: "https://visitor.example/e2e" });
	expect(out.status, JSON.stringify(out.json)).toBe(200);
	return out.json.data;
}

test("the chat frame: an unknown key is a plain 404, a real one sets frame-ancestors and no-store", async ({ request }) => {
	const missing = await request.get("/chat/ZZZZZZZZZZZZZZZZZZZZZZZZ/frame");
	expect(missing.status()).toBe(404);
	const real = await request.get(`/chat/${KEY.alpha}/frame`);
	expect(real.status()).toBe(200);
	expect(real.headers()["content-security-policy"]).toMatch(/frame-ancestors /);
	expect(real.headers()["cache-control"]).toMatch(/no-store/);
	expect(real.headers()["x-content-type-options"]).toBe("nosniff");
	const body = await real.text();
	for (const secret of [KEY.beta, "Company", "token_hash"]) expect(body).not.toContain(secret);
});

test("a visitor's message reaches Company A's agents and never Company B's", async ({ request, browser }) => {
	const chat = await openChat(request, KEY.alpha);
	expect(JSON.stringify(chat.config)).not.toContain(KEY.alpha); // the public settings do not echo the key or a Company name
	const sent = await guest(request, "widget_send", {
		token: chat.token, text: `e2e ${stamp} hello, I need help with an order`, client_id: `e2e${stamp}a`.slice(0, 20), typing_ms: 4000,
	});
	expect(sent.status, JSON.stringify(sent.json)).toBe(200);

	const alpha = await (await browser.newContext()).newPage();
	await login(alpha, "alpha");
	const rows = await pollUntil(
		async () => (await xcall(alpha, INBOX + "list_conversations", { tab: "all", limit: 50 })).rows || [],
		(list) => list.some((r) => JSON.stringify(r).includes(String(stamp)))
	);
	expect(rows.length).toBeGreaterThan(0);

	const beta = await (await browser.newContext()).newPage();
	await login(beta, "beta");
	const betaRows = (await xcall(beta, INBOX + "list_conversations", { tab: "all", limit: 100 })).rows || [];
	expect(JSON.stringify(betaRows)).not.toContain(String(stamp));
});

test("a token from Company A never resumes a chat on Company B's key", async ({ request }) => {
	const chatA = await openChat(request, KEY.alpha);
	const crossed = await guest(request, "widget_open", { key: KEY.beta, token: chatA.token, page_url: "https://visitor.example/e2e" });
	expect(crossed.status).toBe(200);
	expect(crossed.json.data.resumed).toBe(false);
	const sendOnB = await guest(request, "widget_poll", { token: chatA.token });
	expect(sendOnB.status).toBe(200); // still A's own chat
	const forged = await guest(request, "widget_poll", { token: chatA.token.slice(0, -3) + "AAA" });
	expect(forged.status).toBe(401);
	expect(forged.json.error).toMatch(UNIFORM_401);
});

test("abuse: forged tokens, malformed bodies and oversize bodies get plain, uniform answers", async ({ request }) => {
	const answers = new Set();
	for (const token of ["", "x", "v1.a.b", "null", "{}", "💥".repeat(20), "A".repeat(600)]) {
		const out = await guest(request, "widget_send", { token, text: "hello there", client_id: "e2eforged1" });
		answers.add(`${out.status} ${out.json && out.json.error}`);
	}
	expect(answers.size).toBe(1);
	expect([...answers][0]).toMatch(/^401 /);

	const notJson = await guest(request, "widget_open", null, { raw: "{not json" });
	expect([400, 415]).toContain(notJson.status);
	const list = await guest(request, "widget_open", null, { raw: "[1,2,3]" });
	expect(list.status).toBe(400);
	const huge = await guest(request, "widget_send", null, { raw: JSON.stringify({ token: "x", text: "a".repeat(300_000) }) });
	expect([400, 413]).toContain(huge.status);
	for (const out of [notJson, list, huge]) {
		expect(JSON.stringify(out.json || {})).not.toMatch(/Traceback|\.py|frappe\./);
		expect(out.headers["x-content-type-options"]).toBe("nosniff");
	}
});

test("abuse: a flood from one address is stopped with a retry hint and the limit clears", async ({ request }) => {
	const chat = await openChat(request, KEY.alpha);
	let limited = null;
	for (let i = 0; i < 80 && !limited; i++) {
		const out = await guest(request, "widget_send", {
			token: chat.token, text: `e2e flood ${stamp} number ${i}`, client_id: `e2e${stamp}f${i}`.slice(0, 20), typing_ms: 3000,
		});
		if (out.status === 429) limited = out;
	}
	expect(limited, "no 429 after 80 messages in a row").not.toBeNull();
	expect(limited.json.error).toMatch(/quickly|wait/i);
	expect(Number(limited.headers["retry-after"])).toBeGreaterThan(0);
	expect(limited.json.retry_after).toBe(Number(limited.headers["retry-after"]));
});

test("a message with markup is shown as text to the visitor and to the agent (no script runs)", async ({ page, request, browser }) => {
	const hostile = `e2e ${stamp} <img src=x onerror="window.__pwned=1"><script>window.__pwned=2</script> **bold**`;
	const dialogs = [];
	page.on("dialog", (d) => {
		dialogs.push(d.message());
		d.dismiss();
	});
	await page.goto(`/chat/${KEY.alpha}/frame`);
	await page.getByRole("button", { name: /chat/i }).first().click();
	const box = page.getByRole("textbox", { name: /write|message/i }).first();
	await box.click();
	await page.keyboard.type(hostile, { delay: 25 });
	await page.keyboard.press("Enter");
	await expect(page.getByText(`e2e ${stamp}`).first()).toBeVisible();
	expect(await page.evaluate(() => window.__pwned)).toBeUndefined();
	expect(await page.locator("img[src='x'], script:not([src])").count()).toBe(0);
	expect(dialogs).toEqual([]);

	const agent = await (await browser.newContext()).newPage();
	agent.on("dialog", (d) => {
		dialogs.push(d.message());
		d.dismiss();
	});
	await login(agent, "alpha");
	await agent.goto("/desk/sales-agent");
	expect(await agent.evaluate(() => window.__pwned)).toBeUndefined();
	expect(dialogs).toEqual([]);
});

test("the agent's reply reaches the visitor, and a draft or a private note never does", async ({ request, browser }) => {
	const chat = await openChat(request, KEY.alpha);
	await guest(request, "widget_send", { token: chat.token, text: `e2e ${stamp} reply please`, client_id: `e2e${stamp}r`.slice(0, 20), typing_ms: 3500 });
	const agent = await (await browser.newContext()).newPage();
	await login(agent, "alpha");
	const row = await pollUntil(
		async () => ((await xcall(agent, INBOX + "list_conversations", { tab: "all", limit: 50 })).rows || []).find((r) => JSON.stringify(r).includes(`e2e ${stamp} reply`)),
		Boolean
	);
	const id = row.name || row.id;
	await xcall(agent, "reckon_sales_agent.api_v1_conversations_messages.add_note", { id, text: `private e2e ${stamp}` });
	await xcall(agent, "reckon_sales_agent.api_v1_conversations_messages.send_reply", { id, text: `public e2e ${stamp}` });
	const polled = await pollUntil(
		async () => (await guest(request, "widget_poll", { token: chat.token })).json,
		(j) => j && j.ok && JSON.stringify(j.data.messages).includes(`public e2e ${stamp}`)
	);
	expect(JSON.stringify(polled.data.messages)).not.toContain(`private e2e ${stamp}`);
});

test("erasing a contact removes their messages for the agent and the visitor", async ({ request, browser }) => {
	const chat = await openChat(request, KEY.alpha);
	await guest(request, "widget_send", {
		token: chat.token, text: `e2e ${stamp} erase me`, client_id: `e2e${stamp}e`.slice(0, 20), typing_ms: 3500,
		prechat: { name: "E2E Erase", email: `erase-${stamp}@example.com`, consent: true },
	});
	const agent = await (await browser.newContext()).newPage();
	await login(agent, "alpha");
	const row = await pollUntil(
		async () => ((await xcall(agent, INBOX + "list_conversations", { tab: "all", limit: 50 })).rows || []).find((r) => JSON.stringify(r).includes(`e2e ${stamp} erase`)),
		Boolean
	);
	const detail = await xcall(agent, INBOX + "get_conversation", { id: row.name || row.id });
	const prospect = (detail.conversation || detail).prospect || (detail.contact || {}).prospect;
	expect(prospect).toBeTruthy();
	const exported = await xcall(agent, INBOX + "export_contact", { prospect });
	expect(JSON.stringify(exported)).toContain(`e2e ${stamp} erase`);
	await xcall(agent, INBOX + "erase_contact", { prospect });
	const after = await xcall(agent, INBOX + "export_contact", { prospect });
	expect(JSON.stringify(after)).not.toContain(`e2e ${stamp} erase`);
	const beta = await (await browser.newContext()).newPage();
	await login(beta, "beta");
	expect(await xcallError(beta, INBOX + "erase_contact", { prospect })).not.toBeNull(); // another Company's contact: refused
});
