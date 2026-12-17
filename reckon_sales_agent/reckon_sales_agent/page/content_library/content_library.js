// Content Library: approved pictures and videos, saved captions, templates and hashtag sets. Search, reuse, copy.
// The ?v= number changes with every release so a browser never keeps an old copy.
(() => {
	const V = "?v=20261217f";
	const B = "/assets/reckon_sales_agent/";
	frappe.pages["content-library"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Content Library"), single_column: true });
		frappe.require([B + "js/content/content_rules.js" + V + ".js", B + "js/content/content_core.js" + V + ".js", B + "js/content/content_cal.js" + V + ".js", B + "js/content/content_views.js" + V + ".js", B + "css/content.css" + V + ".css"], () => {
			window.rsa_content.addNav(page, "content-library");
			wrapper.screen = new Library(page);
			wrapper.screen.load();
		});
	};
	// The tab title follows the page on every visit, not only the first one.
	frappe.pages["content-library"].on_page_show = (wrapper) => { if (!wrapper.screen) return; wrapper.screen.page.set_title(__("Content Library")); wrapper.screen.load(); };

	const C = () => window.rsa_content;
	const R = () => window.rsa_content_rules;
	const Vw = () => window.rsa_content_views;
	const e = (v) => C().e(v);
	const rows = (r) => (Array.isArray(r) ? r : (r && (r.items || r.rows || r.ideas)) || []);

	const KINDS = [["", __("Everything")], ["image", __("Pictures")], ["video", __("Videos")], ["carousel", __("Slides")], ["caption", __("Captions")], ["template", __("Templates")], ["hashtag_set", __("Hashtags")]];

	class Library {
		constructor(page) {
			this.page = page; this.kind = ""; this.q = ""; this.pageNo = 1; this.rows = [];
			this.$root = $('<div class="rsa-ct"></div>').appendTo(page.main);
			const $r = this.$root;
			$r.on("change", "[data-f=kind]", (ev) => { this.kind = ev.currentTarget.value; this.pageNo = 1; this.load(); });
			$r.on("keydown", "[data-f=q]", (ev) => { if (ev.key === "Enter") { this.q = ev.currentTarget.value; this.pageNo = 1; this.load(); } });
			$r.on("click", "[data-search]", () => { this.q = $r.find("[data-f=q]").val(); this.pageNo = 1; this.load(); });
			$r.on("click", "[data-more]", () => { this.pageNo += 1; this.load(true); });
			$r.on("click", "[data-retry]", () => this.load());
			$r.on("click", "[data-go]", (ev) => frappe.set_route(ev.currentTarget.dataset.go));
			$r.on("click", "[data-act]", (ev) => this.act(ev.currentTarget.dataset.act, this.rows[Number($(ev.currentTarget).closest("[data-i]").data("i"))]));
		}

		load(more) {
			if (!more) this.$root.html(this.bar() + C().loading());
			return C().api("library", { kind: this.kind, q: this.q, page: this.pageNo }).then((r) => {
				// A picture or video comes as {kind: "media", media: {asset, revision, asset_type}}; the cards and "Use" read it flat.
				const got = rows(r).map((x) => (x && x.media ? Object.assign({}, x, { asset: x.media.asset, revision: x.media.revision, mediaType: x.media.asset_type }) : x));
				this.rows = more ? this.rows.concat(got) : got;
				this.hasMore = !!(r && (r.has_more || r.more));
				this.draw();
			}).catch((err) => {
				if (more) { this.pageNo -= 1; C().toast(C().plainError(err), "orange"); return; } // keep what is on screen
				this.$root.html(this.bar() + C().failure(err));
			});
		}

		bar() {
			return `<div class="rsa-ct-bar"><h3 class="grow rsa-ct-h0" data-focus tabindex="-1">${e(__("Your content library"))}</h3>
				<select class="form-control input-sm" data-f="kind" aria-label="${e(__("What to show"))}">${KINDS.map(([v, l]) => `<option value="${e(v)}" ${v === this.kind ? "selected" : ""}>${e(l)}</option>`).join("")}</select>
				<input class="form-control input-sm" data-f="q" value="${e(this.q)}" placeholder="${e(__("Search"))}" aria-label="${e(__("Search"))}">
				<button class="btn btn-default btn-sm" data-search="1">${e(__("Search"))}</button></div>
				<p class="rsa-ct-muted">${e(__("Only approved pictures and videos are listed. They stay in your own Google Drive."))}</p>`;
		}

		draw() {
			this.$root.html(this.bar() + (this.rows.length
				? `<div class="rsa-ct-grid">${this.rows.map((r, i) => `<div data-i="${i}">${Vw().libraryCard(r)}</div>`).join("")}</div>${this.hasMore ? `<div class="rsa-ct-bar"><button class="btn btn-default btn-sm" data-more="1">${e(__("Show more"))}</button></div>` : ""}`
				: C().empty(this.q || this.kind ? __("Nothing matches. Try another word or choose Everything.") : __("Your library is empty. Make a picture in Media Studio, or save a caption from a post."), __("Open Media Studio"), 'data-go="media-studio"')));
		}

		// Use: start a post with this in it. Copy: put the words on the clipboard.
		act(a, r) {
			if (!r) return;
			if (a === "delete") {
				frappe.confirm(__("Delete “{0}” from your library? This cannot be undone.", [`<span class="rsa-ct-wrap">${e(r.title)}</span>`]), () => {
					C().api("delete_library_entry", { kind: r.kind === "hashtag_set" ? "hashtag_set" : "template", id: r.id }).then(() => { C().toast(__("Deleted.")); this.load(); }).catch(() => {});
				});
				return;
			}
			if (a === "copy") {
				const text = r.text || (r.tags || []).join(" ");
				if (navigator.clipboard) navigator.clipboard.writeText(text).then(() => C().toast(__("Copied.")), () => C().toast(__("Could not copy. Select the text and copy it by hand."), "orange"));
				return;
			}
			C().go("content-studio", { asset: r.asset || "", revision: r.revision || 1, kind: r.mediaType || r.kind, text: r.text || "", tags: (r.tags || []).join(" "), channel: r.channel || "" });
		}
	}
})();
