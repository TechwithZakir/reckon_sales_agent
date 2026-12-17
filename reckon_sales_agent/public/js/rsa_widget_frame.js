// The chat that runs inside the widget's own frame (and on the full-page chat). All visitor and server text is put
// on the page with textContent only. The session token lives in this frame's localStorage and travels only in the
// body of our own requests: never in an address, a header or a cookie.
(function () {
	"use strict";
	var rootEl = document.getElementById("rsa-root");
	if (!rootEl) return;
	var boot = {};
	try { boot = JSON.parse(rootEl.getAttribute("data-boot") || "{}"); } catch (err) { boot = {}; }
	var KEY = boot.key || "";
	var API = boot.api || "";
	var PAGE = !!boot.page;
	var parents = boot.parents || [];
	var STORE = "rsa_chat_" + KEY;
	var inFrame = window.parent !== window;

	var STR = {
		en: { chat: "Chat", send: "Send", write: "Write a message…", name: "Your name", email: "Email", phone: "Phone (optional)",
			close: "Close chat", attach: "Attach a file", away: "We are away right now.", you: "You", us: "Support",
			assistant: "Assistant", retry: "Could not send. Tap to try again.", offline: "You seem to be offline.",
			consent: "I agree", emailReq: "Please enter your email so we can reply.", ended: "This chat has ended. Starting a new one.",
			transcript: "Email me this chat", transcriptDone: "Sent. Check your email.", rate: "Rate this chat", unread: "new messages",
			start: "Start chat", tooBig: "That file is too big or not allowed.", sending: "Sending…", wait: "Please wait a moment.",
			human: "Please confirm you are a person to send your message.", humanFail: "We could not check that. Please try again." },
		bn: { chat: "চ্যাট", send: "পাঠান", write: "একটি বার্তা লিখুন…", name: "আপনার নাম", email: "ইমেইল", phone: "ফোন (ঐচ্ছিক)",
			close: "চ্যাট বন্ধ করুন", attach: "ফাইল যুক্ত করুন", away: "আমরা এখন অনুপস্থিত।", you: "আপনি", us: "সহায়তা",
			assistant: "সহকারী", retry: "পাঠানো যায়নি। আবার চেষ্টা করতে ট্যাপ করুন।", offline: "আপনি অফলাইনে আছেন মনে হচ্ছে।",
			consent: "আমি সম্মত", emailReq: "উত্তর দিতে আপনার ইমেইল দিন।", ended: "এই চ্যাট শেষ হয়েছে। নতুন চ্যাট শুরু হচ্ছে।",
			transcript: "এই চ্যাট ইমেইলে পাঠান", transcriptDone: "পাঠানো হয়েছে। ইমেইল দেখুন।", rate: "এই চ্যাটের রেটিং দিন",
			unread: "নতুন বার্তা", start: "চ্যাট শুরু করুন", tooBig: "ফাইলটি বড় বা অনুমোদিত নয়।", sending: "পাঠানো হচ্ছে…",
			wait: "একটু অপেক্ষা করুন।",
			human: "বার্তা পাঠাতে নিশ্চিত করুন যে আপনি একজন মানুষ।", humanFail: "যাচাই করা যায়নি। আবার চেষ্টা করুন।" }
	};
	var lang = "en";
	function t(k) { return (STR[lang] || STR.en)[k] || STR.en[k] || k; }

	var token = null;
	var cfg = null;
	var seen = {};          // message id -> true
	var lastId = null;
	var opened = PAGE;
	var unread = 0;
	var pollTimer = null;
	var pollEvery = 4;
	var parentPage = "";
	var parentIsPhone = false; // the host page is phone-sized; this frame is only as wide as the bubble, so it cannot tell
	var typedAt = 0, firstKey = 0;
	var pending = {};       // client_id -> element
	var uploads = [];       // tickets for the next message
	var prechatDone = false;
	var onlineBlocked = 0;

	try { token = localStorage.getItem(STORE) || null; } catch (err) { token = null; }
	function saveToken(v) {
		token = v;
		try { if (v) localStorage.setItem(STORE, v); else localStorage.removeItem(STORE); } catch (err) { /* private mode */ }
	}

	// ---------------------------------------------------------------- DOM
	function el(tag, cls, text) {
		var n = document.createElement(tag);
		if (cls) n.className = cls;
		if (text != null) n.textContent = text;
		return n;
	}
	var bubbleBtn = el("button", "rsa-launch"); bubbleBtn.type = "button";
	var badge = el("span", "rsa-badge"); badge.hidden = true;
	var panel = el("section", "rsa-panel"); panel.setAttribute("role", "dialog"); panel.hidden = true;
	var head = el("header", "rsa-head");
	var headText = el("div", "rsa-headtext");
	var title = el("strong", "rsa-title");
	var tagline = el("span", "rsa-tag");
	headText.appendChild(title); headText.appendChild(tagline);
	var closeBtn = el("button", "rsa-x", "×"); closeBtn.type = "button";
	head.appendChild(headText);
	if (!PAGE) head.appendChild(closeBtn);
	var log = el("div", "rsa-log"); log.setAttribute("role", "log"); log.setAttribute("aria-live", "polite");
	var notice = el("div", "rsa-notice"); notice.hidden = true;
	var form = el("form", "rsa-form"); form.noValidate = true;
	var pre = el("div", "rsa-pre"); pre.hidden = true;
	var inName = el("input"); inName.maxLength = 80; inName.autocomplete = "name";
	var inEmail = el("input"); inEmail.type = "email"; inEmail.maxLength = 140; inEmail.autocomplete = "email";
	var inPhone = el("input"); inPhone.maxLength = 20; inPhone.autocomplete = "tel";
	var consentRow = el("label", "rsa-consent"); consentRow.hidden = true;
	var consentBox = el("input"); consentBox.type = "checkbox";
	var consentText = el("span"); consentRow.appendChild(consentBox); consentRow.appendChild(consentText);
	pre.appendChild(inName); pre.appendChild(inEmail); pre.appendChild(inPhone); pre.appendChild(consentRow);
	var hp = el("input", "rsa-hp"); hp.type = "text"; hp.tabIndex = -1; hp.autocomplete = "off"; hp.setAttribute("aria-hidden", "true");
	hp.name = "website";
	var row = el("div", "rsa-row");
	var text = el("textarea", "rsa-text"); text.rows = 1; text.maxLength = 4000;
	var attachBtn = el("button", "rsa-attach", "+"); attachBtn.type = "button"; attachBtn.hidden = true;
	var fileIn = el("input"); fileIn.type = "file"; fileIn.hidden = true; fileIn.accept = ".jpg,.jpeg,.png,.webp,.pdf,.txt";
	var sendBtn = el("button", "rsa-send"); sendBtn.type = "submit";
	row.appendChild(attachBtn); row.appendChild(text); row.appendChild(sendBtn);
	var tools = el("div", "rsa-tools");
	var mailBtn = el("button", "rsa-link"); mailBtn.type = "button";
	tools.appendChild(mailBtn);
	var err = el("div", "rsa-err"); err.setAttribute("role", "alert");
	form.appendChild(pre); form.appendChild(hp); form.appendChild(row); form.appendChild(fileIn);
	panel.appendChild(head); panel.appendChild(notice); panel.appendChild(log); panel.appendChild(err); panel.appendChild(form); panel.appendChild(tools);
	bubbleBtn.appendChild(badge);
	if (!PAGE) rootEl.appendChild(bubbleBtn);
	rootEl.appendChild(panel);

	function applyLang() {
		bubbleBtn.setAttribute("aria-label", cfg && cfg.launcher_label ? cfg.launcher_label : t("chat"));
		closeBtn.setAttribute("aria-label", t("close"));
		panel.setAttribute("aria-label", cfg && cfg.title ? cfg.title : t("chat"));
		inName.placeholder = t("name"); inName.setAttribute("aria-label", t("name"));
		inEmail.placeholder = t("email"); inEmail.setAttribute("aria-label", t("email"));
		inPhone.placeholder = t("phone"); inPhone.setAttribute("aria-label", t("phone"));
		text.placeholder = t("write"); text.setAttribute("aria-label", t("write"));
		sendBtn.textContent = t("send");
		attachBtn.setAttribute("aria-label", t("attach"));
		mailBtn.textContent = t("transcript");
		document.documentElement.lang = lang;
	}

	function colourVar(name) {
		var map = { grey: "#4b5563", red: "#c62828", orange: "#d9480f", amber: "#b7791f", green: "#2f855a", teal: "#0f766e",
			blue: "#1f6feb", indigo: "#4f46e5", purple: "#7e3ff2", pink: "#be185d" };
		return map[name] || map.blue;
	}

	// ---------------------------------------------------------------- messages
	var URL_RE = /(https?:\/\/[^\s<>"']+)/g;
	function fill(node, value) {
		// plain text with clickable http(s) links, built from nodes: nothing is ever parsed as HTML
		var parts = String(value).split(URL_RE);
		parts.forEach(function (part, i) {
			if (i % 2 === 1) {
				var a = document.createElement("a");
				a.textContent = part;
				a.href = part;
				a.target = "_blank";
				a.rel = "noopener noreferrer nofollow ugc";
				node.appendChild(a);
			} else if (part) {
				node.appendChild(document.createTextNode(part));
			}
		});
	}
	function addMessage(m, mine, cid) {
		var wrap = el("div", "rsa-msg " + (mine ? "you" : "us"));
		var body = el("div", "rsa-body");
		fill(body, m.text || "");
		wrap.appendChild(body);
		(m.files || []).forEach(function (f) {
			var chip = el("div", "rsa-file", (f.name || "file") + (f.size ? " (" + Math.ceil(f.size / 1024) + " KB)" : ""));
			wrap.appendChild(chip);
		});
		var who = mine ? t("you") : (cfg && cfg.show_assistant_label && m.from === "assistant" ? t("assistant") : t("us"));
		wrap.setAttribute("aria-label", who);
		log.appendChild(wrap);
		log.scrollTop = log.scrollHeight;
		if (cid) pending[cid] = wrap;
		return wrap;
	}
	function ingest(list, announce) {
		var added = 0;
		(list || []).forEach(function (m) {
			if (!m || seen[m.id]) return;
			seen[m.id] = true;
			lastId = m.id;
			if (m.from === "you") {
				// our own message, echoed back: the placeholder we drew is already there
				var done = false;
				Object.keys(pending).forEach(function (cid) {
					if (!done && pending[cid] && pending[cid].firstChild && pending[cid].firstChild.textContent === (m.text || "")) {
						pending[cid].classList.remove("sending"); delete pending[cid]; done = true;
					}
				});
				if (done) return;
				addMessage(m, true);
			} else {
				addMessage(m, false);
				added++;
			}
		});
		if (added && announce && !opened) { unread += added; showBadge(); }
		if (added && opened) markSeen();
	}
	function showBadge() {
		badge.hidden = unread <= 0;
		badge.textContent = unread > 9 ? "9+" : String(unread);
		badge.setAttribute("aria-label", unread + " " + t("unread"));
	}

	// ---------------------------------------------------------------- network
	function call(name, payload, big) {
		return fetch(API + name, {
			method: "POST", credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store",
			headers: { "Content-Type": "text/plain;charset=UTF-8" },
			body: JSON.stringify(payload)
		}).then(function (r) {
			return r.json().catch(function () { return { ok: false, error: t("wait") }; });
		}).catch(function () { return { ok: false, error: t("offline"), net: true }; });
	}
	function withToken(extra) { var o = { token: token }; for (var k in extra) o[k] = extra[k]; return o; }

	function adopt(res) {
		if (res.data && res.data.token) saveToken(res.data.token);
	}

	function open() {
		return call("widget_open", { key: KEY, token: token || undefined, page_url: parentPage }).then(function (res) {
			if (!res.ok) {
				if (res.error) { setNotice(res.error); }
				return false;
			}
			var d = res.data;
			cfg = d.config; saveToken(d.token);
			lang = (cfg.locale === "bn") ? "bn" : "en";
			title.textContent = cfg.title || t("chat");
			tagline.textContent = cfg.tagline || "";
			tagline.hidden = !cfg.tagline;
			rootEl.style.setProperty("--rsa-colour", colourVar(cfg.colour));
			rootEl.classList.toggle("left", cfg.position === "Left");
			bubbleBtn.textContent = ""; bubbleBtn.appendChild(el("span", "rsa-ico", "💬")); bubbleBtn.appendChild(badge);
			if (cfg.launcher_label) { bubbleBtn.classList.add("wide"); bubbleBtn.appendChild(el("span", "rsa-lbl", cfg.launcher_label)); }
			attachBtn.hidden = !cfg.allow_visitor_attachments;
			pollEvery = d.poll_seconds || 4;
			applyLang();
			if (cfg.hidden) { rootEl.hidden = true; return false; }
			if (!d.resumed || !(d.messages || []).length) {
				if (cfg.welcome_text) addMessage({ text: cfg.welcome_text, from: "agent" }, false);
			}
			ingest(d.messages, false);
			prechatDone = !!(d.messages && d.messages.length);
			setNotice(cfg.away_message || "");
			pre.hidden = prechatDone || !(cfg.prechat_enabled || cfg.collect_email_mode !== "Off" || cfg.consent_text);
			inName.hidden = !cfg.prechat_enabled; inPhone.hidden = !cfg.prechat_enabled;
			inEmail.hidden = !(cfg.prechat_enabled || cfg.collect_email_mode !== "Off");
			if (cfg.consent_text) {
				consentRow.hidden = false; consentText.textContent = cfg.consent_text + " ";
				if (cfg.consent_link) {
					var a = document.createElement("a"); a.textContent = "↗"; a.href = cfg.consent_link; a.target = "_blank";
					a.rel = "noopener noreferrer nofollow"; consentText.appendChild(a);
				}
			}
			return true;
		});
	}
	function setNotice(msg) { notice.textContent = msg || ""; notice.hidden = !msg; }

	function poll() {
		clearTimeout(pollTimer);
		if (!token || document.hidden && !opened) { schedule(); return; }
		call("widget_poll", withToken({ after: lastId || undefined })).then(function (res) {
			if (res.ok) {
				adopt(res);
				ingest(res.data.messages, true);
				pollEvery = res.data.poll_seconds || pollEvery;
			} else if (res.retry_after) {
				pollEvery = Math.max(pollEvery, res.retry_after);
			} else if (res.error && !res.net) {
				saveToken(null); seen = {}; lastId = null; log.textContent = "";
				open().then(function () { setNotice(t("ended")); });
			}
			schedule();
		});
	}
	function schedule() {
		clearTimeout(pollTimer);
		var every = Math.max(2, opened ? pollEvery : Math.max(pollEvery, 20));
		pollTimer = setTimeout(poll, every * 1000);
	}
	function markSeen() { if (token && lastId) call("widget_seen", withToken({ up_to: lastId })); }

	// ---------------------------------------------------------------- sending
	function newClientId() {
		var a = new Uint8Array(12);
		(window.crypto || window.msCrypto).getRandomValues(a);
		return "c" + Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
	}
	// The human check (Cloudflare Turnstile). It is drawn only when the server asks for it; the visitor's answer goes back in
	// the body of the same send, and the server (not this page) decides whether it is good.
	var challengeBox = el("div", "rsa-challenge"); challengeBox.hidden = true;
	panel.insertBefore(challengeBox, form);
	var turnstileLoading = null;
	function loadTurnstile() {
		if (window.turnstile) return Promise.resolve();
		if (turnstileLoading) return turnstileLoading;
		turnstileLoading = new Promise(function (resolve, reject) {
			var s = document.createElement("script");
			s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
			s.async = true; s.onload = resolve; s.onerror = function () { turnstileLoading = null; reject(); };
			document.head.appendChild(s);
		});
		return turnstileLoading;
	}
	function challenge(done) {
		var siteKey = cfg && cfg.captcha && cfg.captcha.site_key;
		if (!siteKey) { done(null); return; }
		challengeBox.hidden = false; challengeBox.textContent = "";
		challengeBox.appendChild(el("p", "rsa-challenge-text", t("human")));
		var holder = el("div"); challengeBox.appendChild(holder);
		loadTurnstile().then(function () {
			window.turnstile.render(holder, { sitekey: siteKey, callback: function (answer) {
				challengeBox.hidden = true; challengeBox.textContent = ""; done(answer);
			}, "error-callback": function () { err.textContent = t("humanFail"); } });
		}).catch(function () { err.textContent = t("humanFail"); });
	}
	function sendText(value, cid, retryEl, answer) {
		var payload = withToken({ text: value, client_id: cid, hp: hp.value, typing_ms: firstKey ? Date.now() - firstKey : 0,
			page_url: parentPage, locale: lang });
		if (!prechatDone && !pre.hidden) {
			payload.prechat = { name: inName.value, email: inEmail.value, phone: inPhone.value, consent: consentBox.checked };
		}
		if (uploads.length) payload.attachments = uploads.slice();
		if (answer) payload.captcha = answer;
		return call("widget_send", payload).then(function (res) {
			var node = pending[cid];
			if (!res.ok && res.code === "captcha_needed") {
				err.textContent = res.error || "";
				challenge(function (token) { if (token) sendText(value, cid, retryEl, token); });
				return;
			}
			if (res.ok) {
				adopt(res);
				if (node) node.classList.remove("sending");
				delete pending[cid];
				uploads = []; prechatDone = true; pre.hidden = true; err.textContent = "";
				pollEvery = (res.data && res.data.poll_seconds) || 4;
				schedule();
			} else {
				if (node) {
					node.classList.remove("sending"); node.classList.add("failed");
					node.title = t("retry");
					node.onclick = function () { node.classList.remove("failed"); node.classList.add("sending"); node.onclick = null; sendText(value, cid); };
				}
				err.textContent = res.error || t("offline");
				if (res.retry_after) pollEvery = Math.max(pollEvery, res.retry_after);
			}
		});
	}
	var lastSent = "", lastSentAt = 0;
	form.addEventListener("submit", function (e) {
		e.preventDefault();
		var value = text.value.trim();
		if (!value || !token) return;
		if (!pre.hidden) {
			if (cfg.collect_email_mode === "Required" && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(inEmail.value.trim())) { err.textContent = t("emailReq"); inEmail.focus(); return; }
			if (cfg.consent_text && !consentBox.checked) { err.textContent = cfg.consent_text; consentBox.focus(); return; }
		}
		var now = Date.now();
		if (value === lastSent && now - lastSentAt < 1500) return; // a double click or a double Enter sends once
		lastSent = value; lastSentAt = now;
		var cid = newClientId();
		var node = addMessage({ text: value }, true, cid);
		node.classList.add("sending");
		text.value = ""; firstKey = 0; autosize();
		sendText(value, cid);
	});
	text.addEventListener("keydown", function (e) {
		if (!firstKey) firstKey = Date.now();
		if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit ? form.requestSubmit() : sendBtn.click(); }
	});
	var typingSent = 0;
	text.addEventListener("input", function () {
		autosize();
		if (token && Date.now() - typingSent > 5000 && text.value) { typingSent = Date.now(); call("widget_typing", withToken({})); }
	});
	function autosize() { text.style.height = "auto"; text.style.height = Math.min(text.scrollHeight, 110) + "px"; }

	attachBtn.addEventListener("click", function () { fileIn.click(); });
	fileIn.addEventListener("change", function () {
		var f = fileIn.files && fileIn.files[0];
		fileIn.value = "";
		if (!f || !token) return;
		err.textContent = t("sending");
		call("widget_attach_begin", withToken({ name: f.name, mime: f.type, size: f.size })).then(function (res) {
			if (!res.ok) { err.textContent = res.error || t("tooBig"); return; }
			var ticket = res.data.upload;
			var reader = new FileReader();
			reader.onload = function () {
				var b64 = String(reader.result).split(",")[1] || "";
				call("widget_attach_finish", withToken({ upload: ticket, data: b64 })).then(function (r2) {
					if (r2.ok) { uploads.push(ticket); err.textContent = ""; addMessage({ text: "", files: [{ name: f.name, size: f.size }] }, true); }
					else err.textContent = r2.error || t("tooBig");
				});
			};
			reader.readAsDataURL(f);
		});
	});
	mailBtn.addEventListener("click", function () {
		var address = inEmail.value.trim() || window.prompt(t("email"), "");
		if (!address || !token) return;
		call("widget_transcript", withToken({ email: address })).then(function (res) {
			err.textContent = res.ok ? t("transcriptDone") : (res.error || t("wait"));
		});
	});

	// ---------------------------------------------------------------- open / close and the host page
	function tell(msg) {
		if (!inFrame) return;
		msg.rsa = 1;
		// Only sizes and "ready" travel up, nothing private. The loader checks event.origin and event.source itself,
		// and the browser already refused to frame this page on any site that is not on the allowed list.
		window.parent.postMessage(msg, "*");
	}
	function layout() {
		if (PAGE) return;
		if (!opened) tell({ type: "size", width: bubbleBtn.classList.contains("wide") ? 220 : 76, height: 76, side: cfg && cfg.position });
		else tell({ type: "size", width: 400, height: 640, side: cfg && cfg.position, full: parentIsPhone });
	}
	function setOpen(v) {
		opened = !!v;
		panel.hidden = !opened;
		bubbleBtn.hidden = opened && window.innerWidth < 520;
		if (opened) { unread = 0; showBadge(); text.focus(); markSeen(); pollEvery = 4; schedule(); }
		layout();
	}
	bubbleBtn.addEventListener("click", function () { setOpen(!opened); });
	closeBtn.addEventListener("click", function () { setOpen(false); bubbleBtn.focus(); });
	document.addEventListener("keydown", function (e) { if (e.key === "Escape" && opened && !PAGE) setOpen(false); });

	window.addEventListener("message", function (event) {
		if (!inFrame || event.source !== window.parent) return;
		// the parent is whichever website embedded us; the browser already refused any site not on the allowed list
		var d = event.data;
		if (!d || d.rsa !== 1) return;
		if (d.type === "page" && typeof d.url === "string") { parentPage = d.url.slice(0, 500); parentIsPhone = d.mobile === true; if (opened) layout(); }
		else if (d.type === "open") setOpen(true);
		else if (d.type === "close") setOpen(false);
		else if (d.type === "toggle") setOpen(!opened);
	});

	// ---------------------------------------------------------------- start
	applyLang();
	open().then(function (ok) {
		if (!ok) return;
		if (PAGE) { panel.hidden = false; }
		layout();
		if (PAGE && cfg) document.title = cfg.title || t("chat");
		schedule();
	});
	if (!inFrame) { /* opened as its own page */ }
	tell({ type: "ready" });
	window.addEventListener("online", function () { err.textContent = ""; poll(); });
	window.addEventListener("offline", function () { err.textContent = t("offline"); });
})();
