// Content Ideas: an idea board. Ask for ideas, save the good ones, dismiss the rest, turn one into a post.
// The ?v= number changes with every release so a browser never keeps an old copy.
(() => {
	const V = "?v=20261217f";
	const B = "/assets/reckon_sales_agent/";
	frappe.pages["content-ideas"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Content Ideas"), single_column: true });
		frappe.require([B + "js/content/content_rules.js" + V + ".js", B + "js/content/content_core.js" + V + ".js", B + "js/content/content_cal.js" + V + ".js", B + "js/content/content_views.js" + V + ".js", B + "css/content.css" + V + ".css"], () => {
			window.rsa_content.addNav(page, "content-ideas");
			wrapper.screen = new Ideas(page);
			wrapper.screen.load();
		});
	};
	// The tab title follows the page on every visit, not only the first one.
	frappe.pages["content-ideas"].on_page_show = (wrapper) => { if (!wrapper.screen) return; wrapper.screen.page.set_title(__("Content Ideas")); wrapper.screen.load(); };

	const C = () => window.rsa_content;
	const R = () => window.rsa_content_rules;
	const Vw = () => window.rsa_content_views;
	const e = (v) => C().e(v);
	const rows = (r) => (Array.isArray(r) ? r : (r && (r.items || r.rows || r.ideas)) || []);

	const TABS = [["New", __("New")], ["Saved", __("Saved")], ["Used", __("Used")], ["Dismissed", __("Not now")]];

	class Ideas {
		constructor(page) {
			this.page = page; this.tab = "New"; this.list = []; this.aiOff = false; this.busy = false; this.pageNo = 1; this.hasMore = false;
			this.$root = $('<div class="rsa-ct"></div>').appendTo(page.main);
			const $r = this.$root;
			$r.on("click", "[data-tab]", (ev) => { this.tab = ev.currentTarget.dataset.tab; this.pageNo = 1; this.load(); });
			$r.on("click", "[data-more]", () => { this.pageNo += 1; this.load(true); });
			$r.on("click", "[data-ask]", () => this.ask());
			$r.on("click", "[data-own]", () => this.own());
			$r.on("click", "[data-retry]", () => this.load());
			$r.on("click", "[data-act]", (ev) => this.act(ev.currentTarget.dataset.act, $(ev.currentTarget).closest("[data-idea]").data("idea")));
		}

		load(more) {
			if (!more) this.$root.html(this.top() + C().loading());
			return C().api("list_ideas", { status: this.tab, page: this.pageNo }).then((r) => {
				this.list = more ? this.list.concat(rows(r)) : rows(r);
				this.hasMore = !!(r && r.has_more);
				this.draw();
			}).catch((err) => { if (more) this.pageNo -= 1; this.$root.html(this.top() + C().failure(err)); });
		}

		top() {
			return `<div class="rsa-ct-bar"><h3 class="grow rsa-ct-h0" data-focus tabindex="-1">${e(__("Ideas for your posts"))}</h3>
				<button class="btn btn-default btn-sm" data-own="1">${e(__("Add my own idea"))}</button>
				<button class="btn btn-primary btn-sm" data-ask="1" ${this.aiOff ? "disabled" : ""}>${e(__("Give me new ideas"))}</button></div>
				${this.aiOff ? C().aiLimitHtml() : ""}
				<div class="rsa-ct-tabs" role="tablist">${TABS.map(([k, l]) => `<button class="rsa-ct-tab ${k === this.tab ? "on" : ""}" role="tab" aria-selected="${k === this.tab}" data-tab="${e(k)}">${e(l)}</button>`).join("")}</div>`;
		}

		draw() {
			const empty = {
				New: __("No new ideas. Ask for some, and they appear here."),
				Saved: __("Nothing saved yet. Press “Save for later” on an idea you want to keep."),
				Used: __("Ideas you turned into a post show here."),
				Dismissed: __("Ideas you said “Not now” to show here, in case you change your mind."),
			}[this.tab] || __("Nothing here yet.");
			this.$root.html(this.top() + (this.list.length ? this.list.map(Vw().idea).join("") + (this.hasMore ? `<div class="rsa-ct-bar"><button class="btn btn-default btn-sm" data-more="1">${e(__("Show more"))}</button></div>` : "")
				: C().empty(empty, this.tab === "New" && !this.aiOff ? __("Give me new ideas") : "", 'data-ask="1"')));
		}

		// An idea written by a person. It needs no AI.
		own() {
			const d = new frappe.ui.Dialog({
				title: __("Add your own idea"),
				fields: [
					{ fieldtype: "Data", fieldname: "title", label: __("The idea in a few words") },
					{ fieldtype: "Small Text", fieldname: "angle", label: __("More detail (optional)") },
				],
				primary_action_label: __("Save idea"),
				primary_action: (v) => {
					if (!C().needText(d, "title", v.title, __("Give your idea a few words."))) return;
					d.disable_primary_action();
					d.hide();
					C().api("create_idea", { title: String(v.title).trim(), angle: v.angle || "" }).then(() => { C().toast(__("Idea saved. You will find it under Saved.")); this.tab = "Saved"; this.load(); }).catch(() => {});
				},
			});
			d.show();
		}

		ask() {
			const d = new frappe.ui.Dialog({
				title: __("What do you want ideas for?"),
				fields: [
					{ fieldtype: "Small Text", fieldname: "brief", label: __("A few words about what you want to promote (optional)") },
					{ fieldtype: "Select", fieldname: "count", label: __("How many"), options: "5\n10\n15", default: "5" },
				],
				primary_action_label: __("Find ideas"),
				primary_action: (v) => {
					d.disable_primary_action();
					C().api("generate_ideas", { brief: v.brief || "", count: Number(v.count) || 5 }).then(() => { d.hide(); this.tab = "New"; this.load(); })
						.catch((err) => { d.hide(); if (C().isAiLimit(err)) { this.aiOff = true; this.load(); } else this.$root.prepend(C().failure(err, "data-retry")); });
				},
			});
			d.show();
		}

		// Moving an idea between New, Saved and Not now. One click at a time; the list is read again afterwards so it is always true.
		act(a, name) {
			const $c = this.$root.find(`[data-idea="${CSS.escape(name || "")}"]`);
			if (!name) return Promise.resolve();
			if (a === "make") return C().go("content-studio", { idea: name });
			if (a === "open") return frappe.set_route("content-studio", $c.data("item"));
			if (this.busy) return Promise.resolve();
			const status = { save: "Saved", new: "New", dismiss: "Dismissed" }[a];
			if (!status) return Promise.resolve();
			this.busy = true;
			$c.find("button").prop("disabled", true);
			return C().api("update_idea", { idea: name, status }).then(() => {
				C().toast({ save: __("Saved for later."), new: __("Moved back to new ideas."), dismiss: __("Okay. You can bring it back from “Not now”.") }[a]);
			}).catch(() => {}).then(() => { this.busy = false; this.pageNo = 1; return this.load(); });
		}
	}
})();
