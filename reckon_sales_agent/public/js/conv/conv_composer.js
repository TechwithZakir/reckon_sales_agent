/* Conversations: the reply box.
 *
 * Reply / Private note toggle, a small rich-text bar (it only types plain marks like **bold**; the server never gets
 * HTML from here), emoji, attachments (only where the inbox allows them), a voice note, the agent's signature, "/" quick
 * replies, @mentions in notes, macros, and the AI helper (rewrite, summarise, suggest a reply). The AI helper is optional:
 * when the assistant is not there the box says so and carries on.
 *
 * The suggestion box listens for the page event `conv:copilot:suggest` ({ conversation, text, citations[] }) so the
 * assistant screens can offer a draft without knowing this file. Using a suggestion fires `conv:copilot:use`.
 */
(function () {
	"use strict";
	const rc = (window.rsa_conv = window.rsa_conv || {});
	const { e, icon, plain } = rc;
	const SIGN_KEY = "rsa_conv_signature";
	const MAX_FILES = 3, MAX_BYTES = 10 * 1024 * 1024, MAX_VOICE_S = 120;
	const EMOJI = ["😀", "😊", "😂", "🙂", "😉", "😍", "🙏", "👍", "👋", "🎉", "✅", "❗", "❓", "😢", "😔", "🤝", "💡", "📞", "📧", "📎", "⏰", "🚚", "💳", "🎁", "⭐", "🔥", "👌", "🙌", "😅", "🤔", "👏", "💬"];
	const TONES = () => [["friendly", __("Make it friendlier")], ["formal", __("Make it more formal")], ["shorter", __("Make it shorter")]];

	class Composer {
		constructor(app) {
			this.app = app;
			this.mode = "reply";
			this.mentions = [];
			this.files = [];
			this.drafts = {};
			this.sig = rc.pref.get(SIGN_KEY, { text: "", on: false });
			this.busy = false;
			this.onSuggest = (ev) => { const d = ev && ev.detail; if (d && String(d.conversation) === String(this.id)) this.showSuggestion(d); };
		}

		html() {
			const a = this.app;
			const can = a.canReply !== false;
			if (!can) return `<div class="cv-comp readonly"><p class="cv-muted">${icon("lock")} ${e(__("You can read this conversation, but not reply to it."))}</p></div>`;
			const att = a.attachmentsAllowed();
			const voice = att && typeof navigator !== "undefined" && navigator.mediaDevices && window.MediaRecorder;
			const b = (act, ic, label) => `<button type="button" class="cv-ibtn" data-c="${act}" aria-label="${e(label)}" title="${e(label)}">${icon(ic)}</button>`;
			return `<div class="cv-comp" data-mode="reply">
				<div class="cv-comp-tabs" role="tablist" aria-label="${e(__("What are you writing"))}">
					<button type="button" role="tab" class="cv-ctab on" data-mode="reply" aria-selected="true">${icon("reply")}${e(__("Reply"))}</button>
					<button type="button" role="tab" class="cv-ctab" data-mode="note" aria-selected="false">${icon("lock")}${e(__("Private note"))}</button>
				</div>
				<button type="button" class="cv-ibtn cv-only-narrow cv-extras-btn" data-c="extras" aria-expanded="false" aria-label="${e(__("Formatting and extras"))}" title="${e(__("Formatting and extras"))}">${icon("more")}</button>
				<div class="conv-copilot-slot cv-suggest" data-role="suggest" hidden></div>
				<div class="cv-comp-box">
					<div class="cv-wa" data-role="wa" hidden></div>
					<p class="cv-note-hint" data-role="hint" hidden>${icon("lock")} ${e(__("Only your team sees this. Type @ to ask a teammate."))}</p>
					<textarea class="cv-comp-text" rows="3" maxlength="10000" data-role="text" aria-label="${e(__("Your message"))}" placeholder="${e(__("Write a reply. Type / for quick replies."))}"></textarea>
					<div class="cv-pop" data-role="pop" hidden></div>
					<ul class="cv-pending" data-role="pending"></ul>
					<p class="cv-err" data-role="err" role="alert" hidden></p>
					<div class="cv-comp-bar">
						<div class="cv-comp-tools" role="toolbar" aria-label="${e(__("Formatting and extras"))}">
							${b("bold", "bold", __("Bold"))}${b("italic", "italic", __("Italic"))}${b("list", "list", __("List"))}${b("link", "link", __("Link"))}${b("code", "code", __("Code"))}
							<span class="cv-sep"></span>
							${b("emoji", "smile", __("Emoji"))}${att ? b("attach", "clip", __("Attach a file")) : ""}${voice ? b("voice", "mic", __("Record a voice note")) : ""}
							${b("sign", "edit", __("My signature"))}${b("macros", "list", __("Macros"))}
							<span class="cv-sep"></span>
							<button type="button" class="cv-btn cv-ai" data-c="ai" aria-haspopup="menu">${icon("sparkle")}${e(__("AI help"))}</button>
						</div>
						<div class="cv-comp-send"><span class="cv-hint">${e(__("Ctrl + Enter to send"))}</span>
							<button type="button" class="cv-btn cv-btn-primary" data-c="send">${icon("send")}<span data-role="sendt">${e(__("Send"))}</span></button></div>
					</div>
					<input type="file" class="cv-sr" data-role="file" multiple tabindex="-1" aria-hidden="true">
				</div></div>`;
		}

		mount($host, convId) {
			this.$host = $host;
			this.id = convId;
			document.removeEventListener("conv:copilot:suggest", this.onSuggest);
			document.addEventListener("conv:copilot:suggest", this.onSuggest);
			const $c = this.$c = $host.find(".cv-comp");
			if (!$c.length || $c.hasClass("readonly")) return;
			this.$t = $c.find('[data-role="text"]');
			const d = this.drafts[convId] || {};
			this.setMode(d.mode || "reply", true);
			this.$t.val(d[this.mode] || "");
			this.grow();
			$c.on("change", 'input[name="tpl"]', (ev) => this.templateShow(Number(ev.currentTarget.value)));
			$c.on("input", "[data-wa-p]", () => this.templatePreview());
			$c.on("submit", "[data-wa-form]", (ev) => { ev.preventDefault(); this.templateSend(ev.currentTarget); });
			$c.on("keydown", "[data-wa-form]", (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); this.templateClose(); } });
			$c.on("click", "[data-mode]", (ev) => this.setMode(ev.currentTarget.dataset.mode));
			$c.on("click", "[data-c]", (ev) => this.tool(ev.currentTarget.dataset.c, ev.currentTarget));
			this.$t.on("input", () => { this.grow(); this.remember(); this.suggestPop(); });
			this.$t.on("keydown", (ev) => this.keys(ev));
			$c.find('[data-role="file"]').on("change", (ev) => { this.addFiles(Array.from(ev.target.files || [])); ev.target.value = ""; });
			$c.on("click", "[data-rm]", (ev) => { this.files.splice(Number(ev.currentTarget.dataset.rm), 1); this.renderFiles(); });
			$c.on("click", "[data-pick]", (ev) => this.pick(Number(ev.currentTarget.dataset.pick)));
			$c.on("click", "[data-sg]", (ev) => this.suggestion(ev.currentTarget.dataset.sg));
			$c.on("click", "[data-emoji]", (ev) => { this.insert(ev.currentTarget.dataset.emoji); this.closePop(); });
			$c.on("click", "[data-tone]", (ev) => this.ai("rewrite", ev.currentTarget.dataset.tone));
			$c.on("click", "[data-macro]", (ev) => this.macro(ev.currentTarget.dataset.macro));
			$c.on("click", "[data-ai]", (ev) => this.ai(ev.currentTarget.dataset.ai));
			this.renderFiles();
			this.applyWindow();
		}

		unmount() {
			document.removeEventListener("conv:copilot:suggest", this.onSuggest);
			this.remember();
			this.stopVoice(true);
		}

		remember() {
			if (!this.id || !this.$t) return;
			const d = (this.drafts[this.id] = this.drafts[this.id] || {});
			d[this.mode] = this.$t.val();
			d.mode = this.mode;
		}

		// Phones: the box is one line high and grows with the text (the CSS caps it). Elsewhere it keeps its own size.
		phone() { return !!(window.matchMedia && matchMedia("(max-width: 767px)").matches); }
		grow() {
			const t = this.$t && this.$t[0];
			if (!t) return;
			t.style.height = "";
			if (this.phone() && t.value) t.style.height = `${t.scrollHeight + 2}px`;
		}
		extras(btn) {
			const open = !this.$c.hasClass("extras");
			this.$c.toggleClass("extras", open);
			$(btn).attr("aria-expanded", String(open)).toggleClass("on", open);
			if (!open) this.closePop();
		}

		focus(mode) { if (mode) this.setMode(mode); if (this.$t) this.$t.trigger("focus"); }

		setMode(mode, quiet) {
			if (!this.$c) return;
			if (!quiet) this.remember();
			this.mode = mode === "note" ? "note" : "reply";
			const note = this.mode === "note";
			this.$c.attr("data-mode", this.mode).toggleClass("note", note);
			this.$c.find(".cv-ctab").each((i, el) => { const on = el.dataset.mode === this.mode; $(el).toggleClass("on", on).attr("aria-selected", on); });
			this.$c.find('[data-role="hint"]').prop("hidden", !note);
			this.$c.find('[data-role="sendt"]').text(note ? __("Add note") : __("Send"));
			this.applyWindow();
			// a phone's one-line box would cut the long hint off
			this.$t.attr("placeholder", this.phone() ? (note ? __("Private note") : __("Write a reply")) : note ? __("Write a note for your team. Type @ to ask a teammate.") : __("Write a reply. Type / for quick replies."));
			if (!quiet) { const d = this.drafts[this.id] || {}; this.$t.val(d[this.mode] || ""); this.grow(); this.closePop(); this.$t.trigger("focus"); }
		}

		// ---- toolbar -------------------------------------------------------------------------------------------------
		tool(act, el) {
			const wrap = { bold: ["**", "**", __("bold text")], italic: ["_", "_", __("italic text")], code: ["`", "`", __("code")] };
			if (wrap[act]) return this.wrap(...wrap[act]);
			if (act === "list") return this.linePrefix("- ");
			if (act === "link") return this.link();
			if (act === "emoji") return this.pop(`<div class="cv-emoji" role="group" aria-label="${e(__("Emoji"))}">${EMOJI.map((m) => `<button type="button" data-emoji="${m}" aria-label="${m}">${m}</button>`).join("")}</div>`);
			if (act === "attach") return this.$c.find('[data-role="file"]').trigger("click");
			if (act === "voice") return this.voice(el);
			if (act === "sign") return this.signature();
			if (act === "macros") return this.macros();
			if (act === "ai") return this.aiMenu();
			if (act === "extras") return this.extras(el);
			if (act === "send") return this.send();
			if (act === "tpl-open") return this.templateOpen();
			if (act === "tpl-cancel") return this.templateClose();
			if (act === "tpl-refresh") return this.templateRefresh();
			if (act === "wa-reconnect") return this.app.openWhatsappSettings();
		}
		insert(text) {
			const t = this.$t[0], s = t.selectionStart, en = t.selectionEnd;
			t.setRangeText(text, s, en, "end");
			this.$t.trigger("focus").trigger("input");
		}
		wrap(a, b, sample) {
			const t = this.$t[0], s = t.selectionStart, en = t.selectionEnd;
			const sel = t.value.slice(s, en) || sample;
			t.setRangeText(a + sel + b, s, en, "select");
			t.setSelectionRange(s + a.length, s + a.length + sel.length);
			this.$t.trigger("focus").trigger("input");
		}
		linePrefix(p) {
			const t = this.$t[0];
			const start = t.value.lastIndexOf("\n", t.selectionStart - 1) + 1;
			t.setRangeText(p, start, start, "end");
			this.$t.trigger("focus").trigger("input");
		}
		link() {
			const t = this.$t[0], s = t.selectionStart, en = t.selectionEnd, sel = t.value.slice(s, en);
			frappe.prompt([{ fieldname: "url", fieldtype: "Data", label: __("Web address"), reqd: 1, description: __("Starts with https://") }],
				(v) => {
					const url = rc.safeUrl(v.url);
					if (!url || !/^https?:/i.test(url)) return this.app.toast(__("Please enter a web address that starts with https://"), "bad");
					t.setRangeText(`[${sel || __("link")}](${url})`, s, en, "end");
					this.$t.trigger("focus").trigger("input");
				}, __("Add a link"), __("Add"));
		}
		signature() {
			frappe.prompt([
				{ fieldname: "text", fieldtype: "Small Text", label: __("Your signature"), default: this.sig.text, description: __("Added at the end of your replies, not notes.") },
				{ fieldname: "on", fieldtype: "Check", label: __("Add it to my replies"), default: this.sig.on ? 1 : 0 },
			], (v) => { this.sig = { text: String(v.text || "").slice(0, 500), on: !!v.on }; rc.pref.set(SIGN_KEY, this.sig); this.app.toast(__("Saved"), "ok"); }, __("My signature"), __("Save"));
		}

		// ---- popovers inside the box ------------------------------------------------------------------------------
		pop(html) { this.$c.find('[data-role="pop"]').html(html).prop("hidden", false); this.popOpen = true; }
		closePop() { if (this.$c) this.$c.find('[data-role="pop"]').prop("hidden", true).empty(); this.popOpen = false; this.list = null; }

		suggestPop() {
			const t = this.$t[0];
			const before = t.value.slice(0, t.selectionStart);
			const sq = this.mode === "reply" ? rc.slashQuery(before) : null;
			const mq = this.mode === "note" ? rc.mentionQuery(before) : null;
			if (sq != null) { clearTimeout(this.tm); this.tm = setTimeout(() => this.cannedList(sq), 150); return; }
			if (mq != null) return this.mentionList(mq);
			if (this.list) this.closePop();
		}
		cannedList(q) {
			rc.api.call("listCanned", { search: q, inbox: this.app.conv && this.app.conv.inbox }).then((d) => {
				const rows = rc.arr(d, "rows", "items", "canned").slice(0, 8);
				this.list = { kind: "canned", rows, sel: 0, q };
				this.renderList();
			}, () => { this.list = { kind: "canned", rows: [], sel: 0, q }; this.renderList(); });
		}
		mentionList(q) {
			const me = frappe.session && frappe.session.user;
			const rows = (this.app.model.agents || []).filter((a) => (a.user || a.name) !== me)
				.filter((a) => !q || String(a.full_name || a.user).toLowerCase().includes(q.toLowerCase())).slice(0, 8)
				.map((a) => ({ user: a.user || a.name, title: a.full_name || a.user }));
			this.list = { kind: "mention", rows, sel: 0, q };
			this.renderList();
		}
		renderList() {
			const l = this.list;
			if (!l) return;
			if (!l.rows.length) return this.pop(`<p class="cv-muted cv-pop-empty">${e(l.kind === "canned" ? __("No quick replies match.") : __("Nobody matches."))}</p>`);
			this.pop(`<ul role="listbox" aria-label="${e(l.kind === "canned" ? __("Quick replies") : __("Teammates"))}">${l.rows.map((r, i) =>
				`<li role="option" aria-selected="${i === l.sel}"><button type="button" class="cv-opt${i === l.sel ? " on" : ""}" data-pick="${i}" tabindex="-1">${
					l.kind === "canned" ? `<b>/${e(r.short_code)}</b> <span>${e(plain(r.title, 50))}</span><small>${e(plain(r.body_text || r.text, 90))}</small>` : `<b>@${e(plain(r.title, 40))}</b>`}</button></li>`).join("")}</ul>`);
		}
		pick(i) {
			const l = this.list;
			if (!l || !l.rows[i]) return;
			const t = this.$t[0], caret = t.selectionStart, before = t.value.slice(0, caret);
			if (l.kind === "canned") {
				const at = before.lastIndexOf("/");
				const text = rc.fillVariables(l.rows[i].body_text || l.rows[i].text || "", this.app.variables());
				t.setRangeText(text, at, caret, "end");
			} else {
				const at = before.lastIndexOf("@");
				const handle = rc.handleOf(l.rows[i].title);
				t.setRangeText(`@${handle} `, at, caret, "end");
				this.mentions.push({ user: l.rows[i].user, handle });
			}
			this.closePop();
			this.$t.trigger("focus").trigger("input");
		}
		keys(ev) {
			if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter") { ev.preventDefault(); return this.send(); }
			if ((ev.ctrlKey || ev.metaKey) && ev.key === "z" && this.undo && this.$t.val() === this.undo.after) {
				ev.preventDefault();
				this.$t.val(this.undo.before).trigger("input");
				this.undo = null;
				return;
			}
			const l = this.list;
			if (l && this.popOpen && l.rows.length) {
				if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
					ev.preventDefault();
					l.sel = (l.sel + (ev.key === "ArrowDown" ? 1 : l.rows.length - 1)) % l.rows.length;
					return this.renderList();
				}
				if (ev.key === "Enter" || ev.key === "Tab") { ev.preventDefault(); return this.pick(l.sel); }
			}
			if (ev.key === "Escape" && this.popOpen) { ev.preventDefault(); ev.stopPropagation(); this.closePop(); }
		}

		// ---- files and voice ------------------------------------------------------------------------------------------
		addFiles(list) {
			for (const f of list) {
				if (this.files.length >= MAX_FILES) return this.error(__("You can add up to {0} files to one message.", [MAX_FILES]));
				if (f.size > MAX_BYTES) { this.error(__("“{0}” is too big. The limit is 10 MB.", [plain(f.name, 40)])); continue; }
				this.files.push({ file: f, state: "ready" });
			}
			this.renderFiles();
		}
		renderFiles() {
			this.$c.find('[data-role="pending"]').html(this.files.map((x, i) => `<li>${icon("clip")}<span>${e(plain(x.file.name, 40))}</span><small>${e(rc.thread.sizeText(x.file.size))}${
				x.state === "up" ? ` · ${e(__("Uploading"))}` : ""}</small><button type="button" data-rm="${i}" aria-label="${e(__("Remove this file"))}">${icon("close")}</button></li>`).join(""));
		}
		upload(entry) {
			const id = this.id, f = entry.file;
			entry.state = "up"; this.renderFiles();
			return rc.api.call("requestUpload", { id, name: f.name, mime: f.type || "application/octet-stream", size: f.size }).then((d) => {
				const put = d && (d.upload_url || d.url);
				const step = put ? fetch(put, { method: "POST", body: f, credentials: "same-origin", headers: { "Content-Type": f.type || "application/octet-stream", "X-Frappe-CSRF-Token": (window.frappe && frappe.csrf_token) || "" } })
					.then((r) => { if (!r.ok) throw new Error("upload"); }) : Promise.resolve();
				return step.then(() => rc.api.call("confirmUpload", { id, upload: d && (d.upload || d.id) }));
			}).then((ref) => { entry.ref = ref; entry.state = "done"; });
		}
		voice(btn) {
			if (this.rec) return this.stopVoice();
			navigator.mediaDevices.getUserMedia({ audio: true }).then((stream) => {
				const chunks = [];
				const rec = new MediaRecorder(stream);
				this.rec = { rec, stream, t0: Date.now() };
				rec.ondataavailable = (ev) => ev.data && ev.data.size && chunks.push(ev.data);
				rec.onstop = () => {
					stream.getTracks().forEach((t) => t.stop());
					const cancelled = this.rec && this.rec.cancel;
					this.rec = null; clearTimeout(this.voiceTimer);
					$(btn).removeClass("rec").attr("aria-label", __("Record a voice note"));
					if (cancelled || !chunks.length) return;
					const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
					this.addFiles([new File([blob], `voice-note-${Date.now()}.webm`, { type: blob.type })]);
				};
				rec.start();
				$(btn).addClass("rec").attr("aria-label", __("Stop recording"));
				this.voiceTimer = setTimeout(() => this.stopVoice(), MAX_VOICE_S * 1000);
				this.app.toast(__("Recording. Press the microphone again to stop."), "ok");
			}, () => this.error(__("The microphone is not available. Please allow it in your browser.")));
		}
		stopVoice(cancel) {
			if (!this.rec) return;
			if (cancel) this.rec.cancel = true;
			try { this.rec.rec.stop(); } catch (err) { /* already stopped */ }
		}

		// ---- send ---------------------------------------------------------------------------------------------------
		error(text) { this.$c.find('[data-role="err"]').text(text || "").prop("hidden", !text); }
		send() {
			if (this.busy) return;
			let text = this.$t.val().trim();
			const note = this.mode === "note";
			if (!text && !this.files.length) return this.error(__("Please write a message first."));
			if (!note && this.sig.on && this.sig.text) text += "\n\n" + this.sig.text;
			this.busy = true; this.error("");
			this.$c.find('[data-c="send"]').prop("disabled", true);
			const id = this.id;
			const finish = () => { this.busy = false; this.$c.find('[data-c="send"]').prop("disabled", false); };
			let p;
			if (note) {
				p = rc.api.call("addNote", { id, text, mentions: rc.liveMentions(text, this.mentions) });
			} else {
				p = Promise.all(this.files.filter((x) => x.state !== "done").map((x) => this.upload(x))).then(() =>
					rc.api.call("sendReply", { id, text, attachments: this.files.map((x) => x.ref), reply_to: null }));
			}
			return p.then(() => {
				finish();
				this.$t.val(""); this.grow(); this.files = []; this.mentions = []; this.remember(); this.renderFiles(); this.closePop();
				this.app.afterSend(note);
			}, (err) => {
				finish(); this.files.forEach((x) => { if (x.state === "up") x.state = "ready"; }); this.renderFiles();
				if (!note && err && /more than 24 hours/i.test(String(err.message || ""))) return this.app.windowClosed(String(err.message));
				this.error(err && err.message ? err.message : __("This message could not be sent."));
			});
		}

		// ---- WhatsApp: the 24-hour window and templates ------------------------------------------------------------------
		// `app.wa` is {window_open, reason, items} from list_whatsapp_templates. While the window is closed a free reply is not
		// allowed: the text box is switched off, the reason is shown and a template can be sent instead. Notes stay open.
		// The company's own WhatsApp number is disconnected or its token expired: nothing can be sent until it is reconnected.
		needsReconnect() {
			const c = this.app.conv || {}, w = this.app.wa || {};
			return !!((c.whatsapp && c.whatsapp.reconnect) || (w.connection && w.connection.reconnect));
		}
		isLocked() { const w = this.app.wa; return this.mode === "reply" && (this.needsReconnect() || !!(w && w.window_open === false)); }
		applyWindow() {
			if (!this.$c) return;
			const locked = this.isLocked(), recon = this.needsReconnect();
			const $w = this.$c.find('[data-role="wa"]');
			this.$c.toggleClass("wa-locked", locked);
			this.$t.prop("disabled", locked);
			this.$c.find('[data-c="send"]').prop("disabled", locked || this.busy);
			if (!locked) { $w.prop("hidden", true).removeAttr("data-kind").empty(); return; }
			const key = recon ? "conn" : "window";
			if ($w.attr("data-kind") === key && ($w.find("[data-wa-form]").length || recon)) return;
			const w = this.app.wa || {};
			const closed = w.window_open === false ? `<p class="cv-wa-why" role="status">${icon("alert")}<span>${e((w.reason ? __(plain(w.reason, 200)) : "") || __("More than 24 hours have passed since the customer last wrote. A free reply is not allowed on WhatsApp now."))}</span></p>` : "";
			$w.attr("data-kind", key).prop("hidden", false).html(recon
				? `<p class="cv-wa-why" role="alert">${icon("alert")}<span>${e(__("WhatsApp is disconnected. Reconnect it to send messages."))}</span></p>${closed}
					<button type="button" class="cv-btn cv-btn-primary" data-c="wa-reconnect">${e(__("Reconnect WhatsApp"))}</button>`
				: `${closed}<button type="button" class="cv-btn cv-btn-primary" data-c="tpl-open" aria-expanded="false">${icon("send")}${e(__("Send a template"))}</button>`);
		}
		templateRefresh() {
			if (this.busy) return;
			this.busy = true;
			return rc.api.call("refreshWhatsappTemplates", { id: this.id }).then(() => { this.busy = false; return this.app.loadWhatsapp(); }).then(() => {
				this.$c.find('[data-role="wa"]').removeAttr("data-kind").empty(); this.applyWindow(); this.app.toast(__("Templates refreshed"), "ok");
			}, (err) => { this.busy = false; this.error(err && err.message ? err.message : __("Something went wrong. Please try again.")); });
		}
		templateClose() {
			this.tpl = null;
			const $w = this.$c.find('[data-role="wa"]');
			$w.find("[data-wa-form]").remove(); $w.find('[data-c="tpl-open"]').attr("aria-expanded", "false").trigger("focus");
		}
		templateParams(t) {
			if (Array.isArray(t.params)) return t.params.length;
			const n = Number(t.params);
			if (n >= 0 && isFinite(n) && t.params !== undefined && t.params !== null && t.params !== "") return Math.min(n, 10);
			const found = String(t.body || "").match(/\{\{\s*\d+\s*\}\}/g);
			return Math.min(found ? new Set(found).size : 0, 10);
		}
		templateOpen() {
			const items = (this.app.wa && this.app.wa.items) || [];
			const $w = this.$c.find('[data-role="wa"]');
			if (!items.length) { this.error(__("No templates are ready yet. Ask your manager to add one.")); return; }
			this.tpl = { items, i: 0 };
			$w.find('[data-c="tpl-open"]').attr("aria-expanded", "true");
			$w.find("[data-wa-form]").remove();
			$w.append(`<form class="cv-wa-form" data-wa-form><fieldset><legend>${e(__("Choose a template"))} <button type="button" class="cv-linkbtn" data-c="tpl-refresh">${e(__("Refresh"))}</button></legend>
				${items.map((t, i) => `<label class="cv-wa-opt"><input type="radio" name="tpl" value="${i}"${i === 0 ? " checked" : ""}> <span><b>${e(plain(t.name, 60))}</b> <small>${e(plain(t.language || "", 12))}</small></span></label>`).join("")}</fieldset>
				<div data-role="wa-fields"></div>
				<p class="cv-wa-prev" data-role="wa-prev" aria-live="polite"></p>
				<div class="cv-form-actions"><button type="button" class="cv-btn" data-c="tpl-cancel">${e(__("Cancel"))}</button>
				<button type="submit" class="cv-btn cv-btn-primary">${icon("send")}${e(__("Send"))}</button></div></form>`);
			this.templateShow(0);
			$w.find('input[name="tpl"]').first().trigger("focus");
		}
		templateShow(i) {
			const t = this.tpl.items[i]; if (!t) return;
			this.tpl.i = i;
			const n = this.templateParams(t), $w = this.$c.find('[data-role="wa"]');
			$w.find('[data-role="wa-fields"]').html(Array.from({ length: n }, (_, k) =>
				`<label class="cv-field"><span>${e(__("Value {0}", [k + 1]))}</span><input type="text" class="form-control" data-wa-p="${k}" maxlength="200" autocomplete="off"></label>`).join(""));
			this.templatePreview();
		}
		templatePreview() {
			const t = this.tpl && this.tpl.items[this.tpl.i]; if (!t) return;
			const vals = this.$c.find("[data-wa-p]").toArray().map((x) => x.value);
			const base = t.body || t.preview || "";
			const text = String(base).replace(/\{\{\s*(\d+)\s*\}\}/g, (m, d) => (vals[Number(d) - 1] || m));
			this.$c.find('[data-role="wa-prev"]').text(text);
		}
		templateSend(form) {
			if (this.busy || !this.tpl) return;
			const t = this.tpl.items[this.tpl.i];
			const vals = this.$c.find("[data-wa-p]").toArray().map((x) => String(x.value).trim());
			if (vals.some((v) => !v)) return this.error(__("Please fill in every value."));
			this.busy = true; this.error("");
			const id = this.id;
			return rc.api.call("sendWhatsappTemplate", { id, template: t.name, params: JSON.stringify(vals) }).then(() => {
				this.busy = false; this.tpl = null; this.$c.find('[data-role="wa"] [data-wa-form]').remove();
				this.app.toast(__("Template sent"), "ok"); this.app.afterSend(false); this.app.loadWhatsapp();
			}, (err) => { this.busy = false; this.error(err && err.message ? err.message : __("This message could not be sent.")); });
		}

		// ---- macros and the AI helper --------------------------------------------------------------------------------
		macros() {
			rc.api.call("listMacros", {}).then((d) => {
				const rows = rc.arr(d, "rows", "items", "macros");
				this.pop(rows.length ? `<ul class="cv-menu" role="menu">${rows.map((m) => `<li role="none"><button type="button" role="menuitem" data-macro="${e(m.name)}">${icon("list")}${e(plain(m.title, 50))}</button></li>`).join("")}</ul>`
					: `<p class="cv-muted cv-pop-empty">${e(__("No macros yet. A manager can add them in the settings."))}</p>`);
			}, (err) => this.error(err.message));
		}
		macro(name) {
			this.closePop();
			rc.api.call("runMacro", { id: this.id, macro: name }).then(() => { this.app.toast(__("Done"), "ok"); this.app.afterAction(); }, (err) => this.error(err.message));
		}
		aiMenu() {
			this.pop(`<ul class="cv-menu" role="menu">
				<li role="none"><button type="button" role="menuitem" data-ai="suggest">${icon("sparkle")}${e(__("Suggest a reply"))}</button></li>
				<li role="none"><button type="button" role="menuitem" data-ai="summarize">${icon("note")}${e(__("Summarise this conversation"))}</button></li>
				${TONES().map((t) => `<li role="none"><button type="button" role="menuitem" data-tone="${t[0]}">${icon("edit")}${e(t[1])}</button></li>`).join("")}
				<li role="none"><button type="button" role="menuitem" data-ai="translate-bn">${icon("ch-web")}${e(__("Translate my text to Bangla"))}</button></li>
				<li role="none"><button type="button" role="menuitem" data-ai="translate-en">${icon("ch-web")}${e(__("Translate my text to English"))}</button></li></ul>`);
		}
		ai(kind, tone) {
			this.closePop();
			const id = this.id, text = this.$t.val();
			const needText = kind === "rewrite" || String(kind).startsWith("translate");
			if (needText && !text.trim()) return this.error(__("Write something first, then use the AI help on it."));
			this.app.toast(__("Thinking..."), "ok");
			let p;
			if (kind === "suggest") p = rc.api.call("aiSuggest", { conversation: id, instruction: null });
			else if (kind === "summarize") p = rc.api.call("aiSummarize", { conversation: id });
			else if (kind === "rewrite") p = rc.api.call("aiRewrite", { id, text, tone });
			else p = rc.api.call("aiTranslate", { id, text, to: kind === "translate-bn" ? "bn" : "en" });
			p.then((d) => {
				const out = typeof d === "string" ? { text: d } : (d || {});
				if (kind === "suggest") return document.dispatchEvent(new CustomEvent("conv:copilot:suggest", { detail: { conversation: id, text: out.text || "", citations: out.citations || [] } }));
				if (kind === "summarize") return this.showSuggestion({ conversation: id, text: out.text || out.summary || "", citations: [], kind: "summary" });
				if (!out.text) return;
				this.undo = { before: text, after: String(out.text) };
				this.$t.val(String(out.text)).trigger("input").trigger("focus");
				this.app.toast(__("Changed. Press Ctrl + Z to undo."), "ok");
			}, (err) => this.error(err && !err.network && !err.soon && err.message ? err.message : __("AI help is not available right now. You can keep writing yourself.")));
		}
		showSuggestion(d) {
			const $s = this.$c && this.$c.find('[data-role="suggest"]');
			if (!$s || !$s.length) return;
			this.sg = d;
			const cites = rc.arr(d.citations).slice(0, 5).map((c) => {
				const href = rc.thread.safePath(c.url) || rc.safeUrl(c.url);
				return href ? `<a href="${e(href)}" target="_blank" rel="noopener noreferrer nofollow">${e(plain(c.title, 50))}</a>` : `<span>${e(plain(c.title, 50))}</span>`;
			}).join(", ");
			$s.html(`<div class="cv-sg-h">${icon("sparkle")}<b>${e(d.kind === "summary" ? __("Summary") : __("Suggested reply"))}</b><span class="cv-muted">${e(__("Written by AI. Check it before you use it."))}</span></div>
				<div class="cv-sg-t">${rc.formatText(d.text)}</div>${cites ? `<div class="cv-sources"><span>${e(__("Sources"))}:</span> ${cites}</div>` : ""}
				<div class="cv-sg-a">${d.kind === "summary"
					? `<button type="button" class="cv-btn" data-sg="note">${e(__("Add as a private note"))}</button>`
					: `<button type="button" class="cv-btn cv-btn-primary" data-sg="use">${e(__("Use this reply"))}</button>`}
				<button type="button" class="cv-btn" data-sg="dismiss">${e(__("Dismiss"))}</button></div>`).prop("hidden", false);
		}
		suggestion(act) {
			const d = this.sg, $s = this.$c.find('[data-role="suggest"]');
			if (act === "dismiss" || !d) { $s.prop("hidden", true).empty(); return; }
			if (act === "use") {
				this.setMode("reply");
				this.$t.val(d.text).trigger("input").trigger("focus");
				document.dispatchEvent(new CustomEvent("conv:copilot:use", { detail: { conversation: this.id, text: d.text } }));
			} else if (act === "note") {
				this.setMode("note");
				this.$t.val(d.text).trigger("input").trigger("focus");
			}
			$s.prop("hidden", true).empty();
		}
	}

	rc.Composer = Composer;
	rc.composer_constants = { MAX_FILES, MAX_BYTES, EMOJI };
	if (typeof module === "object" && module.exports) module.exports = Composer;
})();
