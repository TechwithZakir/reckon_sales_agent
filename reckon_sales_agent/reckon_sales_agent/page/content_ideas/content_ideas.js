// Content Ideas: an idea board. Ask for ideas, save the good ones, dismiss the rest, turn one into a post.
// The ?v= number changes with every release so a browser never keeps an old copy.
(() => {
	const V = "?v=20261215a";
	const B = "/assets/reckon_sales_agent/";
	frappe.pages["content-ideas"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Content Ideas"), single_column: true });
		frappe.require([B + "js/content/content_rules.js" + V + ".js", B + "js/content/content_core.js" + V + ".js", B + "js/content/content_cal.js" + V + ".js", B + "js/content/content_views.js" + V + ".js", B + "css/content.css" + V + ".css"], () => {
			window.rsa_content.addNav(page, "content-ideas");
			wrapper.screen = new Ideas(page);
			wrapper.screen.load();
		});
	};
	frappe.pages["content-ideas"].on_page_show = (wrapper) => wrapper.screen && wrapper.screen.load();

	const C = () => window.rsa_content;
	const R = () => window.rsa_content_rules;
	const Vw = () => window.rsa_content_views;
	const e = (v) => C().e(v);
	const rows = (r) => (Array.isArray(r) ? r : (r && (r.items || r.rows || r.ideas)) || []);

	const TABS = [["New", __("New")], ["Saved", __("Saved")], ["Used", __("Used")], ["Dismissed", __("Not now")]];

	class Ideas {
		constructor(page) {
			this.page = page; this.tab = "New"; this.list = []; this.aiOff = false;
			this.$root = $('<div class="rsa-ct"></div>').appendTo(page.main);
			const $r = this.$root;
			$r.on("click", "[data-tab]", (ev) => { this.tab = ev.currentTarget.dataset.tab; this.load(); });
			$r.on("click", "[data-ask]", () => this.ask());
			$r.on("click", "[data-own]", () => this.own());
			$r.on("click", "[data-retry]", () => this.load());
			$r.on("click", "[data-act]", (ev) => this.act(ev.currentTarget.dataset.act, $(ev.currentTarget).closest("[data-idea]").data("idea")));
		}

		load() {
			this.$root.html(this.top() + C().loading());
			return C().api("list_ideas", { status: this.tab }).then((r) => { this.list = rows(r); this.draw(); }).catch((err) => this.$root.html(this.top() + C().failure(err)));
		}

		top() {
			return `<div class="rsa-ct-bar"><h3 class="grow" style="margin:0" data-focus tabindex="-1">${e(__("Ideas for your posts"))}</h3>
				<button class="btn btn-default btn-sm" data-own="1">${e(__("Add my own idea"))}</button>
				<button class="btn btn-primary btn-sm" data-ask="1" ${this.aiOff ? "disabled" : ""}>${e(__("Give me new ideas"))}</button></div>
				${this.aiOff ? C().aiLimitHtml() : ""}
				<div class="rsa-ct-tabs" role="tablist">${TABS.map(([k, l]) => `<button class="rsa-ct-tab ${k === this.tab ? "on" : ""}" role="tab" aria-selected="${k === this.tab}" data-tab="${e(k)}">${e(l)}</button>`).join("")}</div>`;
		}

		draw() {
			this.$root.html(this.top() + (this.list.length ? this.list.map(Vw().idea).join("")
				: C().empty(this.tab === "New" ? __("No new ideas. Ask for some, and they appear here.") : __("Nothing here yet."), this.tab === "New" && !this.aiOff ? __("Give me new ideas") : "", 'data-ask="1"')));
		}

		// An idea written by a person. It needs no AI.
		own() {
			const d = new frappe.ui.Dialog({
				title: __("Add your own idea"),
				fields: [
					{ fieldtype: "Data", fieldname: "title", label: __("The idea in a few words"), reqd: 1 },
					{ fieldtype: "Small Text", fieldname: "angle", label: __("More detail (optional)") },
				],
				primary_action_label: __("Save idea"),
				primary_action: (v) => {
					d.hide();
					C().api("create_idea", { title: v.title, angle: v.angle || "" }).then(() => { C().toast(__("Idea saved. You will find it under Saved.")); this.tab = "Saved"; this.load(); }).catch(() => {});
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
						.catch((err) => { d.hide(); if (C().isAiLimit(err)) { this.aiOff = true; this.load(); } else this.$root.prepend(C().failure(err)); });
				},
			});
			d.show();
		}

		act(a, name) {
			if (!name) return;
			if (a === "make") return C().go("content-studio", { idea: name });
			const status = a === "save" ? "Saved" : "Dismissed";
			return C().api("update_idea", { idea: name, status }).then(() => { C().toast(a === "save" ? __("Saved for later.") : __("Okay. We will not show it again.")); this.load(); }).catch(() => this.load());
		}
	}
})();
