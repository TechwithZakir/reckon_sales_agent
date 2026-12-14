/* Google folder chooser for the Google Drive page.
 *
 * Opens Google's own folder chooser so a person can pick the folder their pictures and videos are saved in. The chooser
 * is Google's page: we never see the contents of the person's Drive, only the one folder they pick. The three values it
 * needs (a browser key limited to this site, a sign-in client number and a project number) are public by design and come
 * from the server (get_picker_config); no secret is ever sent to the browser. The short-lived permission Google hands the
 * browser stays in this closure, is used once for the chooser, and is never sent to our server or stored.
 */
(function () {
	"use strict";
	if (!window.frappe) return;

	const SCRIPTS = ["https://apis.google.com/js/api.js", "https://accounts.google.com/gsi/client"];
	const SCOPE = "https://www.googleapis.com/auth/drive.file";
	const FOLDER = "application/vnd.google-apps.folder";
	const loaded = {};

	function loadScript(src) {
		if (!loaded[src]) {
			loaded[src] = new Promise((resolve, reject) => {
				const s = document.createElement("script");
				s.src = src;
				s.async = true;
				s.referrerPolicy = "no-referrer";
				s.onload = resolve;
				s.onerror = () => reject(new Error("load"));
				document.head.appendChild(s);
			});
		}
		return loaded[src];
	}

	function permission(cfg) {
		return new Promise((resolve, reject) => {
			const client = window.google.accounts.oauth2.initTokenClient({
				client_id: cfg.client_id,
				scope: SCOPE,
				callback: (resp) => (resp && resp.access_token ? resolve(resp.access_token) : reject(new Error("denied"))),
				error_callback: () => reject(new Error("denied")),
			});
			client.requestAccessToken({ prompt: "" });
		});
	}

	// Resolves with the chosen folder's id, or null when the person closes the chooser.
	async function pickFolder(cfg) {
		await Promise.all(SCRIPTS.map(loadScript));
		await new Promise((resolve) => window.gapi.load("picker", resolve));
		const grant = await permission(cfg);
		return new Promise((resolve) => {
			const g = window.google.picker;
			const view = new g.DocsView(g.ViewId.FOLDERS).setSelectFolderEnabled(true).setIncludeFolders(true).setMimeTypes(FOLDER);
			new g.PickerBuilder()
				.addView(view)
				.setOAuthToken(grant)
				.setDeveloperKey(cfg.picker_key)
				.setAppId(cfg.app_id)
				.setLocale(frappe.boot && frappe.boot.lang === "bn" ? "bn" : "en")
				.setCallback((data) => {
					if (data.action === g.Action.PICKED && data.docs && data.docs[0]) resolve(data.docs[0].id);
					else if (data.action === g.Action.CANCEL) resolve(null);
				})
				.build()
				.setVisible(true);
		});
	}

	window.rsa_picker = { pickFolder };
})();
