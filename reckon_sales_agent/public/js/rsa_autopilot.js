/* Media Studio "Autopilot" tab: one setting per business, a Stop button and a short history. Plain words only.
 * No business identifier is sent from here: the server works it out from the signed-in person.
 */
(function () {
	"use strict";
	if (!window.frappe || !window.rsa_media) return;

	const M = window.rsa_media;
	const e = M.e;
	const API = "reckon_sales_agent.api_v1_autopilot.";
	const call = (method, args, type) =>
		frappe.call({ method: API + method, args: args || {}, type: type || "GET", freeze: false }).then((r) => r.message);

	const STATUS = {
		new: [__("Waiting to start"), "muted"],
		generating: [__("Creating"), "warn"],
		waiting_approval: [__("Waiting for approval"), "warn"],
		saving: [__("Saving to Google Drive"), "warn"],
		waiting_post_approval: [__("Post waiting for approval"), "warn"],
		posting: [__("Will be posted"), "ok"],
		posted: [__("Posted"), "ok"],
		failed: [__("Did not work"), "bad"],
		skipped: [__("Not posted"), "muted"],
		stopped: [__("Stopped"), "muted"],
	};
	const LANGUAGES = [["English", __("English")], ["Bangla", __("Bangla")]];
	const when = (epoch) => (epoch ? new Date(epoch * 1000).toLocaleString() : "");

	function options(list, selected) {
		return list.map(([v, l]) => `<option value="${e(v)}" ${String(v) === String(selected) ? "selected" : ""}>${e(l)}</option>`).join("");
	}

	function accounts(data, channel) {
		return options([["", __("Do not post here")]].concat((data.accounts || []).filter((a) => a.channel === channel).map((a) => [a.account, a.label])), data[channel === "LinkedIn" ? "linkedin_account" : "facebook_account"] || "");
	}

	function topicRow(t) {
		t = t || {};
		return `<div class="rsa-media-row rsa-auto-topic">
			<label>${e(__("Picture to make"))}<textarea class="form-control" data-t="brief" rows="2" maxlength="1500">${e(t.brief || "")}</textarea></label>
			<label>${e(__("Text to post with it"))}<textarea class="form-control" data-t="caption" rows="2" maxlength="5000">${e(t.caption || "")}</textarea></label>
			<div class="rsa-media-actions"><button class="btn btn-xs btn-default" data-act="drop">${e(__("Remove"))}</button></div>
		</div>`;
	}

	function history(rows) {
		if (!rows.length) return `<div class="rsa-media-empty">${e(__("Nothing yet."))}</div>`;
		return rows.map((i) => {
			const [label, tone] = STATUS[i.status] || [i.status, "muted"];
			return `<div class="rsa-media-job"><div class="grow"><b>${e((i.brief || "").slice(0, 80))}</b>
				<div class="rsa-media-muted">${e(when(i.scheduled_for))}${i.message ? " · " + e(__(i.message)) : ""}</div></div>
				<span class="rsa-media-badge ${e(tone)}">${e(label)}</span></div>`;
		}).join("");
	}

	function draw($root, data) {
		const can = !!data.can_change;
		const state = data.enabled
			? (data.auto_approve ? __("On. Pictures that pass the checks are approved and posted automatically.") : __("On. Every picture and post waits for your approval."))
			: __("Off.");
		$root.html(`
			<div class="rsa-media-sec">
				<h3>${e(__("Autopilot"))}</h3>
				<p class="rsa-media-muted">${e(__("Autopilot makes a picture from your topics every day and prepares it as a post. It uses your monthly picture budget."))}</p>
				<div class="rsa-media-note"><b>${e(state)}</b>${data.auto_approve ? `<div>${e(__("Switched on by {0} on {1}", [data.auto_approve_by || "", when(data.auto_approve_on)]))}</div>` : ""}</div>
				${data.last_problem ? `<div class="rsa-media-note warn">${e(__(data.last_problem))}</div>` : ""}
				<p class="rsa-media-muted">${e(__("Only pictures can be posted, to a connected Facebook Page or LinkedIn account. Instagram and videos cannot be posted from here."))}</p>
				<label><span><input type="checkbox" data-f="enabled" ${data.enabled ? "checked" : ""}> ${e(__("Switch autopilot on"))}</span></label>
				<label><span><input type="checkbox" data-f="auto_approve" ${data.auto_approve ? "checked" : ""}> ${e(__("Approve and post automatically"))}</span></label>
				<div class="rsa-media-note warn">${e(__("Warning: with automatic approval, posts go public without anyone reading them. It is done in your name. Pictures with words in them or product photographs still wait for a person, as does every picture when the logo is required but none is set."))}</div>
				<div class="rsa-media-row">
					<label>${e(__("Posts a day"))}<select class="form-control" data-f="posts_per_day">${options([[1, "1"], [2, "2"], [3, "3"]], data.posts_per_day || 1)}</select></label>
					<label>${e(__("Post time"))}<input class="form-control" type="time" data-f="post_time" value="${e(data.post_time || "10:00")}"></label>
					<label>${e(__("Time zone"))}<input class="form-control" data-f="time_zone" value="${e(data.time_zone || "Asia/Dhaka")}"></label>
					<label>${e(__("Language of the text"))}<select class="form-control" data-f="language">${options(LANGUAGES, data.language || "English")}</select></label>
					<label>${e(__("Shape"))}<select class="form-control" data-f="aspect_ratio">${options(M.SHAPES, data.aspect_ratio || "1:1")}</select></label>
				</div>
				<p class="rsa-media-muted">${e(__("The second and third posts of a day follow 3 hours apart. Pictures are made about 3 hours before the post time."))}</p>
				<div class="rsa-media-row">
					<label>${e(__("Facebook Page"))}<select class="form-control" data-f="facebook_account">${accounts(data, "Facebook Page")}</select></label>
					<label>${e(__("LinkedIn account"))}<select class="form-control" data-f="linkedin_account">${accounts(data, "LinkedIn")}</select></label>
				</div>
				<h3>${e(__("Topics, used in turn"))}</h3>
				<div class="rsa-auto-topics">${(data.topics && data.topics.length ? data.topics : [{}]).map(topicRow).join("")}</div>
				<div class="rsa-media-actions">
					<button class="btn btn-default" data-act="add">${e(__("Add a topic"))}</button>
					<button class="btn btn-primary" data-act="save">${e(__("Save"))}</button>
					<button class="btn btn-danger" data-act="stop" ${data.enabled ? "" : "disabled"}>${e(__("Stop autopilot"))}</button>
				</div>
				${can ? "" : `<div class="rsa-media-muted">${e(__("Only a Sales Agent admin or manager can change this."))}</div>`}
			</div>
			<div class="rsa-media-sec"><h3>${e(__("Recent posts by autopilot"))}</h3>${history(data.history || [])}</div>`);
		if (!can) $root.find("input, select, textarea, button").prop("disabled", true);
		$root.find("[data-act=add]").on("click", () => $root.find(".rsa-auto-topics").append(topicRow()));
		$root.off("click.auto").on("click.auto", "[data-act=drop]", (ev) => $(ev.currentTarget).closest(".rsa-auto-topic").remove());
		$root.find("[data-act=save]").on("click", (ev) => save($root, $(ev.currentTarget), data));
		$root.find("[data-act=stop]").on("click", () =>
			frappe.confirm(e(__("Stop autopilot and cancel the posts it has not sent yet?")), () =>
				call("stop_autopilot", {}, "POST").then((next) => draw($root, next))));
	}

	function values($root) {
		const out = {};
		$root.find("[data-f]").each((_, el) => { out[el.dataset.f] = el.type === "checkbox" ? (el.checked ? 1 : 0) : el.value; });
		out.topics = $root.find(".rsa-auto-topic").map((_, el) => ({ brief: $(el).find("[data-t=brief]").val(), caption: $(el).find("[data-t=caption]").val() })).get();
		return out;
	}

	function save($root, $button, before) {
		const settings = values($root);
		const send = () => {
			$button.prop("disabled", true);
			call("save_autopilot", { settings: JSON.stringify(settings) }, "POST").then(
				(next) => {
					frappe.show_alert({ message: __("Saved."), indicator: "green" });
					draw($root, next);
				},
				() => $button.prop("disabled", false)
			);
		};
		if (settings.enabled && settings.auto_approve && !before.auto_approve) {
			frappe.confirm(e(__("Posts will go public in your name without anyone reading them. Continue?")), send);
		} else send();
	}

	window.rsa_autopilot = {
		mount($body) {
			const $root = $('<div class="rsa-media-auto"></div>').html(`<div class="rsa-media-empty">${e(__("Loading…"))}</div>`);
			$body.empty().append($root);
			call("get_autopilot").then((data) => draw($root, data));
		},
	};
})();
