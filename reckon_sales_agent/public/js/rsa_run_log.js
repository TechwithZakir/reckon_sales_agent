/* The run log: what a picture, carousel or video job did, used and cost, step by step, in plain words.
 *
 * Shown in Media Studio (the job list) and on the Media Generation Job, Video Generation Job and Media Asset forms.
 * Everything comes from the server, which only answers for the signed-in person's own business. Every piece of text is
 * escaped: the log holds words from outside (the person's brief, a service's reason) and is treated as untrusted data.
 */
(function () {
	"use strict";
	if (!window.frappe || window.rsa_run_log) return;     // loaded once, however many forms ask for it
	if (frappe.require) {
		frappe.require("/assets/reckon_sales_agent/css/rsa_run_log.css");
		frappe.require("/assets/reckon_sales_agent/js/rsa_player.js");   // the same forms also play what was made
	}
	// The player loads a moment after this file, so a form's first refresh may come before it: wait for it, then mount.
	function withPlayer(fn, tries) {
		if (window.rsa_player) return fn(window.rsa_player);
		if ((tries || 0) < 50) setTimeout(() => withPlayer(fn, (tries || 0) + 1), 100);
	}

	const API = "reckon_sales_agent.api_v1_media.";
	const METHOD = API + "get_run_log";
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const num = (n) => Number(n || 0).toLocaleString(frappe.boot.lang || "en");
	const KIND = {
		"AI call": __("AI"), Picture: __("Picture"), Video: __("Video"), Voice: __("Voice"), Check: __("Check"),
		Retry: __("Retry"), Revision: __("Change"), Upload: __("Google Drive"), Notice: __("Note"),
	};
	const RESULT = { Done: [__("Done"), "ok"], Failed: [__("Did not work"), "bad"], Blocked: [__("Blocked"), "bad"], Info: [__("Note"), "muted"] };

	function time(epoch) {
		return epoch ? frappe.datetime.str_to_user(new Date(epoch * 1000).toISOString().replace("T", " ").slice(0, 19)) : "";
	}

	// The money line and the totals, then one row per step.
	function render(log) {
		const t = (log && log.totals) || {};
		const steps = (log && log.steps) || [];
		if (!steps.length) return `<div class="rsa-runlog-empty">${e(__("Nothing has been recorded for this job yet."))}</div>`;
		const stat = (label, value) => `<div class="rsa-runlog-stat"><span>${e(label)}</span><b>${e(value)}</b></div>`;
		const missing = t.price_missing ? `<div class="rsa-runlog-warn">${e(__("{0} AI call(s) used a model with no price set, so the cost shown is at least this much.", [t.price_missing]))}</div>` : "";
		const head = `<div class="rsa-runlog-stats">
			${stat(__("Total cost"), t.total_cost_text || "")}
			${stat(__("AI cost"), t.ai_cost_text || "")}
			${stat(__("Tokens in"), num(t.input_tokens))}
			${stat(__("Tokens out"), num(t.output_tokens))}
			${t.cache_tokens ? stat(__("From cache"), num(t.cache_tokens)) : ""}
			${stat(__("AI calls"), num(t.ai_calls))}
			${stat(__("Time"), t.duration_text || "")}
			${stat(__("Retries"), num(t.retries))}
			${t.revisions ? stat(__("Changes"), num(t.revisions)) : ""}
		</div>${t.models ? `<div class="rsa-runlog-models">${e(__("AI model"))}: ${e(t.models)}</div>` : ""}${missing}`;
		const rows = steps.map((s) => {
			const [label, tone] = RESULT[s.status] || [s.status, "muted"];
			const used = (s.input_tokens || s.output_tokens) ? `${num(s.input_tokens)} ${e(__("in"))} / ${num(s.output_tokens)} ${e(__("out"))}` : "";
			const model = s.model ? e(s.model) + (s.effort ? ` · ${e(__("{0} effort", [s.effort]))}` : "") : "";
			return `<tr>
				<td class="rsa-runlog-n">${e(s.seq)}</td>
				<td><span class="rsa-runlog-kind">${e(KIND[s.kind] || s.kind)}</span></td>
				<td><b>${e(s.title)}</b><div class="rsa-runlog-detail">${e(s.detail)}</div>
					${model || used ? `<div class="rsa-runlog-muted">${[model, used].filter(Boolean).join(" · ")}</div>` : ""}</td>
				<td class="rsa-runlog-cost">${e(s.cost_text || "")}</td>
				<td><span class="rsa-runlog-badge ${e(tone)}">${e(label)}</span></td>
			</tr>`;
		}).join("");
		return `${head}<div class="rsa-runlog-scroll"><table class="rsa-runlog-table"><thead><tr><th>#</th><th>${e(__("Kind"))}</th><th>${e(__("What happened"))}</th><th>${e(__("Cost"))}</th><th>${e(__("Result"))}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
	}

	function load(jobId, jobType) {
		return frappe.call({ method: METHOD, type: "GET", args: { job_id: jobId, job_type: jobType || "media" }, freeze: false }).then((r) => r.message);
	}

	// Fill a container; the log is read again on every call.
	function mount($el, jobId, jobType) {
		$el.html(`<div class="rsa-runlog-empty">${e(__("Loading…"))}</div>`);
		return load(jobId, jobType).then((log) => $el.html(`<div class="rsa-runlog">${render(log)}</div>`),
			() => $el.html(`<div class="rsa-runlog-empty">${e(__("The log could not be loaded."))}</div>`));
	}

	// A dialog with the log (used from the Media Studio job list and the Media Asset form).
	function show(jobId, jobType) {
		const d = new frappe.ui.Dialog({ title: __("What happened and what it cost"), size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "log" }] });
		d.show();
		return mount(d.fields_dict.log.$wrapper, jobId, jobType);
	}

	function summaryLine(u) {
		if (!u || !(u.total_cost || u.input_tokens || u.output_tokens)) return "";
		const m = window.rsa_media ? window.rsa_media.money : (n) => "$" + Number(n || 0).toFixed(2);
		return `${u.models ? u.models + " · " : ""}${num(u.input_tokens)} ${__("in")} / ${num(u.output_tokens)} ${__("out")} · ${m(u.total_cost)}`;
	}

	// The three forms. The log sits in its own section; it is read-only and comes from the server.
	function form(doctype, type, jobField) {
		frappe.ui.form.on(doctype, {
			refresh(frm) {
				withPlayer((player) => player.onForm(frm, type, !jobField));
				const id = jobField ? frm.doc[jobField] : frm.doc.name;
				if (frm.is_new() || !id) return;
				const field = frm.fields_dict.run_log_html;
				if (field) return mount(field.$wrapper, id, type);
				frm.add_custom_button(__("What it used and cost"), () => show(id, type));
			},
		});
	}
	form("Media Generation Job", "media");
	form("Video Generation Job", "video");
	form("Media Asset", "media", "generation_job");

	window.rsa_run_log = { render, load, mount, show, summaryLine };
})();
