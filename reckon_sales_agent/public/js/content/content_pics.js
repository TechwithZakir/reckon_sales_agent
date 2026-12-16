/* Social Content Agent: the picture and "where to post" rules of the Post Composer, kept free of the page so they can be tested.
 * Every function is pure: it takes what the screen knows and returns text, HTML or a decision. HTML escapes every value.
 */
(function (root) {
	"use strict";
	const C = () => root.rsa_content;
	const e = (v) => C().e(v);
	const WORKING_LIMIT = 60; // checks (about four seconds apart) before "taking longer than usual"
	const DAY = 86400000;

	// ---- where a post goes -------------------------------------------------------------------------------------------------
	// Several accounts and none picked: empty, so the person must choose. Exactly one: chosen for them. A saved choice that is no
	// longer in the list is not kept as if it were valid (it would send to an account that cannot be used).
	function accountFor(list, saved) {
		list = list || [];
		if (saved && list.some((x) => x.account === saved)) return saved;
		if (list.length === 1) return list[0].account;
		return "";
	}
	// Channels that post to a connected account but have none chosen yet. `byHand(ch)` is true for channels that are copied by hand.
	function missingWhere(channels, accts, savedFor, byHand) {
		return (channels || []).filter((ch) => {
			const list = (accts && accts[ch]) || [];
			return !byHand(ch) && list.length > 0 && !accountFor(list, savedFor(ch));
		});
	}
	// Which action buttons show and which are switched off. `issues` is the list of things still to fix before sending for approval.
	function actionState(o) {
		const noWhere = (o.missing || []).length > 0;
		const off = !o.saved || noWhere;
		const st = o.status;
		return {
			submit: st === "Draft" ? { off: !o.saved || (o.issues || []).length > 0 } : null,
			approve: o.manager && st === "Pending Approval" ? { off } : null,
			schedule: o.manager && st === "Approved" ? { off } : null,
			publish: o.manager && (st === "Approved" || st === "Failed") ? { off } : null,
		};
	}

	// ---- a picture request that did not start -------------------------------------------------------------------------------
	function budgetText(reason) {
		const text = String(reason == null ? "" : reason).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
		return text && text.length <= 200 && !/traceback|exception|\.py\b/i.test(text) ? text
			: __("Your picture budget is used up for now. Ask a manager to raise it, or add a picture from your library.");
	}
	// The card shown when asking for a picture, slides or video was refused. retry is the kind to ask for again, or "" for no retry.
	function requestProblem(kind, err) {
		if (C().isAiLimit(err)) return { kind, aiLimit: true, retry: "", text: __("You have used this month’s AI allowance. You can still add a picture from your library.") };
		if (C().errorCode(err) === "content_budget") return { kind, retry: "", text: budgetText("") };
		return { kind, retry: kind, text: C().plainError(err) };
	}
	// The first reply to request_media (confirm = 0) says what happens next: open Video Studio, stop for budget, start, or ask the cost.
	function nextStep(r) {
		r = r || {};
		const est = r.estimate || {};
		if (r.open_page) return { step: "open_page", page: r.open_page };
		if (est.available === false) return { step: "budget", text: budgetText(est.reason) };
		if (r.job_id) return { step: "job", id: r.job_id };
		return { step: "ask", est };
	}

	// ---- a picture request being made ---------------------------------------------------------------------------------------
	const qualityFailed = (j) => {
		const q = j && j.quality;
		return !!q && (q === "failed" || q.passed === false || q.state === "failed" || q.status === "failed");
	};
	const newJob = (id, kind) => ({ job_id: id, kind, state: "working", pictures: [], notes: [], error: "", tries: 0 });
	// Requests made for this post come back with it, so a reload shows them again; used or dismissed ones, videos and old ones do not.
	function restore(jobs, list, doneIds, now) {
		const have = {};
		(jobs || []).forEach((j) => { have[j.job_id] = 1; });
		const out = (jobs || []).slice();
		(list || []).forEach((r) => {
			if (!r || !r.job_id || have[r.job_id] || (doneIds || []).indexOf(r.job_id) >= 0 || r.kind === "video") return;
			if (now - Date.parse(r.requested_at || "") > DAY) return;
			have[r.job_id] = 1;
			out.push(newJob(r.job_id, r.kind));
		});
		return out;
	}
	const stillWorking = (j) => j.state === "working" && j.tries < WORKING_LIMIT;

	function problemsHtml(problems) {
		const retry = (kind) => `<button class="btn btn-xs btn-primary" data-media="${e(kind)}">${e(__("Try again"))}</button>`;
		return (problems || []).map((p, i) => `<div class="rsa-ct-picjob" role="alert"><div class="rsa-ct-muted">${e(p.text)}</div>
			<div class="rsa-ct-bar">${p.page ? `<button class="btn btn-xs btn-primary" data-go="${e(p.page)}">${e(__("Open Video Studio"))}</button>` : ""}${p.retry ? retry(p.retry) : ""}
			<button class="btn btn-xs btn-default" data-dropproblem="${i}">${e(__("Dismiss"))}</button></div></div>`).join("");
	}

	function jobsHtml(jobs, problems) {
		const retry = (kind) => `<button class="btn btn-xs btn-primary" data-media="${e(kind)}">${e(__("Try again"))}</button>`;
		return problemsHtml(problems) + (jobs || []).map((j) => {
			const notes = (j.notes || []).length ? `<ul class="rsa-ct-muted">${j.notes.map((n) => `<li>${e(n)}</li>`).join("")}</ul>` : "";
			const slides = j.kind === "carousel";
			const pics = (j.pictures || []).map((m, i) => `<div class="m"><div class="pic">${C().thumb(m, slides ? __("Slide {0}", [i + 1]) : __("New picture"))}</div>${slides ? `<div class="rsa-ct-muted">${e(__("Slide {0}", [i + 1]))}</div>` : ""}</div>`).join("");
			const drop = `<button class="btn btn-xs btn-default" data-droppic="${e(j.job_id)}">${e(__("Not this one"))}</button>`;
			if (j.state === "ready" && j.needs_approval) return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(slides ? __("Your slides are ready. They need to be approved before they can go on a post.") : __("Your picture is ready. It needs to be approved before it can go on a post."))}</div><div class="rsa-ct-mediarow">${pics}</div>${notes}
				<div class="rsa-ct-bar"><button class="btn btn-xs btn-primary" data-openapprovals="1">${e(__("Open approvals"))}</button>
				<button class="btn btn-xs btn-default" data-checkpic="${e(j.job_id)}">${e(__("I approved it, check again"))}</button>${drop}</div></div>`;
			if (j.state === "ready") {
				const bad = qualityFailed(j);
				return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(slides ? __("Your slides are ready. Look at them, then decide.") : __("Your picture is ready. Look at it, then decide."))}</div>
					${bad ? `<div class="rsa-ct-note warn" role="alert">${e(__("The quality check found problems with this one. Look at it closely, or ask for another."))}</div>` : ""}
					<div class="rsa-ct-mediarow">${pics}</div>${notes}
					<div class="rsa-ct-bar"><button class="btn btn-xs ${bad ? "btn-default" : "btn-primary"}" data-usepic="${e(j.job_id)}">${e((j.pictures || []).length > 1 ? __("Use these pictures") : __("Use this picture"))}</button>
					${bad ? retry(j.kind) : ""}${drop}</div></div>`;
			}
			if (j.state === "failed") {
				const plain = C().errorText({ message: j.error });
				return `<div class="rsa-ct-picjob" role="alert"><div class="rsa-ct-muted">${e(plain === __("That did not work. Please try again.") ? (slides ? __("The slides could not be made.") : __("The picture could not be made.")) : plain)}</div>
					<div class="rsa-ct-bar">${retry(j.kind)}<button class="btn btn-xs btn-default" data-droppic="${e(j.job_id)}">${e(__("Dismiss"))}</button></div></div>`;
			}
			if (j.tries >= WORKING_LIMIT) return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(__("This is taking longer than usual."))}</div>
				<div class="rsa-ct-bar"><button class="btn btn-xs btn-primary" data-checkpic="${e(j.job_id)}">${e(__("Check again"))}</button>${drop}</div></div>`;
			return `<div class="rsa-ct-picjob"><div class="rsa-ct-muted">${e(slides ? __("Making your slides. This can take a minute.") : __("Making your picture. This can take a minute."))}</div></div>`;
		}).join("");
	}

	const api = { accountFor, missingWhere, actionState, budgetText, requestProblem, nextStep, qualityFailed, newJob, restore, stillWorking, problemsHtml, jobsHtml, WORKING_LIMIT };
	root.rsa_content_pics = api;
	if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
