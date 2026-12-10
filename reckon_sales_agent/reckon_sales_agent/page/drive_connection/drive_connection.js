// Google Drive connection: where your pictures and videos are saved. They stay in your own Google Drive.
// Wrapped in a closure: Desk evaluates page scripts in the global scope.
(() => {
	frappe.pages["drive-connection"].on_page_load = function (wrapper) {
		const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Google Drive"), single_column: true });
		page.add_inner_button(__("Media Studio"), () => frappe.set_route("media-studio"));
		// RSA-805 (Canva): load the Canva helper and its styles before the first draw, so the Canva card can be mounted.
		frappe.require(["/assets/reckon_sales_agent/js/rsa_canva.js", "/assets/reckon_sales_agent/css/rsa_canva.css"], () => {
			wrapper.drive = new DriveConnection(page);
			wrapper.drive.load();
		});
	};
	frappe.pages["drive-connection"].on_page_show = (wrapper) => wrapper.drive && wrapper.drive.load();

	const API = "reckon_sales_agent.api_v1_drive.";
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const MANAGERS = ["Reckon Sales Agent Admin", "Reckon Sales Agent Manager", "Reckon Vendor Superuser", "System Manager"];
	const canManage = () => frappe.session.user === "Administrator" || MANAGERS.some((r) => frappe.user.has_role(r));

	class DriveConnection {
		constructor(page) {
			this.page = page;
			this.$root = $('<div class="rsa-drive"></div>').appendTo(page.main);
			this.$root.on("click", "[data-act]", (ev) => this[ev.currentTarget.dataset.act]());
		}

		// Google sends the person back with ?drive=connected or ?drive_error=<plain words>. Show it once, then tidy the address.
		handleReturn() {
			const params = new URLSearchParams(window.location.search);
			const ok = params.get("drive");
			const err = params.get("drive_error");
			if (!ok && !err) return;
			if (ok === "connected") frappe.show_alert({ message: __("Google Drive is connected."), indicator: "green" });
			if (err) frappe.msgprint({ title: __("Google Drive was not connected"), message: e(err.slice(0, 200)), indicator: "red" });
			params.delete("drive");
			params.delete("drive_error");
			const rest = params.toString();
			window.history.replaceState(null, "", window.location.pathname + (rest ? "?" + rest : ""));
		}

		load() {
			this.handleReturn();
			return frappe.call({ method: API + "connection_status", type: "GET" }).then((r) => r.message).then((s) => {
				this.s = s;
				this.render();
			});
		}

		render() {
			const s = this.s || {};
			const manage = canManage();
			const connected = s.state === "connected";
			let body = "";
			if (connected) {
				body = `
					<div class="rsa-drive-row"><span class="rsa-drive-dot ok"></span><b>${e(__("Connected"))}</b></div>
					<div class="rsa-drive-muted">${e(__("Google account"))}: ${e(s.account || "")}</div>
					<div class="rsa-drive-muted">${e(__("Saving to the folder"))}: ${s.root_selected ? e(s.root_folder_name) : e(__("Not chosen yet"))}</div>`;
				if (!s.root_selected && manage) {
					body += `
						<div class="rsa-drive-box">
							<p>${e(__("Choose where your pictures are saved."))}</p>
							<button class="btn btn-primary" data-act="newFolder">${e(__("Use a new Reckon Sales Agent folder"))}</button>
							<p class="rsa-drive-muted">${e(__("We can only see folders we create, so this makes a new folder in your Google Drive. Picking one of your existing folders is coming later."))}</p>
							<!-- Google Picker hook: when the Picker is added, show a second button here that passes the chosen folder
							     id to select_root_folder. drive.file access cannot browse existing folders on its own. -->
						</div>`;
				}
				if (manage) body += `<div class="rsa-drive-actions"><button class="btn btn-default" data-act="disconnect">${e(__("Disconnect Google Drive"))}</button></div>`;
			} else {
				const word = s.needs_reconnect ? __("Reconnect Google Drive") : __("Connect Google Drive");
				body = `
					<div class="rsa-drive-row"><span class="rsa-drive-dot bad"></span><b>${e(s.message || __("Google Drive is not connected yet."))}</b></div>
					<p class="rsa-drive-muted">${e(__("Your pictures and videos are saved in your own Google Drive. We only reach the files and folders we create."))}</p>
					${manage ? `<div class="rsa-drive-actions"><button class="btn btn-primary" data-act="connect">${e(word)}</button></div>`
						: `<p class="rsa-drive-muted">${e(__("Ask a Sales Agent admin or manager to connect it."))}</p>`}`;
			}
			this.$root.html(`<div class="rsa-drive-sec"><h3>${e(__("Where your media is saved"))}</h3>${body}</div>`);
			if (window.rsa_canva) window.rsa_canva.mountCard($('<div class="rsa-canva-host"></div>').appendTo(this.$root)); // RSA-805: Canva card
		}

		connect() {
			frappe.xcall(API + "start_oauth", {}).then((r) => {
				if (r && r.url && /^https:\/\//.test(r.url)) window.location.href = r.url;
			});
		}

		newFolder() {
			frappe.xcall(API + "select_root_folder", {}).then((s) => {
				this.s = s;
				this.render();
				frappe.show_alert({ message: __("Your folder is ready."), indicator: "green" });
			});
		}

		disconnect() {
			frappe.confirm(
				__("Disconnect Google Drive? Your files stay in Drive, but no new pictures can be saved until you connect again."),
				() => frappe.xcall(API + "disconnect", {}).then((s) => { this.s = s; this.render(); })
			);
		}
	}
})();
