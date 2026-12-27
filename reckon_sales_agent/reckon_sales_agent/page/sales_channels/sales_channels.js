// Integrations: every channel and service the agents use, as a gallery of tiles. A tile shows the integration's
// state at a glance; opening it slides in a panel with its setup (sign-in, keys, webhook addresses, options).
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	// Extension registry: other apps add tiles and panels here (docs/integrations-extensions.md). Safe in any script
	// load order: whoever runs first creates it, and the Hub reads it at render time.
	const registry = (frappe.rsa_integrations = frappe.rsa_integrations || { extensions: [], register(ext) { this.extensions.push(ext); } });
	if (!registry.extensions) registry.extensions = [];
	if (!registry._watched) {
		registry._watched = true;
		const plain = registry.register;
		registry.register = function (ext) {
			const out = plain ? plain.call(this, ext) : this.extensions.push(ext);
			if (typeof this.on_change === "function") { try { this.on_change(); } catch (err) { console.error(err); } }
			return out;
		};
	}

	frappe.pages["sales-channels"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Integrations"), single_column: true });
		page.add_inner_button(__("Conversations"), () => frappe.set_route("sales-inbox"));
		page.add_inner_button(__("Agent Studio"), () => frappe.set_route("sales-agent"));
		wrapper.hub = new Hub(page);
	};
	frappe.pages["sales-channels"].on_page_show = (wrapper) => wrapper.hub && wrapper.hub.load();

	const API = "reckon_sales_agent.api_channels.";
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	// A browser's saved sign-in must never fill a settings box: it would put the user name "Administrator" into the field next to a secret key.
	const NOFILL = 'autocomplete="off" data-lpignore="true" data-1p-ignore="true" data-form-type="other"';

	// A provider's own error text (for example "(#200) Provide valid app ID") is not for business users.
	// Show a plain sentence that says what to do; the raw text stays in the server log only.
	const plain_error = (raw) => {
		const t = String(raw || "");
		const code = (t.match(/\(#(\d+)\)/) || [])[1] || "";
		if (code === "190" || /expired|invalid.*token|session has been invalidated/i.test(t)) return __("Facebook no longer accepts this connection. Sign in with Facebook again.");
		if (code === "200" || code === "10" || code === "299" || /permission/i.test(t)) return __("Facebook did not allow this. Ask your system provider to check the Meta app, then sign in with Facebook again.");
		if (code === "4" || code === "17" || code === "32" || code === "613" || /rate limit|too many/i.test(t)) return __("Facebook asked us to slow down. Try again in a few minutes.");
		if (/timed? ?out|connection|network/i.test(t)) return __("We could not reach the service. Try again in a few minutes.");
		if (/\b(401|403)\b|unauthori[sz]ed|forbidden|invalid.*(key|token|credential|secret)|bad credentials|authenticat/i.test(t)) return __("The service did not accept the saved key or sign-in. Check it in this panel, or sign in again.");
		if (/\b(5\d\d)\b|server error|unavailable|bad gateway/i.test(t)) return __("The service had a problem on its side. Try again in a few minutes.");
		return __("This connection needs attention. Press Test, or sign in again.");
	};

	// Line icons (24px grid, stroke) and letter marks for the social platforms.
	const ICONS = {
		mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
		send: '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/>',
		whatsapp: '<path d="M3 21l1.6-4.6A8.5 8.5 0 1 1 8 19.6z"/><path d="M9 9.5c.3 2 2.5 4.2 4.5 4.5l1-1.2 2 .9c-.3 1.2-1.4 1.8-2.6 1.6-3-.6-5.4-3-6-6-.2-1.2.4-2.3 1.6-2.6l.9 2z"/>',
		chat: '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 10h8M8 13h5"/>',
		sms: '<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M9 7h6M9 10h4"/><circle cx="12" cy="18" r=".8"/>',
		phone: '<path d="M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 3 5a2 2 0 0 1 2-2z"/>',
		wave: '<path d="M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A17 17 0 0 1 3 5a2 2 0 0 1 2-2z"/><path d="M15 3a6 6 0 0 1 6 6M15 7a2 2 0 0 1 2 2"/>',
		mic: '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4M8 22h8"/>',
		spark: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 17l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z"/>',
		cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
		form: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
		shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
		search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
		close: '<path d="M6 6l12 12M18 6 6 18"/>',
		copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>',
		arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
	};
	const icon = (name, size = 20) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor"
		stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.spark}</svg>`;

	const CATEGORIES = [["all", __("All")], ["messaging", __("Messaging")], ["social", __("Social & leads")],
		["voice", __("Calls & SMS")], ["email", __("Email")], ["files", __("Files")], ["ai", __("AI & team")]];
	// Every tile the gallery can show for this person: the tiles, the extensions' tiles, and the system provider's (staff only).
	const all_tiles = (d) => [...INTEGRATIONS, ...ext_tiles(), ...(d.is_vendor ? PLATFORM_TILES : [])];
	const STATE_LABEL = { on: __("Connected"), warn: __("Needs attention"), off: __("Not connected"), na: __("Unavailable") };
	// A system-settings card only holds settings: its badge says On or Off, never Connected or Not connected.
	const state_word = (item, state, text) => (item.platform ? text || STATE_LABEL[state] : STATE_LABEL[state]);

	// What a non-technical owner should ask their IT person for, per integration. Plain words; no jargon.
	const IT_NOTES = {
		google_drive: [__("Someone who can sign in to the Google account that should keep your files")],
		whatsapp: [__("A WhatsApp Business account with a phone number that is not used on the normal WhatsApp app"), __("Access to the company’s Facebook Business account to approve the connection")],
		whatchimp: [__("The WhatChimp API token and phone number ID"), __("Confirmation that the WhatChimp plan allows sending through its API")],
		facebook: [__("Admin access to the Facebook Page"), __("Someone who can sign in to Facebook and tick the Pages to connect")],
		instagram: [__("An Instagram professional account linked to a Facebook Page"), __("Admin access to that Facebook Page")],
		linkedin: [__("Admin access to the LinkedIn company page"), __("Someone who can sign in to LinkedIn and approve the connection")],
		x: [__("An X developer account on a paid plan that allows posting"), __("Someone who can sign in to the company X account and approve the connection")],
		tiktok: [__("A TikTok developer app approved for posting videos"), __("Someone who can sign in to the company TikTok account and approve the connection")],
		youtube: [__("A Google Cloud project with the YouTube API turned on and the app verified by Google"), __("Someone who can sign in to the company YouTube channel and approve the connection")],
		meta_leads: [__("Admin access to the Facebook Page that runs the lead ads"), __("Permission to read leads on that Page")],
		linkedin_leads: [__("Admin access to the LinkedIn ad account"), __("Approval from LinkedIn for lead form access")],
		twilio: [__("The Twilio Account SID and Auth Token"), __("A Twilio phone number (and a Messaging Service ID if you want RCS)"), __("Someone to paste our web addresses into the Twilio console")],
		voice_ai: [__("Twilio connected first"), __("Agreement from your team that callers are told it is an AI assistant")],
		sms: [__("The SMS provider API key and sender ID (BulkSMSBD or SSL Wireless)"), __("Our server’s address added to the provider’s allowed list, if they ask for one")],
		asterisk: [__("The address of the office phone system (HTTPS) and a user name and password for it"), __("Your 09-series number from the phone provider")],
		email: [__("An outgoing email account on the company domain, or an API key from an email service"), __("Someone who can add SPF and DKIM records to the domain’s DNS")],
		brevo: [__("A Brevo account (the free plan sends 300 emails a day) and its API key"), __("The sender email address verified in Brevo"), __("Someone to add Brevo’s DNS records to the domain")],
		sendgrid: [__("A SendGrid API key and a verified sender address"), __("Someone to add SendGrid’s DNS records to the domain")],
		webchat: [__("The list of websites where the chat may appear"), __("Someone who can paste one line of code into the website")],
		ai: [__("Nothing: your system provider chooses the AI. Ask them if it shows as off.")],
		autopilot: [__("Nothing technical. Decide with your manager what the AI may answer on its own.")],
	};

	function it_message(item, d) {
		const lines = (IT_NOTES[item.key] || []).map((t) => "- " + t);
		if (!lines.length) return "";
		return [__("Hello,"), "",
			__("We are connecting “{0}” to our Reckon Sales Agent ({1}). Could you please arrange the following?", [item.name, window.location.origin]), "",
			...lines, "", __("Please send the values to me by a safe channel (not in a group chat). Thank you."),
		].join("\n");
	}

	function it_block(item, d) {
		const list = IT_NOTES[item.key];
		if (!list || !list.length) return "";
		return `<div class="sch-it"><b>${__("Ask your IT person for")}</b><ul>${list.map((t) => `<li>${e(t)}</li>`).join("")}</ul>
			<button class="btn btn-default btn-xs sch-it-copy">${__("Copy a message for your IT person")}</button></div>`;
	}

	// The gallery. ``state(d)`` -> [on|warn|off|na, short text]; ``body(d)`` -> the panel; ``bind($p, d)`` wires it.
	const INTEGRATIONS = [
		{ key: "google_drive", cat: "files", name: __("Google Drive"), glyph: "form", color: "#1a73e8",
			desc: __("Your own Google Drive keeps the pictures, videos and files you make"),
			state: (d) => !d.drive.ready ? ["na", __("Waiting for the system provider")]
				: d.drive.state === "connected" ? (d.drive.folder ? ["on", d.drive.account] : ["warn", __("Choose a folder")])
				: d.drive.state === "missing" ? ["off", __("Not connected")] : ["warn", __("Connect again")] },
		{ key: "autopilot", cat: "ai", name: __("AI autopilot & team"), glyph: "spark", color: "#7c3aed",
			desc: __("Answer simple chats at once, share conversations among your team"),
			state: (d) => d.fast.auto_answer ? ["on", __("Autopilot on")] : ["off", __("Every reply waits for approval")] },
		{ key: "ai", cat: "ai", name: __("AI model"), glyph: "cpu", color: "#0f766e",
			desc: __("The AI behind every agent, chosen by your system provider"),
			state: (d) => d.ai.error ? ["warn", d.ai.error] : d.ai.on ? ["on", `${d.ai.label}${d.ai.model ? " · " + d.ai.model : ""}`] : ["off", __("AI is off")] },
		{ key: "webchat", cat: "messaging", name: __("Website chat is now in Conversations"), glyph: "chat", color: "#db2777",
			desc: __("Set up and manage the website chat in Chat and channels"),
			state: (d) => { const p = d.webchat.pointer || { state: "off", count: 0 };
				return p.state === "on" ? ["on", (p.count === 1 ? __("On: 1 website chat") : __("On: {0} website chats", [p.count]))]
					: p.state === "warn" ? ["warn", __("Needs attention: no website is allowed yet")] : ["off", __("Not connected")]; } },
		{ key: "whatsapp", cat: "messaging", name: "WhatsApp", glyph: "whatsapp", color: "#16a34a",
			desc: __("WhatsApp Business Cloud API: replies, templates, opt-ins"),
			state: (d) => !d.whatsapp.installed ? ["na", __("App not installed")] : d.whatsapp.enabled && d.whatsapp.account ? ["on", d.whatsapp.account] : d.whatsapp.enabled ? ["warn", d.is_vendor ? __("Choose an account") : __("Connect your number")] : ["off", __("Off")] },
		{ key: "whatchimp", cat: "messaging", name: "WhatChimp", glyph: "whatsapp", color: "#25d366",
			desc: __("WhatsApp text messages through WhatChimp, inside the 24-hour window"),
			state: (d) => d.whatsapp.provider === "WhatChimp" ? (d.values.whatchimp_api_token ? ["on", __("Sending")] : ["warn", __("Needs a token")]) : ["off", __("Not used")] },
		{ key: "facebook", cat: "social", name: __("Facebook & Messenger"), mark: "f", color: "#1877f2",
			desc: __("Pages: approved posts, Messenger chats, buying comments"),
			state: (d) => social(d, ["Facebook Page"]) },
		{ key: "instagram", cat: "social", name: "Instagram", mark: "ig", color: "#c13584",
			desc: __("Professional accounts: posts, messages and comments"),
			state: (d) => social(d, ["Instagram"]) },
		{ key: "linkedin", cat: "social", name: __("LinkedIn pages"), mark: "in", color: "#0a66c2",
			desc: __("Company pages you administer: approved posts"),
			state: (d) => d.linkedin_ready ? social(d, ["LinkedIn"]) : ["na", __("Waiting for the system provider")] },
		{ key: "meta_leads", cat: "social", name: __("Meta lead ads"), glyph: "form", color: "#1877f2",
			desc: __("Facebook and Instagram lead forms, in real time, with a call task"),
			state: (d) => social(d, ["Facebook Page"], __("Through your Facebook Pages")) },
		{ key: "linkedin_leads", cat: "social", name: __("LinkedIn lead forms"), glyph: "form", color: "#0a66c2",
			desc: __("Lead Gen form answers every hour, with a call task"),
			state: (d) => d.linkedin_ready ? social(d, ["LinkedIn Lead Gen"]) : ["na", __("Waiting for the system provider")] },
		{ key: "x", cat: "social", name: "X", mark: "X", color: "#111827",
			desc: __("Posts to your company X account, once X has approved the app"),
			state: (d) => own_social(d, ["X"]) },
		{ key: "tiktok", cat: "social", name: "TikTok", mark: "tt", color: "#fe2c55",
			desc: __("Short videos to your company TikTok account, once TikTok has approved the app"),
			state: (d) => own_social(d, ["TikTok"]) },
		{ key: "youtube", cat: "social", name: __("YouTube Shorts"), mark: "yt", color: "#dc2626",
			desc: __("Short videos to your YouTube channel, once Google has approved the app"),
			state: (d) => own_social(d, ["YouTube Shorts"]) },
		{ key: "twilio", cat: "voice", name: "Twilio", glyph: "wave", color: "#e11d48",
			desc: __("Calls, recordings, SMS and RCS from one account"),
			state: (d) => d.twilio.ready ? ["on", [d.twilio.calls && __("Calls"), d.twilio.sms && "SMS/RCS", d.twilio.voice_ai && __("Voice AI")].filter(Boolean).join(" · ") || __("Connected")] : ["off", __("Not connected")] },
		{ key: "voice_ai", cat: "ai", name: __("AI voice assistant"), glyph: "mic", color: "#9333ea",
			desc: __("Answers incoming calls from your approved facts, connects a person for the rest"),
			state: (d) => !d.twilio.ready ? ["na", __("Needs Twilio")] : d.twilio.voice_ai ? ["on", __("Answering calls")] : ["off", __("Off")] },
		{ key: "sms", cat: "voice", name: __("SMS (Bangladesh)"), glyph: "sms", color: "#ea580c",
			desc: __("BulkSMSBD, SSL Wireless or the platform gateway"),
			state: (d) => !d.sms.enabled ? ["off", __("Off")] : d.sms.configured ? ["on", __(d.sms.provider)] : ["warn", __("Needs keys")] },
		{ key: "asterisk", cat: "voice", name: __("Office phone (Asterisk)"), glyph: "phone", color: "#475569",
			desc: __("Your own PBX and a Bangladeshi IPTSP SIP trunk"),
			state: (d) => d.phone.provider === "Asterisk (SIP)" ? (d.phone.asterisk ? ["on", __("Click-to-call on")] : ["warn", __("Needs the ARI address")]) : ["off", __("Not used")] },
		{ key: "email", cat: "email", name: __("Email"), glyph: "mail", color: "#2563eb",
			desc: __("Your outgoing mailbox for replies and campaigns"),
			state: (d) => d.twilio.email ? ["on", __("Through SendGrid")] : d.email.provider === "Brevo" ? (d.values.brevo_api_key ? ["on", __("Through Brevo")] : ["warn", __("Needs an API key")]) : d.email.account ? ["on", d.email.account] : ["warn", __("No outgoing account")] },
		{ key: "brevo", cat: "email", name: "Brevo", glyph: "send", color: "#0b996e",
			desc: __("Email API for campaigns. Free plan: 300 emails a day, each business signs up for its own"),
			state: (d) => d.email.provider === "Brevo" ? (d.values.brevo_api_key ? ["on", __("Sending")] : ["warn", __("Needs an API key")]) : ["off", __("Not used")] },
		{ key: "sendgrid", cat: "email", name: "Twilio SendGrid", glyph: "send", color: "#0284c7",
			desc: __("High-volume email with bounce and spam-report tracking"),
			state: (d) => d.twilio.email ? (d.values.sendgrid_api_key ? ["on", __("Sending")] : ["warn", __("Needs an API key")]) : ["off", __("Not used")] },
	];

	// The system provider's tiles: shown and saved only to vendor roles (the server checks too).
const PLATFORM_TILES = [
    { key: "platform_google", cat: "platform", platform: true, name: __("Google Drive app"), mark: "G", color: "#1a73e8",
        desc: __("One Google app for every customer, so each can connect its own Drive"),
        state: (d) => d.platform.google_client_id && d.platform.google_client_secret ? ["on", __("App set up")]
            : d.platform.google_client_id ? ["warn", __("Needs the secret")] : d.drive.ready ? ["on", __("Set in site config")] : ["off", __("Not set up")] },
    { key: "platform_ai", cat: "platform", platform: true, name: __("AI provider and model"), glyph: "cpu", color: "#0f766e",
        desc: __("The AI for every customer; customers may bring their own if you allow it"),
        state: (d) => {
            const p = d.platform;
            if (!p.ai_enabled) return ["off", __("Off")];
            return p.anthropic_api_key || p.openai_api_key || p.local_ai_base_url ? ["on", p.ai_provider || ""] : ["warn", __("Needs a key")];
        } },
    { key: "platform_meta", cat: "platform", platform: true, name: __("Meta app"), mark: "f", color: "#1877f2",
        desc: __("One app for every customer: Pages, Instagram, Messenger and lead ads"),
        state: (d) => d.platform.meta_app_id && d.platform.meta_app_secret ? ["on", __("App set up")]
            : d.platform.meta_app_id ? ["warn", __("Needs the secret")] : ["off", __("Not set up")] },
    { key: "platform_linkedin", cat: "platform", platform: true, name: __("LinkedIn app"), mark: "in", color: "#0a66c2",
        desc: __("One app for every customer: company pages and Lead Gen forms"),
        state: (d) => d.platform.linkedin_client_id && d.platform.linkedin_client_secret ? ["on", __("App set up")]
            : d.platform.linkedin_client_id ? ["warn", __("Needs the secret")] : ["off", __("Not set up")] },
    { key: "platform_transcription", cat: "platform", platform: true, name: __("Call transcription"), glyph: "mic", color: "#9333ea",
        desc: __("Transcribes recorded calls and writes the summary to the CRM"),
        state: (d) => !d.platform.transcription_enabled ? ["off", __("Off")] : ["on", d.platform.transcription_provider || ""] },
    { key: "platform_openai", cat: "platform", platform: true, name: __("OpenAI"), glyph: "cpu", color: "#10a37f",
        desc: __("OpenAI models for customers who use OpenAI"),
        state: (d) => d.platform.openai_api_key ? ["on", d.platform.openai_model || ""] : ["off", __("Not set up")] },
    { key: "platform_local_ai", cat: "platform", platform: true, name: __("Local AI server"), glyph: "cpu", color: "#475569",
        desc: __("An OpenAI-compatible server you run, such as Ollama or vLLM"),
        state: (d) => d.platform.local_ai_base_url ? ["on", d.platform.local_ai_model || ""] : ["off", __("Not set up")] },
    { key: "platform_places", cat: "platform", platform: true, name: __("Google Places"), glyph: "search", color: "#ea4335",
        desc: __("Finds businesses through Google Places, with the Google Maps data rules"),
        state: (d) => !d.platform.places_enabled ? ["off", __("Off")] : d.platform.google_places_api_key ? ["on", __("On")] : ["warn", __("Needs a key")] },
    { key: "platform_serpapi", cat: "platform", platform: true, name: __("SerpAPI"), glyph: "search", color: "#0ea5e9",
        desc: __("Google Maps and Google Search results through SerpAPI"),
        state: (d) => !(d.platform.serpapi_enabled || d.platform.search_serpapi_enabled) ? ["off", __("Off")] : d.platform.serpapi_api_key ? ["on", __("On")] : ["warn", __("Needs a key")] },
    { key: "platform_apify", cat: "platform", platform: true, name: __("Apify"), glyph: "search", color: "#0f172a",
        desc: __("The Apify actor that scrapes Google Maps"),
        state: (d) => !d.platform.apify_enabled ? ["off", __("Off")] : d.platform.apify_api_token ? ["on", __("On")] : ["warn", __("Needs a token")] },
    { key: "platform_scrapingdog", cat: "platform", platform: true, name: __("Scrapingdog"), glyph: "search", color: "#16a34a",
        desc: __("Google Maps and Google Search results through Scrapingdog"),
        state: (d) => !(d.platform.scrapingdog_enabled || d.platform.search_scrapingdog_enabled) ? ["off", __("Off")] : d.platform.scrapingdog_api_key ? ["on", __("On")] : ["warn", __("Needs a key")] },
    { key: "platform_scrapingbee", cat: "platform", platform: true, name: __("ScrapingBee"), glyph: "search", color: "#f59e0b",
        desc: __("Google Maps and Google Search results through ScrapingBee"),
        state: (d) => !(d.platform.scrapingbee_enabled || d.platform.search_scrapingbee_enabled) ? ["off", __("Off")] : d.platform.scrapingbee_api_key ? ["on", __("On")] : ["warn", __("Needs a key")] },
    { key: "platform_brave", cat: "platform", platform: true, name: __("Brave Search"), glyph: "search", color: "#fb542b",
        desc: __("Web search, places and page context from Brave"),
        state: (d) => !d.platform.brave_enabled ? ["off", __("Off")] : d.platform.brave_api_key ? ["on", __("On")] : ["warn", __("Needs a key")] },
    { key: "platform_search", cat: "platform", platform: true, name: __("Google Search"), glyph: "search", color: "#4285f4",
        desc: __("Terms, country and language for lead search on Google results"),
        state: (d) => d.platform.search_terms_ack ? ["on", __("Terms accepted")] : ["warn", __("Terms not accepted")] },
    { key: "platform_routing", cat: "platform", platform: true, name: __("Lead routing"), glyph: "form", color: "#334155",
        desc: __("Which provider each lookup uses by default; the others join Smart Sources"),
        state: () => ["on", __("Default set")] },
    { key: "platform_research", cat: "platform", platform: true, name: __("Website research"), glyph: "form", color: "#0d9488",
        desc: __("How the agents read a lead's website: politeness, limits and size"),
        state: (d) => d.platform.research_enabled ? ["on", __("On")] : ["off", __("Off")] },
    { key: "platform_social", cat: "platform", platform: true, name: __("Social publishing"), glyph: "send", color: "#0284c7",
        desc: __("Publishing approved posts to Facebook, Instagram and LinkedIn: API versions"),
        state: (d) => d.platform.social_enabled ? ["on", __("On")] : ["off", __("Off")] },
    { key: "platform_email_events", cat: "platform", platform: true, name: __("Email delivery events"), glyph: "mail", color: "#2563eb",
        desc: __("Bounces and spam reports from your email provider reach the do-not-contact list"),
        state: (d) => d.platform.email_webhook_secret ? ["on", __("Signed")] : ["warn", __("Needs a signing secret")] },
    { key: "platform_plans", cat: "platform", platform: true, name: __("Plans and limits"), glyph: "shield", color: "#475569",
        desc: __("Monthly limits per Company, research budgets and internal companies"),
        state: (d) => d.platform.monthly_message_limit || d.platform.monthly_ai_limit ? ["on", __("Limits set")] : ["warn", __("No limits set")] },
    { key: "platform_experimental", cat: "platform", platform: true, name: __("Experimental browsers"), glyph: "cpu", color: "#b91c1c",
        desc: __("Headless browsers for Google Maps and Search: off unless you have reviewed the terms"),
        state: (d) => d.platform.maps_browser_enabled || d.platform.search_browser_enabled ? ["warn", __("On")] : ["off", __("Off")] },
];

// Extension tiles carry a back-reference to their extension so Hub.open can use its body and bind.
function ext_tiles() {
	const out = [];
	(registry.extensions || []).forEach((x) => {
		if (!x || !Array.isArray(x.tiles)) return;
		x.tiles.forEach((t) => { if (t && t.key) out.push(Object.assign({}, t, { _ext: x, glyph: t.glyph || "spark", color: t.color || "#475569", name: __(t.name || t.key), desc: t.desc ? __(t.desc) : "" })); });
	});
	return out;
}
function ext_categories() {
	const out = [], seen = new Set(CATEGORIES.map((c) => c[0]));
	(registry.extensions || []).forEach((x) => (x && Array.isArray(x.categories) ? x.categories : []).forEach((c) => {
		if (Array.isArray(c) && c[0] && !seen.has(c[0])) { seen.add(c[0]); out.push([c[0], c[1] || c[0]]); }
	}));
	return out;
}
// A failing extension shows as an "Unavailable" tile; it never breaks the page.
function tile_state(i, d) {
	try {
		const r = i.state(d);
		if (Array.isArray(r) && STATE_LABEL[r[0]]) return [r[0], r[1] == null ? "" : String(r[1])];
	} catch (err) { console.error("Integration extension state failed", i.key, err); }
	return ["na", __("Unavailable")];
}

// X, TikTok and YouTube Shorts: no sign-in yet; posts go out by hand until the owner turns publishing on.
function own_social(d, platforms) {
		const live = d.accounts.filter((a) => platforms.includes(a.platform) && a.enabled);
		return live.length ? ["on", live.length === 1 ? live[0].account_name : __("{0} accounts", [live.length])] : ["off", __("Not connected")];
	}

function social(d, platforms, onText) {
		const rows = d.accounts.filter((a) => platforms.includes(a.platform));
		if (rows.some((a) => a.enabled && a.last_error)) return ["warn", __("Reconnect needed")];
		const live = rows.filter((a) => a.enabled);
		if (live.length) return ["on", onText || (live.length === 1 ? live[0].account_name : __("{0} accounts", [live.length]))];
		return platforms.some((p) => p.startsWith("LinkedIn")) || d.meta_ready ? ["off", __("Not connected")] : ["na", __("Waiting for the system provider")];
	}

	class Hub {
		constructor(page) {
			this.page = page;
			this.cat = "all";
			this.q = "";
			this.$root = $('<div class="sch"></div>').appendTo(page.main);
			this.$root.html(`<div class="rsa-loading" role="status" aria-live="polite"><div>${__("Loading…")}</div><div class="rsa-loading-bar short"></div><div class="rsa-loading-bar"></div><div class="rsa-loading-bar mid"></div></div>`);
			// An extension that registers after the page is shown appears at once.
			registry.on_change = () => { if (this.data) this.render(this.data); };
			$(document).off("keydown.schhub").on("keydown.schhub", (ev) => { if (ev.key === "Escape") this.close(); });
		}

		call(method, args) {
			return frappe.xcall(API + method, this.company ? { ...(args || {}), company: this.company } : (args || {}));
		}

		load() {
			const params = new URLSearchParams(window.location.search);
			if (params.get("connected")) frappe.show_alert({ message: (Number(params.get("connected")) === 1 ? __("Connected 1 account.") : __("Connected {0} accounts.", [params.get("connected")])), indicator: "green" });
			if (params.get("connect_error")) frappe.msgprint({ title: __("Not connected"), message: e(plain_error(params.get("connect_error"))), indicator: "orange" });
			if (params.get("skipped")) frappe.msgprint({ title: __("Some pages were not connected"), message: e(params.get("skipped")), indicator: "orange" });
			if (params.get("connected") || params.get("connect_error")) window.history.replaceState(null, "", window.location.pathname);
			return this.call("overview").then((d) => this.render(d));
		}

		// ------------------------------------------------------------ gallery
		company_switch(d) {
			return `<label class="sch-company"><span>${icon("shield", 15)} ${__("Company")}</span><select class="form-control sch-co">${(d.companies || []).map((c) => `<option ${c === d.company ? "selected" : ""}>${e(c)}</option>`).join("")}</select></label>`;
		}

		render(d) {
			d.ext = d.ext || {};
			this.data = d;
			// The same tiles as the filter chips below count when no category and no search is chosen (they must agree).
			const states = all_tiles(d).map((i) => tile_state(i, d)[0]);
			const connected = states.filter((s) => s === "on").length, attention = states.filter((s) => s === "warn").length;
			const available = states.filter((s) => s === "off").length;
			this.$root.html(`
				<div class="sch-hero">
					<div><h2>${__("Integrations")}</h2>
						<p>${__("Connect the channels your leads use. Each one feeds Conversations and the agents.")}</p></div>
					${d.is_vendor ? this.company_switch(d) : ""}
					<div class="sch-stats"><div><b>${connected}</b><span>${__("connected")}</span></div>
						<div class="${attention ? "warn" : ""}"><b>${attention}</b><span>${__("need attention")}</span></div>
						<div><b>${available}</b><span>${__("not connected")}</span></div></div>
				</div>
				<div class="sch-limits"></div>
					${d.vendor ? this.vendor_strip(d.vendor) : ""}
				${d.outbound_enabled ? "" : `<div class="sch-note">${icon("shield", 16)}<span>${__("Dry run is on: approved replies are recorded but not delivered. Switch it off in Sales Agent Settings when you are ready.")}</span></div>`}
				<div class="sch-toolbar">
					<div class="sch-cats" role="tablist">${(d.is_vendor ? [...CATEGORIES, ...ext_categories(), ["platform", __("System provider")]] : [...CATEGORIES, ...ext_categories()]).map(([k, l]) => `<button role="tab" data-cat="${k}" class="${this.cat === k ? "on" : ""}">${e(l)}</button>`).join("")}</div>
					<div class="sch-status" role="group" aria-label="${__("Connection status")}"></div>
					<label class="sch-search">${icon("search", 15)}<input placeholder="${__("Search integrations")}" value="${e(this.q)}"></label>
				</div>
				<div class="sch-tiles"></div>
				<div class="sch-drawer" aria-hidden="true"><div class="sch-scrim"></div><aside class="sch-panel" role="dialog" aria-modal="true"></aside></div>`);
			this.render_tiles();
			if (window.rsa_limits) window.rsa_limits.mount(this.$root.find(".sch-limits"), ["sending", "ai"]);
			this.$root.find(".sch-cats button").on("click", (ev) => { this.cat = ev.currentTarget.dataset.cat; this.$root.find(".sch-cats button").removeClass("on"); $(ev.currentTarget).addClass("on"); this.render_tiles(); });
			this.$root.find(".sch-search input").on("input", (ev) => { this.q = ev.target.value.toLowerCase(); this.render_tiles(); });
			this.$root.find(".sch-status").on("click", "button", (ev) => { this.status = ev.currentTarget.dataset.status; this.render_tiles(); });
			this.$root.find(".sch-scrim").on("click", () => this.close());
			this.$root.find(".sch-co").on("change", (ev) => { this.company = ev.target.value; this.openKey = null; this.load(); });
			this.$root.find(".sch-vendor-strip").on("click", () => this.open("vendor"));
			if (this.openKey) this.open(this.openKey);
		}

		render_tiles() {
			const d = this.data;
			const base = all_tiles(d).filter((i) => (this.cat === "all" || i.cat === this.cat)
				&& (!this.q || `${i.name} ${i.desc}`.toLowerCase().includes(this.q)));
			// Connected, not connected, needs attention, unavailable: counted over what the category and search show.
			const status = this.status || "all";
			const count = (s) => base.filter((i) => tile_state(i, d)[0] === s).length;
			this.$root.find(".sch-status").html([["all", __("All status"), base.length], ["on", STATE_LABEL.on, count("on")], ["off", STATE_LABEL.off, count("off")],
				["warn", STATE_LABEL.warn, count("warn")], ["na", STATE_LABEL.na, count("na")]]
				.filter(([key, , n]) => key === "all" || key === status || n > 0)
				.map(([key, label, n]) => `<button type="button" data-status="${key}" class="${status === key ? "on" : ""} ${key}" aria-pressed="${status === key}">${e(label)} <b>${n}</b></button>`).join(""));
			const rows = status === "all" ? base : base.filter((i) => tile_state(i, d)[0] === status);
			this.$root.find(".sch-tiles").html(rows.map((i) => {
				const [state, text] = tile_state(i, d);
				return `<button class="sch-tile ${state}" data-key="${i.key}">
					<span class="sch-logo" style="--c:${i.color}">${i.mark ? `<b>${e(i.mark)}</b>` : icon(i.glyph, 22)}</span>
					<span class="sch-tile-body"><b>${e(i.name)}</b><span class="sch-desc">${e(i.desc)}</span></span>
					<span class="sch-tile-foot"><span class="sch-state ${state}"><i></i>${e(state_word(i, state, text))}</span>
						<span class="sch-state-text" title="${e(text)}">${e(i.platform ? "" : state === "on" || state === "warn" ? text : "")}</span>
						<span class="sch-go">${state === "on" ? __("Manage") : state === "na" ? __("Details") : __("Set up")} ${icon("arrow", 14)}</span></span>
				</button>`;
			}).join("") || `<div class="sch-empty">${__("No integration matches.")}</div>`);
			this.$root.find(".sch-tile").on("click", (ev) => this.open(ev.currentTarget.dataset.key));
		}

		vendor_strip(v) {
			const done = v.checks.filter((c) => c.ok).length;
			return `<button class="sch-vendor-strip">${icon("shield", 18)}<span><b>${__("System provider setup")}</b>
				${__("{0} of {1} done · only you see this", [done, v.checks.length])}</span>${icon("arrow", 16)}</button>`;
		}

		// ------------------------------------------------------------ panel
		help(p, key) {
			const box = p.find(".sch-help-box");
			const q = (this.data.quick_help || {})[key] || { what: __("Fill in the fields in this panel and press Save. The reference links below show where to find each value."), steps: [] };
			box.html(`<div class="sch-help-card">
				<div class="sch-help-head"><b>${__("Quick help")}</b>
					<span class="sch-help-tools"><button class="btn btn-default btn-xs sch-help-ai">${__("Explain with AI")}</button>
					<button class="btn btn-default btn-xs sch-help-close" aria-label="${__("Close")}">×</button></span></div>
				<p class="sch-help-what">${e(q.what)}</p>
				${(q.details || []).length ? `<div class="sch-help-sub"><b>${__("Configuration")}</b><ul>${q.details.map((d) => `<li>${e(d)}</li>`).join("")}</ul></div>` : ""}
				<ol class="sch-help-steps">${q.steps.map((s) => `<li>${e(s)}</li>`).join("")}</ol>
				<div class="sch-help-ai-out"></div>
			</div>`);
			box.find(".sch-help-close").on("click", () => box.empty());
			box.find(".sch-help-ai").on("click", () => this.ai_help(p, key));
		}

		ai_help(p, key) {
			const out = p.find(".sch-help-ai-out").html(`<div class="sch-muted"><span class="sch-spin"></span> ${__("Reading your setup…")}</div>`);
			return this.call("guide", { key }).then((g) => {
				out.html(`<div class="sch-help-head"><b>${e(g.source === "ai" ? __("AI guide") : __("Your setup"))}</b><span class="sch-muted">${e(g.source === "rules" ? (g.total ? __("{0} of {1} steps done.", [g.done_count, g.total]) : __("No setup steps for this integration.")) : g.summary)}</span></div>
					${this.steps(g.steps.map((st) => [st.done, `<b>${e(__(st.title))}</b> ${e(__(st.detail))}`]))}
					${(g.watch_out || []).map((w) => `<div class="sch-note small">${e(w)}</div>`).join("")}`);
			}).catch(() => out.html(`<div class="sch-muted">${__("The AI guide is not available right now. The quick help above still applies.")}</div>`));
		}

		// WhatsApp Embedded Signup: Meta's sign-in and number picker. Meta sends the code and the account and number IDs
		// separately, in either order, so the connect runs once both are in.
		load_fb(cfg) {
			return new Promise((resolve) => {
				const init = () => { window.FB.init({ appId: cfg.app_id, autoLogAppEvents: true, xfbml: false, version: cfg.version }); resolve(); };
				if (window.FB) return init();
				window.fbAsyncInit = init;
				$.getScript("https://connect.facebook.net/en_US/sdk.js");
				return null;
			});
		}

		// This Company's WhatsApp numbers: the connection's state in plain words, then each number with Check and Disconnect.
		wa_connection(c) {
			if (!c) return "";
			const colour = (tone) => ({ on: "var(--green-600, #0ca30c)", warn: "var(--orange-600, #c2410c)", off: "var(--text-muted, #6b7280)" }[tone] || "inherit");
			const state = (n) => ({ connected: __("Connected"), token_expired: __("Connect again"), disconnected: __("Disconnected") }[n.state] || "");
			const numbers = c.numbers || [];
			const rows = numbers.map((n) => `<div class="sch-kv"><span>${e(n.number || n.name || n.account)}${n.main && numbers.length > 1 ? " · " + __("Main number") : ""}</span>
					<b style="color:${colour(n.tone)}">${state(n)}</b></div>
				${this.data.can_manage && n.own ? `<div class="sch-actions">
					${n.state === "connected" ? `<button class="btn btn-default btn-sm sch-wa-check" data-account="${e(n.account)}">${__("Check now")}</button>` : ""}
					${n.can_disconnect ? `<button class="btn btn-default btn-sm sch-wa-disconnect" data-account="${e(n.account)}" data-number="${e(n.number || n.account)}">${__("Disconnect")}</button>` : ""}</div>` : ""}`).join("");
			const note = numbers.length > 1 ? `<div class="sch-note small">${__("Replies go out from the number the customer wrote to. Campaigns and new chats use the main number. Turn the assistant on for each number's inbox.")}</div>` : "";
			return this.section(numbers.length > 1 ? __("Your WhatsApp numbers") : __("Your WhatsApp number"), (rows || `<div class="sch-note" style="color:${colour(c.tone)}">${e(c.text)}</div>`)
				+ (c.problem ? `<div class="sch-note small">${e(c.problem)}</div>` : "") + note);
		}

		// Embedded Signup v4. Meta sends the one-time code (it lives 5 minutes) and the window message with the ids separately and in
		// either order: finish only when both are here, and say so plainly when the time runs out or the person cancels.
		// A Company already using an account it did not connect here would move to the new number: say so first.
		wa_start() {
			const wa = this.data.whatsapp;
			if (!wa.account || !wa.connection || wa.connection.state !== "not_connected") return this.wa_signup();
			return frappe.confirm(__("This Company now uses the WhatsApp account {0}. Connecting a number switches to the new one, and messages sent to the old number stop arriving here. Continue?", [e(wa.account)]), () => this.wa_signup());
		}

		wa_signup() {
			const WINDOW_MS = 5 * 60 * 1000;
			const pending = { code: null, waba: null, phone: null, busy: false, timer: null };
			const stop = () => { window.removeEventListener("message", onMessage); clearTimeout(pending.timer); };
			const arm = () => {
				clearTimeout(pending.timer);
				pending.timer = setTimeout(() => { stop(); frappe.msgprint(__("The WhatsApp sign-in ran out of time. Press the button and try again.")); }, WINDOW_MS);
			};
			const onMessage = (event) => {
				let host = "";
				try { host = new URL(event.origin).hostname; } catch (err) { return; }
				if (!/(^|\.)facebook\.com$/.test(host)) return;
				let data = event.data;
				if (typeof data === "string") { try { data = JSON.parse(data); } catch (err) { return; } }
				if (!data || data.type !== "WA_EMBEDDED_SIGNUP") return;
				if (data.event === "CANCEL") { stop(); frappe.show_alert({ message: __("The WhatsApp connection was cancelled."), indicator: "orange" }); return; }
				if (data.event === "ERROR") { stop(); frappe.msgprint(__("Meta could not finish the WhatsApp connection. Try again in a few minutes.")); return; }
				if (data.event === "FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING") {
					stop();
					frappe.msgprint(__("A number that is used in the WhatsApp Business app cannot be connected yet. Use a number that is not on WhatsApp."));
					return;
				}
				if (data.event !== "FINISH" || !data.data) return;
				pending.waba = data.data.waba_id;
				pending.phone = data.data.phone_number_id;
				finish();
			};
			const finish = () => {
				if (pending.busy || !pending.code || !pending.waba || !pending.phone) return;
				pending.busy = true;
				stop();
				this.call("whatsapp_signup_finish", { code: pending.code, waba_id: pending.waba, phone_number_id: pending.phone })
					.then((d) => this.refresh(d, __("WhatsApp connected")))
					.catch(() => { pending.busy = false; });
			};
			window.addEventListener("message", onMessage);
			this.call("whatsapp_signup_setup").then((cfg) => {
				if (!cfg.app_id || !cfg.config_id) {
					stop();
					frappe.msgprint(__("The system provider has not set up WhatsApp Embedded Signup yet."));
					return;
				}
				this.load_fb(cfg).then(() => {
					arm();
					window.FB.login((response) => {
						if (response.authResponse && response.authResponse.code) { pending.code = response.authResponse.code; finish(); }
						else if (!pending.waba) { stop(); }
					}, { config_id: cfg.config_id, response_type: "code", override_default_response_type: true, extras: cfg.extras || { setup: {} } });
				});
			});
		}


		guides(key) {
			const links = (this.data.references || {})[key];
			if (!links || !links.length) return "";
			return `<section><h4>${__("Reference")}</h4><div class="sch-guides">${links.map(([label, url]) =>
				`<a class="btn btn-default btn-sm" href="${e(url)}" target="_blank" rel="noopener">${e(__(label))} ↗</a>`).join("")}</div></section>`;
		}

		open(key) {
			const d = this.data;
			const item = key === "vendor" ? { key, name: __("System provider setup"), glyph: "shield", color: "#334155",
				desc: __("Once for every Company"), state: () => ["on", ""] } : [...INTEGRATIONS, ...ext_tiles(), ...PLATFORM_TILES].find((i) => i.key === key);
			if (!item || (item.platform && !this.data.is_vendor)) return;
			this.openKey = key;
			const [state] = tile_state(item, d);
			const panel = this.$root.find(".sch-panel").html(`
				<header><span class="sch-logo" style="--c:${item.color}">${item.mark ? `<b>${e(item.mark)}</b>` : icon(item.glyph, 22)}</span>
					<div class="grow"><h3>${e(item.name)}</h3><div class="sch-desc">${e(item.desc)}</div></div>
					${key === "vendor" ? "" : `<span class="sch-state ${state}"><i></i>${e(state_word(item, state, tile_state(item, d)[1]))}</span>`}
					${key === "vendor" ? "" : `<button class="btn btn-default btn-xs sch-help" title="${__("AI guide")}" aria-label="${__("AI guide")}">?</button>`}
					<button class="btn btn-default btn-xs sch-close" aria-label="${__("Close")}">${icon("close", 14)}</button></header>
				<div class="sch-help-box"></div><div class="sch-panel-body">${it_block(item, d)}${this.panel_body(item, key, d)}${this.guides(key)}</div>`);
			this.$root.find(".sch-drawer").addClass("open").attr("aria-hidden", "false");
			panel.find(".sch-close").on("click", () => this.close());
			panel.find(".sch-help").on("click", () => this.help(panel, key));
			panel.find(".sch-it-copy").on("click", () => {
				frappe.utils.copy_to_clipboard(it_message(item, d));
				frappe.show_alert({ message: __("Message copied. Paste it into an email or chat."), indicator: "green" });
			});
			this.bind(panel, key, d);
			if (item._ext && typeof item._ext.bind === "function") {
				try { item._ext.bind(this, panel, key, d); } catch (err) { console.error("Integration extension bind failed", key, err); }
			}
		}

		// The built-in panels use this.body; an extension's tile uses the extension's own body.
		panel_body(item, key, d) {
			if (!item._ext) return this.body(key, d);
			try {
				if (typeof item._ext.body === "function") return item._ext.body(this, key, d) || "";
			} catch (err) { console.error("Integration extension body failed", key, err); }
			return `<div class="sch-note small">${__("This integration is not available right now.")}</div>`;
		}

		close() {
			this.openKey = null;
			this.$root.find(".sch-drawer").removeClass("open").attr("aria-hidden", "true");
		}

		refresh(d, message) {
			this.render(d);
			if (message) frappe.show_alert({ message, indicator: "green" });
		}

		// Panel pieces ------------------------------------------------
		section(title, html) {
			return `<section><h4>${e(title)}</h4>${html}</section>`;
		}

		// WhatsApp through WhatChimp: text messages in the 24-hour window; does not need frappe_whatsapp.
		whatchimp_section() {
			return this.section(__("WhatChimp"), this.fields([
				{ f: "whatsapp_provider", type: "select", label: __("WhatsApp sends through"), options: ["frappe_whatsapp", "WhatChimp"] },
				{ f: "whatchimp_api_token", type: "secret", label: __("API token") },
				{ f: "whatchimp_phone_number_id", label: __("Phone number ID") }]))
				+ `<div class="sch-note small">${__("WhatChimp sends text messages inside the 24-hour window. Templates still go through frappe_whatsapp.")}</div>`;
		}

		// Email health: the DNS and sending checks for the Email tile, loaded on demand.
		email_health_html(h) {
			// state: "ok" (green), "bad" (red, a DNS record is missing), "" (grey, a setting is off)
			const check = (state, name, detail, advice) => `<div class="sch-check"><span class="sch-dot ${state}"></span><b>${e(name)}</b>
				<span class="sch-muted">${detail}</span>${advice ? `<div class="sch-muted">${e(advice)}</div>` : ""}</div>`;
			return `<div class="sch-muted">${h.domain ? __("Sending domain: {0}", [e(h.domain)]) : e(h.error || "")}</div>`
				+ (h.checks || []).map((c) => check(c.ok ? "ok" : "bad", c.name, c.ok ? __("OK") : __("Missing"), c.advice)).join("")
				+ check(h.warmup.enabled ? "ok" : "", __("Warm-up"), h.warmup.enabled ? __("{0} emails today", [h.warmup.today_limit]) : __("Off"))
				+ check(h.safe_mode.enabled ? "ok" : "", __("Safe mode"), h.safe_mode.enabled ? __("Only {0} allowlisted recipient(s)", [h.safe_mode.count]) : __("Off"))
				+ check(h.outbound_enabled ? "ok" : "", __("Sending"), h.outbound_enabled ? __("Live") : __("Dry run: nothing is sent"))
				+ `<div class="sch-muted" style="margin-top:8px">${__("Change these in Sales Agent Settings → Email safety and deliverability.")}</div>`;
		}

		steps(list) {
			return `<ol class="sch-steps">${list.map(([done, text]) => `<li class="${done ? "done" : ""}"><i>${done ? "✓" : ""}</i><span>${text}</span></li>`).join("")}</ol>`;
		}

		// An address to paste into another service uses the domain this page was opened on, so moving the site to a new
		// domain needs no change here: the server's own idea of its address (host_name) may still be the old one.
		rebase(text) {
			const here = window.location.origin, value = String(text == null ? "" : text);
			const site = ((this.data && this.data.webchat && this.data.webchat.site) || "").replace(/\/+$/, "");
			if (site && site !== here && value.includes(site)) return value.split(site).join(here);
			return value.includes("<") ? value : value.replace(/^https?:\/\/[^/\s"]+/i, here);
		}

		copy_row(label, url) {
			url = this.rebase(url);
			return `<div class="sch-url"><span>${e(label)}</span><div><code>${e(url)}</code>
				<button class="btn btn-default btn-xs sch-copy-url" data-url="${e(url)}" title="${__("Copy")}">${icon("copy", 13)}</button></div></div>`;
		}

		fields(list, source = this.data.values, scope = "company") {
			const v = source, dis = this.data.can_manage ? "" : "disabled";
			return `<div class="sch-fields">${list.map((f) => {
				const val = v[f.f];
				if (f.type === "check") return `<label class="sch-switch"><input type="checkbox" data-f="${f.f}" ${val ? "checked" : ""} ${dis}><span></span>${e(f.label)}</label>`;
				const help = f.help ? `<small>${e(f.help)}</small>` : "";
				if (f.type === "link") return `<label>${e(f.label)}<input class="form-control" list="sch-link-${f.f}" data-f="${f.f}" value="${e(val || "")}" placeholder="${e(__("Search or pick…"))}" autocomplete="off" ${dis}><datalist id="sch-link-${f.f}">${(f.options || []).map((o) => `<option value="${e(o)}">`).join("")}</datalist>${f.create ? `<a class="sch-link-new" href="${e(f.create)}" target="_blank" rel="noopener">+ ${e(f.create_label || __("New"))}</a>` : ""}${help}</label>`;
				if (f.type === "select") return `<label>${e(f.label)}<select class="form-control" data-f="${f.f}" ${dis}>${f.options.map((o) => `<option ${o === val ? "selected" : ""}>${e(o)}</option>`).join("")}</select>${help}</label>`;
				if (f.type === "secret") return `<label>${e(f.label)}<input class="form-control" type="password" autocomplete="new-password" data-f="${f.f}" placeholder="${val ? __("Saved · type to replace") : ""}" ${dis}>${help}</label>`;
				if (f.type === "textarea") return `<label>${e(f.label)}<textarea class="form-control" rows="3" data-f="${f.f}" ${NOFILL} ${dis}>${e(val || "")}</textarea>${help}</label>`;
				if (f.type === "number") return `<label>${e(f.label)}<input class="form-control" type="number" min="0" max="100000" data-f="${f.f}" value="${e(val ?? "")}" ${NOFILL} ${dis}>${help}</label>`;
				return `<label>${e(f.label)}<input class="form-control" data-f="${f.f}" value="${e(val || "")}" placeholder="${e(f.placeholder || "")}" ${NOFILL} ${dis}>${help}</label>`;
			}).join("")}${this.data.can_manage ? `<div class="sch-actions"><button class="btn btn-primary btn-sm sch-save" data-scope="${scope}">${__("Save")}</button></div>` : ""}</div>`;
		}

		tracking_section() {
			return this.section(__("Tracking links"), this.fields([
				{ f: "tracking_domain", label: __("Tracking domain"), placeholder: "track.yourcompany.com", help: __("Optional. Links and the open pixel in your emails use this domain instead of this site's address, so clicks build your own reputation.") }]))
				+ `<div class="sch-health"><button class="btn btn-default btn-sm sch-track-btn">${__("Check the tracking domain")}</button><div class="sch-track-out sch-note small"></div></div>
				<div class="sch-note small">${__("To use one: point the domain at this server with a DNS record, add it to the site (bench setup add-domain), and get a certificate for it. Then save it here and check.")}</div>`;
		}

		verify_section() {
			return this.section(__("Address checking"), this.fields([
				{ f: "verify_provider", type: "select", label: __("Check addresses with"), options: ["Built-in only", "ZeroBounce"], help: __("Built-in: the address's form, a rule list and a DNS lookup. ZeroBounce also checks the mailbox itself (billed by ZeroBounce).") },
				{ f: "zerobounce_api_key", type: "secret", label: __("ZeroBounce API key") }]))
				+ `<div class="sch-note small">${__("Results are in Capture Studio → Clean list. An invalid address is never emailed by a campaign.")}</div>`;
		}

		pace_section() {
			return this.section(__("Sending pace"), this.fields([
				{ f: "send_gap_seconds", type: "number", label: __("Seconds between messages"), help: __("Email, SMS and WhatsApp go out one at a time, not in a burst. 0 turns the gap off.") },
				{ f: "send_gap_jitter", type: "number", label: __("Gap variation (%)"), help: __("Each message waits a little more or less, so the rhythm is not mechanical.") },
				{ f: "hourly_message_limit", type: "number", label: __("Messages per hour, per channel"), help: __("0 means no hourly cap. The daily limit and warm-up still apply.") }]))
				+ `<div class="sch-note small">${__("Every campaign email carries a one-click Unsubscribe header, as Gmail and Yahoo require for bulk mail.")}</div>`;
		}

		accounts(platforms, messaging) {
			const rows = this.data.accounts.filter((a) => platforms.includes(a.platform));
			if (!rows.length) return `<div class="sch-muted">${__("Nothing connected yet.")}</div>`;
			const dis = this.data.can_manage ? "" : "disabled";
			return `<div class="sch-accounts">${rows.map((a) => `<div class="sch-account ${a.last_error ? "bad" : ""}" data-name="${e(a.name)}">
				<div class="grow"><b>${e(a.account_name)}</b>
					<div class="sch-muted">${a.last_error ? e(plain_error(a.last_error)) : e(a.last_check || "")}${a.token_expires_on ? " · " + __("access ends {0}", [e(frappe.datetime.str_to_user(a.token_expires_on))]) : ""}</div></div>
				${messaging ? `<label class="sch-switch small"><input type="checkbox" class="sch-msg" ${a.receive_messages ? "checked" : ""} ${dis}><span></span>${__("Messages")}</label>` : ""}
				<label class="sch-switch small"><input type="checkbox" class="sch-on" ${a.enabled ? "checked" : ""} ${dis}><span></span>${__("On")}</label>
				${this.data.can_manage ? `<button class="btn btn-default btn-xs sch-test">${__("Test")}</button>` : ""}</div>`).join("")}</div>`;
		}

		own_card(d, key, name, reason, platforms, steps) {
			const on = !!(d.publish_switches && d.publish_switches[key]);
			return this.section(__("Posting"), `<div class="sch-fields"><label class="sch-switch"><input type="checkbox" class="sch-publish-switch" disabled ${on ? "checked" : ""}><span></span>${__("Post for me")}</label>
				<small class="sch-muted">${on ? __("On: approved posts to {0} go out by themselves.", [e(name)]) : e(reason)}</small></div>`)
				+ this.section(__("What has to happen first"), this.steps(steps.map((t) => [false, t])))
				+ this.section(__("Connected accounts"), d.accounts.some((a) => platforms.includes(a.platform)) ? this.accounts(platforms, false)
					: `<div class="sch-muted">${__("Not connected yet. The sign-in button appears here once the steps above are done.")}</div>`);
		}

		connect_button(provider, label, ready) {
			if (!ready) return `<div class="sch-note small">${__("Your system provider has not set up this app yet.")}</div>`;
			return this.data.can_manage ? `<button class="btn btn-primary btn-sm sch-connect" data-provider="${provider}">${e(label)}</button>` : "";
		}

		body(key, d) {
			const t = d.twilio;
			switch (key) {
			case "vendor":
				return this.section(__("Checklist"), this.steps(d.vendor.checks.map((c) => [c.ok, e(c.label)])))
					+ this.section(__("Addresses for the Meta and LinkedIn apps"), this.copy_row(__("OAuth redirect URI (Meta and LinkedIn)"), d.vendor.redirect_uri)
						+ this.copy_row(__("Webhook callback URL (Meta: Page and Instagram)"), d.vendor.meta_webhook)
						+ `<button class="btn btn-default btn-sm sch-token">${__("Make a new webhook verify token")}</button>`)
					+ `<a class="btn btn-default btn-sm" href="/desk/sales-agent-platform-settings">${__("Open platform settings")}</a>`;
			case "autopilot":
				return this.section(__("AI autopilot"), `<div class="sch-fields">
						<label class="sch-switch"><input type="checkbox" class="sch-auto" ${d.fast.auto_answer ? "checked" : ""}><span></span>${__("Answer simple chat questions at once")}</label>
						<small class="sch-muted">${__("Only facts from your approved knowledge. Prices it cannot find, discounts, complaints and anything unsure go to a person.")}</small>
						<label class="sch-switch"><input type="checkbox" class="sch-wa" ${d.fast.whatsapp ? "checked" : ""}><span></span>${__("Also answer WhatsApp (inside the 24-hour window)")}</label>
						<label class="sch-switch"><input type="checkbox" class="sch-comments" ${d.fast.comment_to_chat ? "checked" : ""}><span></span>${__("Answer buying comments on our posts with one private message")}</label><label class="sch-switch"><input type="checkbox" class="sch-crm" ${d.values.crm_copilot_enabled ? "checked" : ""}><span></span>${__("CRM copilot: summaries, next steps and the CRM lane (AI when set up)")}</label></div>`)
					+ this.section(__("Your team"), `<div class="sch-fields">
						<label>${__("Sales team (one email per line)")}<textarea class="form-control sch-agents" rows="3" placeholder="sales1@yourcompany.com">${e(d.fast.agents)}</textarea>
							<small>${__("They answer conversations; each lead keeps one owner across its calls, follow-ups and chats.")}</small></label>
						<label>${__("Calls and follow-ups go to")}<select class="form-control sch-routing">${["One salesperson", "Share across the team"].map((o) => `<option ${o === d.fast.call_routing ? "selected" : ""} value="${e(o)}">${e(o === "One salesperson" ? __("One salesperson (named in Get started)") : __("Share across the sales team (least busy first)"))}</option>`).join("")}</select></label>
						<label class="sch-switch"><input type="checkbox" class="sch-assign" ${d.fast.auto_assign ? "checked" : ""}><span></span>${__("Share new conversations automatically (fewest open first)")}</label>
						<label>${__("Remind {0} when a chat waits longer than (minutes, 0 = off)", [e(d.fast.assignee || __("the salesperson"))])}<input type="number" class="form-control sch-sla" min="0" max="1440" value="${e(d.fast.sla_minutes)}"></label>
						${d.can_manage ? `<div class="sch-actions"><button class="btn btn-primary btn-sm sch-fast-save">${__("Save")}</button></div>` : ""}</div>`);
			case "platform_ai":
				return d.platform ? this.section(__("Default AI"), this.fields([
					{ f: "ai_enabled", type: "check", label: __("AI is on for every customer") },
					{ f: "ai_provider", type: "select", label: __("Provider"), options: ["Anthropic (Claude)", "OpenAI", "Local (OpenAI-compatible)"] },
					{ f: "ai_model", label: __("Claude model") },
					{ f: "ai_effort", type: "select", label: __("Effort"), options: ["low", "medium", "high"] },
					{ f: "anthropic_api_key", type: "secret", label: __("Anthropic API key") },
					{ f: "openai_api_key", type: "secret", label: __("OpenAI API key") },
					{ f: "openai_model", label: __("OpenAI model") },
					{ f: "openai_base_url", label: __("OpenAI API address") },
					{ f: "local_ai_base_url", label: __("Local AI server address"), placeholder: "http://127.0.0.1:11434/v1" },
					{ f: "local_ai_model", label: __("Local model") },
					{ f: "local_ai_api_key", type: "secret", label: __("Local AI key") },
				], d.platform, "platform"))
					+ this.section(__("Customers"), this.fields([
					{ f: "allow_company_ai_override", type: "check", label: __("Customers may use the AI set for their Company") },
					{ f: "allow_company_ai_endpoints", type: "check", label: __("Customers may use their own AI server address (HTTPS)") },
				], d.platform, "platform")) : "";
			case "platform_google":
				return d.platform ? this.section(__("Google app"), this.fields([
					{ f: "google_client_id", label: __("Client ID"), help: __("Ends with .apps.googleusercontent.com") },
					{ f: "google_client_secret", type: "secret", label: __("Client secret") },
					{ f: "google_picker_key", label: __("Folder picker key (optional)") },
					{ f: "google_app_id", label: __("Project number (optional)") },
				], d.platform, "platform"))
					+ this.section(__("Address to paste into Google"), this.copy_row(__("Authorised redirect URI"), d.drive.redirect_uri)) : "";
			case "google_drive":
				return this.section(__("Connect"), this.steps([[d.drive.ready, __("Your system provider set up the Google app")],
						[d.drive.state === "connected", d.drive.account ? e(__("Connected as {0}", [d.drive.account])) : __("Sign in with Google")],
						[!!d.drive.folder, d.drive.folder ? e(__("Files are saved in {0}", [d.drive.folder])) : __("Choose the folder for your files")]])
					+ (d.drive.ready ? `<a class="btn btn-primary btn-sm" href="/desk/drive-connection">${d.drive.state === "connected" ? __("Manage Google Drive") : __("Connect Google Drive")}</a>` : ""));
			case "platform_meta":
				return d.platform ? this.section(__("Meta app"), this.fields([
					{ f: "meta_app_id", label: __("App ID") },
					{ f: "meta_app_secret", type: "secret", label: __("App secret"), help: __("Also checks every webhook's signature.") },
					{ f: "meta_verify_token", type: "secret", label: __("Webhook verify token"), help: __("Paste the same text in the Meta app's webhook settings.") },
					{ f: "whatsapp_signup_config_id", label: __("WhatsApp Embedded Signup configuration ID"), help: __("From the WhatsApp Embedded Signup configuration in your Meta app. Lets each customer connect their own number in one step.") },
				], d.platform, "platform"))
					+ this.section(__("Addresses for the Meta app"), this.copy_row(__("OAuth redirect URI"), d.vendor.redirect_uri)
						+ this.copy_row(__("Webhook callback URL"), d.vendor.meta_webhook)
						+ `<button class="btn btn-default btn-sm sch-token">${__("Make a new verify token")}</button>`) : "";
			case "platform_linkedin":
				return d.platform ? this.section(__("LinkedIn app"), this.fields([
					{ f: "linkedin_client_id", label: __("Client ID") },
					{ f: "linkedin_client_secret", type: "secret", label: __("Client secret") },
				], d.platform, "platform"))
					+ this.section(__("Address for the LinkedIn app"), this.copy_row(__("OAuth redirect URI"), d.vendor.redirect_uri)) : "";
			case "platform_transcription":
				return d.platform ? this.section(__("Recorded calls"), this.fields([
					{ f: "transcription_enabled", type: "check", label: __("Transcribe recorded calls") },
					{ f: "transcription_provider", type: "select", label: __("Speech-to-text service"), options: ["OpenAI", "Local (OpenAI-compatible)"] },
					{ f: "transcription_model", label: __("Model"), placeholder: "whisper-1" },
				], d.platform, "platform"))
					+ `<div class="sch-note small">${__("Customers' own recordings are transcribed with this service. Callers must hear a recording notice.")}</div>` : "";
			case "platform_openai":
				return d.platform ? this.section(__("OpenAI"), this.fields([
					{ f: "openai_api_key", type: "secret", label: __("OpenAI API key") },
					{ f: "openai_model", label: __("OpenAI model") },
					{ f: "openai_base_url", label: __("OpenAI API address") },
				], d.platform, "platform")) : "";
			case "platform_local_ai":
				return d.platform ? this.section(__("Local AI server"), this.fields([
					{ f: "local_ai_base_url", label: __("Server address"), placeholder: "http://127.0.0.1:11434/v1" },
					{ f: "local_ai_model", label: __("Model") },
					{ f: "local_ai_api_key", type: "secret", label: __("Key (only if the server needs one)") },
				], d.platform, "platform")) : "";
			case "platform_places":
				return d.platform ? this.section(__("Google Places API"), this.fields([
					{ f: "places_enabled", type: "check", label: __("Use Google Places") },
					{ f: "google_places_api_key", type: "secret", label: __("Google Places API key") },
					{ f: "places_terms_reviewed", type: "check", label: __("Google Maps Platform terms reviewed"), help: __("Turn on only after your team has read Google's terms.") },
					{ f: "places_retention_days", label: __("Keep Places data (days)") },
				], d.platform, "platform"))
					+ this.section(__("Google Maps data"), this.fields([
					{ f: "maps_terms_ack", type: "check", label: __("Accept responsibility for Google Maps data use"), help: __("Google's terms restrict scraping Google Maps.") },
					{ f: "maps_data_retention_days", label: __("Keep Maps data (days)") },
				], d.platform, "platform")) : "";
			case "platform_serpapi":
				return d.platform ? this.section(__("SerpAPI"), this.fields([
					{ f: "serpapi_api_key", type: "secret", label: __("SerpAPI key") },
					{ f: "serpapi_enabled", type: "check", label: __("Use for Google Maps") },
					{ f: "search_serpapi_enabled", type: "check", label: __("Use for Google Search") },
				], d.platform, "platform")) : "";
			case "platform_apify":
				return d.platform ? this.section(__("Apify"), this.fields([
					{ f: "apify_api_token", type: "secret", label: __("Apify API token") },
					{ f: "apify_actor", label: __("Apify actor") },
					{ f: "apify_enabled", type: "check", label: __("Use for Google Maps") },
				], d.platform, "platform")) : "";
			case "platform_scrapingdog":
				return d.platform ? this.section(__("Scrapingdog"), this.fields([
					{ f: "scrapingdog_api_key", type: "secret", label: __("Scrapingdog key") },
					{ f: "scrapingdog_enabled", type: "check", label: __("Use for Google Maps") },
					{ f: "search_scrapingdog_enabled", type: "check", label: __("Use for Google Search") },
				], d.platform, "platform")) : "";
			case "platform_scrapingbee":
				return d.platform ? this.section(__("ScrapingBee"), this.fields([
					{ f: "scrapingbee_api_key", type: "secret", label: __("ScrapingBee key") },
					{ f: "scrapingbee_enabled", type: "check", label: __("Use for Google Maps") },
					{ f: "search_scrapingbee_enabled", type: "check", label: __("Use for Google Search") },
				], d.platform, "platform")) : "";
			case "platform_brave":
				return d.platform ? this.section(__("Brave Search"), this.fields([
					{ f: "brave_enabled", type: "check", label: __("Use Brave Search (web, places, page context)") },
					{ f: "brave_api_key", type: "secret", label: __("Brave API key") },
					{ f: "brave_country", label: __("Country (optional)"), placeholder: "BD" },
				], d.platform, "platform")) : "";
			case "platform_search":
				return d.platform ? this.section(__("Google Search"), this.fields([
					{ f: "search_terms_ack", type: "check", label: __("Accept responsibility for Google Search data use") },
					{ f: "search_data_retention_days", label: __("Keep Search data (days)") },
					{ f: "search_country", label: __("Country (gl)") },
					{ f: "search_language", label: __("Language (hl)") },
				], d.platform, "platform")) : "";
			case "platform_routing":
				return d.platform ? this.section(__("Routing"), this.fields([
					{ f: "default_places_provider", type: "select", label: __("Default places provider"), options: ["brave_place_search", "google_places_api", "scrapingdog_google_maps", "scrapingbee_google_maps", "serpapi_google_maps", "apify_google_maps"] },
					{ f: "default_page_context_provider", type: "select", label: __("Default page context provider"), options: ["brave_llm_context"] },
					{ f: "default_web_search_provider", type: "select", label: __("Default web search provider"), options: ["brave_web_search", "scrapingdog_google_search", "scrapingbee_google_search", "serpapi_google_search"] },
				], d.platform, "platform"))
					+ `<div class="sch-note small">${__("Brave is the default. Every other provider switched on joins Smart Sources. Monthly budgets per provider are set in the <a href=\"/desk/sales-agent-platform-settings\">Sales Agent Platform Settings</a> form.")}</div>` : "";
			case "platform_research":
				return d.platform ? this.section(__("Website research"), this.fields([
					{ f: "research_enabled", type: "check", label: __("Read lead websites") },
					{ f: "user_agent", label: __("Crawler user agent") },
					{ f: "fetch_timeout", label: __("Fetch timeout (seconds)") },
					{ f: "max_page_kb", label: __("Max page size (KB)") },
					{ f: "max_pages_per_site", label: __("Max pages per website") },
					{ f: "market_research_max_requests", label: __("Requests per market brief") },
				], d.platform, "platform"))
					+ `<div class="sch-note small">${__("Robots.txt is always respected; private network addresses are always refused.")}</div>` : "";
			case "platform_social":
				return d.platform ? this.section(__("Social publishing"), this.fields([
					{ f: "social_enabled", type: "check", label: __("Publish approved posts") },
					{ f: "meta_graph_version", label: __("Meta Graph API version"), placeholder: "v23.0" },
					{ f: "linkedin_api_version", label: __("LinkedIn API version (YYYYMM)"), placeholder: "202509" },
				], d.platform, "platform")) : "";
			case "platform_email_events":
				return d.platform ? this.section(__("Signing"), this.fields([
					{ f: "email_webhook_secret", type: "secret", label: __("Webhook signing secret"), help: __("Your email provider signs each event with this secret.") },
				], d.platform, "platform"))
					+ this.section(__("Address to paste into your email provider"), this.copy_row(__("Email events"), d.webchat.site + "/api/method/reckon_sales_agent.api.email_events")) : "";
			case "platform_plans":
				return d.platform ? this.section(__("Monthly limits per Company"), this.fields([
					{ f: "monthly_discovery_limit", label: __("Discovery") },
					{ f: "monthly_research_limit", label: __("Website research") },
					{ f: "monthly_ai_limit", label: __("AI requests") },
					{ f: "monthly_message_limit", label: __("Messages") },
				], d.platform, "platform")) + this.section(__("Internal companies"), this.fields([
					{ f: "internal_companies", type: "textarea", label: __("Companies with no subscription needed"), help: __("One per line.") },
				], d.platform, "platform")) : "";
			case "platform_experimental":
				return d.platform ? `<div class="sch-note">${__("These drive a headless browser on Google's pages. They break when Google changes its pages and may breach its terms. Leave them off unless you have reviewed the risk.")}</div>`
					+ this.section(__("Google Maps browser"), this.fields([
					{ f: "maps_browser_enabled", type: "check", label: __("Enable the Maps browser") },
					{ f: "maps_browser_max_results", label: __("Max places per search") },
					{ f: "maps_browser_delay", label: __("Delay between places (seconds)") },
					{ f: "maps_browser_language", label: __("Language (hl)") },
				], d.platform, "platform"))
					+ this.section(__("Google Search browser"), this.fields([
					{ f: "search_browser_enabled", type: "check", label: __("Enable the Search browser") },
					{ f: "search_browser_max_results", label: __("Max results per search") },
					{ f: "search_browser_delay", label: __("Delay between result pages (seconds)") },
				], d.platform, "platform")) : "";
			case "ai":
				return this.section(__("Current AI"), `<div class="sch-kv"><span>${__("Provider")}</span><b>${e(d.ai.label)}</b><span>${__("Model")}</span><b>${e(d.ai.model || "–")}</b>
						<span>${__("Status")}</span><b>${d.ai.error ? e(d.ai.error) : d.ai.on ? __("On") : __("Off")}</b></div>`)
					+ `<div class="sch-note small">${__("The AI provider and model are managed by your system provider (Claude, OpenAI or a local model).")}</div>`;
			case "webchat":
				return `<div class="sch-note">${__("Website chat now lives in Conversations: look and feel, allowed websites, spam review, human check and files.")}</div>
						<button class="btn btn-primary btn-sm sch-open-chat-channels">${__("Open Chat and channels")}</button>
						<p><a href="#" class="sch-show-old-chat">${__("Show the old settings")}</a></p>
						<div class="sch-old-chat" style="display:none">`
					+ this.section(__("Settings"), `<div class="sch-fields">
						<label class="sch-switch"><input type="checkbox" class="sch-wc-on" ${d.webchat.enabled ? "checked" : ""}><span></span>${__("Show the chat on our website")}</label>
						<label>${__("Title")}<input class="form-control sch-wc-title" maxlength="80" value="${e(d.webchat.title)}"></label>
						<label>${__("Welcome message")}<textarea class="form-control sch-wc-welcome" rows="2" maxlength="500">${e(d.webchat.welcome)}</textarea></label>
						<label>${__("Your websites (one per line; empty allows any)")}<textarea class="form-control sch-wc-origins" rows="2" placeholder="https://www.example.com">${e(d.webchat.origins)}</textarea></label>
						${d.can_manage ? `<div class="sch-actions"><button class="btn btn-primary btn-sm sch-wc-save">${__("Save")}</button></div>` : ""}</div>`)
					+ (d.webchat.enabled && d.webchat.key ? this.section(__("Install on your website"), `<p class="sch-muted">${__("Paste before </body> on every page:")}</p>
						${this.copy_row(__("Script tag"), `<script src="${d.webchat.script}" data-site="${d.webchat.site}" data-key="${d.webchat.key}" defer><\/script>`)}`) : "") + `</div>`;
			case "whatsapp":
				if (!d.whatsapp.installed) return `<div class="sch-note small">${__("Install the Frappe WhatsApp app (frappe_whatsapp) on this site to use WhatsApp.")}</div>`;
				return this.wa_connection(d.whatsapp.connection)
					+ (d.whatsapp.connection && !d.whatsapp.connection.can_connect && !d.whatsapp.connection.can_add ? "" : this.section(__("Connect"), `<button class="btn btn-primary btn-sm sch-wa-signup">${d.whatsapp.connection && ["token_expired", "disconnected"].includes(d.whatsapp.connection.state) ? __("Connect again") : d.whatsapp.connection && (d.whatsapp.connection.numbers || []).length ? __("Add another number") : __("Connect WhatsApp with Facebook")}</button>`
					+ `<div class="sch-note small">${__("Sign in, pick or create your number in Meta, then return here. You keep your own WhatsApp account. Meta charges you directly: add your own payment method in WhatsApp Manager (we cannot pay for it).")}</div>`))
					+ this.section(__("Account"), this.fields([
					{ f: "whatsapp_enabled", type: "check", label: __("Send and receive WhatsApp messages") },
					...(d.is_vendor ? [{ f: "whatsapp_account", type: "link", label: __("WhatsApp account"), options: d.whatsapp.accounts.map((a) => a.name), create: "/desk/whatsapp-account/new", create_label: __("New WhatsApp Account") }] : []),
				]))
					+ (!d.is_vendor ? "" : this.section(__("Accounts available to you"), d.whatsapp.accounts.length
						? d.whatsapp.accounts.map((a) => `<div class="sch-kv"><span>${e(a.account_name || a.name)}</span><b>${e(a.status || "")}</b></div>`).join("")
						: `<div class="sch-muted">${__("No WhatsApp account is free for this Company yet. Use the field above, or Connect with Facebook.")}</div>`)
					+ this.section(__("Paste into Meta: WhatsApp, Configuration"), this.copy_row(__("Webhook callback URL"), d.whatsapp.webhook)
						+ `<div class="sch-note small">${__("Subscribe to messages and message_template_status_update. The verify token is on the WhatsApp Account (Webhook Verify Token).")}</div>`)
					+ this.section(__("Setup guide"), this.steps([
						[false, __("In Meta Developers, create a Business app with the WhatsApp product, and get a permanent token, the Phone ID and the Business ID.")],
						[false, __("Create a WhatsApp Account in the WhatsApp Account list: Account Name, Token, Phone ID, Business ID, App ID, Webhook Verify Token (any long random text), URL https://graph.facebook.com and Version v17.0.")],
						[false, __("Choose it above and save. Tick Is Default Outgoing only if it is your only account; this setting takes priority over the default.")],
						[false, __("Paste the callback address above into Meta, with the verify token, and subscribe to messages and message_template_status_update.")],
						[false, __("Serve the site over HTTPS, in production mode: Meta refuses webhooks otherwise.")],
					])))
					+ `<div class="sch-note small">${__("After a customer writes, you can reply freely for 24 hours; after that only an approved template can be sent.")}</div>`;
			case "facebook":
			case "instagram":
				return this.section(__("Connect"), this.steps([[d.meta_ready, __("Your system provider set up the Meta app")],
						[d.accounts.some((a) => a.platform === (key === "facebook" ? "Facebook Page" : "Instagram")), __("Sign in with Facebook and choose your Pages")],
						[false, __("Optional: turn on comment-to-chat in AI autopilot & team")]])
						+ this.connect_button("meta", __("Connect with Facebook"), d.meta_ready))
					+ this.section(__("Connected accounts"), this.accounts(key === "facebook" ? ["Facebook Page"] : ["Instagram"], true))
					+ `<div class="sch-muted">${__("Messages so far: Messenger {0} · Instagram {1}", [d.counts.Messenger, d.counts.Instagram])}</div>`;
			case "meta_leads":
				return this.section(__("How it works"), this.steps([[d.accounts.some((a) => a.platform === "Facebook Page"), __("Connect your Facebook Pages (Facebook & Messenger)")],
						[false, __("New lead form answers arrive within seconds as approved leads, with a call task due now and an AI first reply to approve")],
						[false, __("Frappe CRM's own Lead Syncing keeps working; the same lead is linked, never duplicated")]]))
					+ this.connect_button("meta", __("Connect with Facebook"), d.meta_ready);
			case "linkedin":
				return this.section(__("Connect"), this.connect_button("linkedin", __("Connect with LinkedIn"), d.linkedin_ready))
					+ this.section(__("Connected pages"), this.accounts(["LinkedIn"], false));
			case "linkedin_leads":
				return this.section(__("Connect"), this.steps([[d.linkedin_ready, __("Your system provider set up the LinkedIn app")],
						[false, __("LinkedIn approved your Lead Sync API access")],
						[d.accounts.some((a) => a.platform === "LinkedIn Lead Gen"), __("Connect your lead forms")]])
						+ this.connect_button("linkedin_leads", __("Connect lead forms"), d.linkedin_ready))
					+ this.section(__("Connected"), this.accounts(["LinkedIn Lead Gen"], false));
			case "x":
				return this.own_card(d, "x", "X", __("Posts go out by hand until the owner turns this on after X approves the app."), ["X"], [
					__("Your system provider creates the X app (it needs a paid X plan that allows posting)."),
					__("The app and its two secret codes are saved in the server settings."),
					__("Someone signs in to the company X account and approves the connection."),
					__("X approves the app."),
					__("Your system provider turns on posting for X. Until then every X post is a task for a person.")]);
			case "tiktok":
				return this.own_card(d, "tiktok", "TikTok", __("Posts go out by hand until the owner turns this on after TikTok approves the app."), ["TikTok"], [
					__("Your system provider creates the TikTok app and adds the video posting product."),
					__("The app’s key and secret are saved in the server settings."),
					__("Someone signs in to the company TikTok account and approves the connection."),
					__("TikTok checks the app. Until it does, every video is private."),
					__("Your system provider turns on posting for TikTok. Until then every TikTok post is a task for a person.")]);
			case "youtube":
				return this.own_card(d, "youtube", __("YouTube Shorts"), __("Posts go out by hand until the owner turns this on after Google approves the app."), ["YouTube Shorts"], [
					__("Your system provider creates a Google Cloud project and turns on the YouTube API."),
					__("The project’s client ID and secret are saved in the server settings."),
					__("Someone signs in to the company YouTube channel and approves the connection."),
					__("Google verifies the app. Until it does, every video is private."),
					__("Your system provider turns on posting for YouTube Shorts. Until then every Short is a task for a person.")]);
			case "twilio":
				return this.section(__("Account"), this.fields([
						{ f: "twilio_account_sid", label: __("Account SID"), placeholder: "AC…" },
						{ f: "twilio_auth_token", type: "secret", label: __("Auth token"), help: __("Also verifies every webhook from Twilio.") },
						{ f: "twilio_phone_number", label: __("Twilio phone number"), placeholder: "+15551234567" },
						{ f: "twilio_messaging_service_sid", label: __("Messaging Service SID (for RCS)"), placeholder: "MG…", help: __("RCS where the phone supports it, SMS otherwise.") }]))
					+ this.section(__("Use Twilio for"), this.fields([
						{ f: "telephony_provider", type: "select", label: __("Calls go through"), options: ["Phone (tap to call)", "Asterisk (SIP)", "Twilio"] },
						{ f: "twilio_record_calls", type: "check", label: __("Record calls (transcribed and summarised; tell callers)") },
						{ f: "sms_provider", type: "select", label: __("SMS provider"), options: ["Platform gateway", "BulkSMSBD", "SSL Wireless", "Twilio (SMS and RCS)"] },
						{ f: "sms_enabled", type: "check", label: __("Send SMS") }]))
					+ (t.ready ? this.section(__("Paste into Twilio"), this.copy_row(__("Phone number → A call comes in"), t.urls.voice)
						+ this.copy_row(__("Phone number or Messaging Service → A message comes in"), t.urls.sms)) : "");
			case "voice_ai":
				return (t.ready ? "" : `<div class="sch-note small">${__("Connect Twilio first.")}</div>`)
					+ this.section(__("Assistant"), this.fields([
						{ f: "voice_ai_enabled", type: "check", label: __("Answer incoming calls with the AI assistant") },
						{ f: "voice_ai_greeting", type: "textarea", label: __("Greeting"), help: __("It always says it is an AI assistant.") },
						{ f: "voice_ai_language", label: __("Speech language"), placeholder: "en-US / bn-BD" },
						{ f: "voice_forward_to", label: __("Connect callers to (phone)"), help: __("When they ask for a person, or the answer is not in your approved facts.") }]))
					+ (t.ready ? this.section(__("Paste into Twilio"), this.copy_row(__("Phone number → A call comes in"), t.urls.voice)) : "");
			case "sms":
				return this.section(__("Gateway"), this.fields([
						{ f: "sms_enabled", type: "check", label: __("Send SMS (only to leads with SMS consent)") },
						{ f: "sms_provider", type: "select", label: __("Provider"), options: ["Platform gateway", "BulkSMSBD", "SSL Wireless", "Twilio (SMS and RCS)"] },
						{ f: "sms_api_key", type: "secret", label: __("API key / token"), help: __("BulkSMSBD API key or SSL Wireless API token.") },
						{ f: "sms_account", label: __("SSL Wireless SID") },
						{ f: "sms_sender_id", label: __("Sender ID / number"), placeholder: "8809617000000" }]))
					+ `<div class="sch-note small">${__("A lead who texts STOP (or বন্ধ) is never texted again. Replies by SMS arrive through Twilio.")}</div>`;
			case "asterisk":
				return this.section(__("Phone system"), this.fields([
						{ f: "telephony_provider", type: "select", label: __("Calls go through"), options: ["Phone (tap to call)", "Asterisk (SIP)", "Twilio"] },
						{ f: "ari_url", label: __("Asterisk ARI address (HTTPS)"), placeholder: "https://pbx.example.com:8089" },
						{ f: "ari_username", label: __("ARI user") }, { f: "ari_password", type: "secret", label: __("ARI password") },
						{ f: "sip_context", label: __("Dial plan context"), placeholder: "from-internal" },
						{ f: "sip_caller_id", label: __("Caller ID (your 09-series number)") },
						{ f: "telephony_webhook_secret", type: "secret", label: __("Call-events secret") },
						{ f: "calling_hours", label: __("Calling hours (Bangladesh time)"), placeholder: "09:00-20:00" }]));
			case "email":
				return this.section(__("Sending"), this.fields([
						{ f: "email_provider", type: "select", label: __("Send email through"), options: ["System Email", "Twilio SendGrid", "Brevo"] },
						{ f: "email_account", type: "link", label: __("Send from Email Account"), options: d.email.choices || [], create: "/desk/email-account/new", create_label: __("New Email Account") },
					]))
					+ (d.email.choices && d.email.choices.length ? "" : `<div class="sch-note small">${__("Add an outgoing Email Account, or use Twilio SendGrid.")}</div>`)
					+ (d.values.email_provider === "Brevo" ? this.section(__("Brevo"), this.fields([
							{ f: "brevo_api_key", type: "secret", label: __("API key") },
							{ f: "brevo_sender_email", label: __("Sender email (verified in Brevo)") }])) : "")
						+ this.pace_section() + this.verify_section() + this.tracking_section()
						+ `<div class="sch-health"><button class="btn btn-default btn-sm sch-health-btn">${__("Check email health (SPF, DKIM, DMARC)")}</button>
						<div class="sch-health-out"></div></div>`;
			case "brevo":
				return `<div class="sch-note small">${__("Brevo's free plan sends up to 300 emails a day. Each business signs up for its own free account at")} <a href="https://www.brevo.com/pricing/" target="_blank" rel="noopener">brevo.com</a> ${__("(Settings → SMTP & API → API keys), verifies its sender address in Brevo, then pastes the key here. Your emails never share another business's account or limit.")}</div>`
					+ this.section(__("Account"), this.fields([
						{ f: "email_provider", type: "select", label: __("Send email through"), options: ["System Email", "Twilio SendGrid", "Brevo"] },
						{ f: "brevo_api_key", type: "secret", label: __("API key") },
						{ f: "brevo_sender_email", label: __("Sender email (verified in Brevo)") }]))
					+ this.section(__("Your Brevo plan"), this.fields([
						{ f: "brevo_daily_cap", type: "number", label: __("Emails per day"), help: __("Free plan: 300. After upgrading in Brevo, raise it, or enter 0 for no cap.") }]))
					+ this.pace_section()
					+ this.section(__("Bounces and unsubscribes"), this.fields([
						{ f: "brevo_webhook_secret", type: "secret", label: __("Webhook secret") }]))
					+ this.copy_row(__("Notify URL in Brevo (Transactional → Webhooks)"), d.email.brevo_notify)
					+ `<div class="sch-note small">${__("Add your webhook secret in place of &lt;your secret&gt; in the notify URL. Brevo does not sign its events, so the secret is the check.")}</div>`;
			case "whatchimp":
				return this.whatchimp_section();
			case "sendgrid":
				return this.section(__("Account"), this.fields([
						{ f: "email_provider", type: "select", label: __("Send email through"), options: ["System Email", "Twilio SendGrid", "Brevo"] },
						{ f: "sendgrid_api_key", type: "secret", label: __("API key") },
						{ f: "sendgrid_from_email", label: __("From address (verified in SendGrid)") },
						{ f: "sendgrid_webhook_key", type: "textarea", label: __("Signed Event Webhook public key"), help: __("Bounces and spam reports then reach your do-not-contact list.") }]))
					+ this.section(__("Paste into SendGrid"), this.copy_row(__("Mail Settings → Event Webhook → HTTP POST URL"), t.urls.sendgrid_events));
			default:
				return "";
			}
		}

		bind(p, key, d) {
			p.find(".sch-wa-signup").on("click", () => this.wa_signup());
			p.find(".sch-wa-check").on("click", (ev) => this.call("whatsapp_check", { account: ev.currentTarget.dataset.account }).then(() => this.load()));
			p.find(".sch-wa-disconnect").on("click", (ev) => {
				const { account, number } = ev.currentTarget.dataset;
				frappe.confirm(__("Disconnect {0}? Your conversations are kept.", [e(number)]),
					() => this.call("whatsapp_disconnect", { account }).then(() => this.load()));
			});
			p.find(".sch-open-chat-channels").on("click", (ev) => { ev.preventDefault(); frappe.set_route("conversation-inboxes"); });
			p.find(".sch-show-old-chat").on("click", (ev) => { ev.preventDefault(); p.find(".sch-old-chat").toggle(); });
			p.find(".sch-copy-url").on("click", (ev) => frappe.utils.copy_to_clipboard(ev.currentTarget.dataset.url));
				p.find(".sch-track-btn").on("click", () => frappe.xcall("reckon_sales_agent.api_channels.check_tracking_domain")
					.then((r) => p.find(".sch-track-out").css("color", r.ok ? "var(--green-600, #0ca30c)" : "var(--red-500, #d03b3b)").text(r.detail)));
				p.find(".sch-health-btn").on("click", (ev) => frappe.xcall("reckon_sales_agent.api_deliverability.email_health")
					.then((h) => p.find(".sch-health-out").html(this.email_health_html(h))));
			p.find(".sch-connect").on("click", (ev) => {
				$(ev.currentTarget).prop("disabled", true);
				this.call("social_connect", { provider: ev.currentTarget.dataset.provider })
					.then((url) => (window.location.href = url)).catch(() => $(ev.currentTarget).prop("disabled", false));
			});
			const account = (ev) => $(ev.currentTarget).closest(".sch-account").data("name");
			p.find(".sch-on").on("change", (ev) => this.call("set_account", { account: account(ev), enabled: ev.currentTarget.checked ? 1 : 0 }).then((r) => this.refresh(r)));
			p.find(".sch-msg").on("change", (ev) => this.call("set_account", { account: account(ev), receive_messages: ev.currentTarget.checked ? 1 : 0 }).then((r) => this.refresh(r)));
			p.find(".sch-test").on("click", (ev) => {
				const name = account(ev);
				this.call("check_account", { account: name }).then((r) => {
					const row = ((r && r.accounts) || []).find((a) => a.name === name);
					this.refresh(r);
					if (row && row.last_error) frappe.show_alert({ message: plain_error(row.last_error), indicator: "orange" }, 8);
					else frappe.show_alert({ message: __("Checked: this connection works."), indicator: "green" });
				});
			});
			p.find(".sch-save").on("click", (ev) => {
				const data = {};
				p.find("[data-f]").each((_, el) => { data[el.dataset.f] = el.type === "checkbox" ? (el.checked ? 1 : 0) : el.value; });
				$(ev.currentTarget).prop("disabled", true);
				this.call($(ev.currentTarget).data("scope") === "platform" ? "save_platform_settings" : "save_settings", { data: JSON.stringify(data) }).then((r) => this.refresh(r, __("Saved")))
					.finally(() => $(ev.currentTarget).prop("disabled", false));
			});
			p.find(".sch-wc-save").on("click", () => this.call("set_webchat", { data: JSON.stringify({
				enabled: p.find(".sch-wc-on").is(":checked") ? 1 : 0, title: p.find(".sch-wc-title").val(),
				welcome: p.find(".sch-wc-welcome").val(), origins: p.find(".sch-wc-origins").val(),
			}) }).then((r) => this.refresh(r, __("Website chat saved"))));
			p.find(".sch-fast-save").on("click", () => this.call("set_fast_answers", { data: JSON.stringify({
				auto_answer: p.find(".sch-auto").is(":checked") ? 1 : 0, comment_to_chat: p.find(".sch-comments").is(":checked") ? 1 : 0,
				sla_minutes: Number(p.find(".sch-sla").val() || 0), whatsapp: p.find(".sch-wa").is(":checked") ? 1 : 0,
				agents: p.find(".sch-agents").val(), auto_assign: p.find(".sch-assign").is(":checked") ? 1 : 0,
				call_routing: p.find(".sch-routing").val(), crm_copilot: p.find(".sch-crm").is(":checked") ? 1 : 0,
			}) }).then((r) => this.refresh(r, __("Saved"))));
			p.find(".sch-token").on("click", () => frappe.confirm(__("Make a new verify token? The old one stops working in the Meta app."),
				() => this.call("new_verify_token").then((token) => frappe.msgprint({ title: __("Paste this into the Meta app's webhook settings"),
					message: `<pre class="sch-code">${e(token)}</pre><p>${__("It is shown only once.")}</p>` }))));
			if (!d.can_manage) p.find("input, select, textarea").not(".sch-copy-url").prop("disabled", true);
		}
	}
})();
