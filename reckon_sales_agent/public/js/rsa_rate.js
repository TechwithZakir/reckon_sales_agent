// The one-click rating page. The link's token is kept in memory and removed from the address bar at once.
(function () {
	"use strict";
	var root = document.getElementById("rsa-rate");
	if (!root) return;
	var boot = {};
	try { boot = JSON.parse(root.getAttribute("data-boot") || "{}"); } catch (err) { boot = {}; }
	var token = boot.token || "";
	try { history.replaceState(null, "", "/rate"); } catch (err) { /* keep going */ }
	var stars = document.getElementById("r-stars");
	var send = document.getElementById("r-send");
	var msg = document.getElementById("r-msg");
	var note = document.getElementById("r-note");
	var chosen = 0;
	var bn = (document.documentElement.lang || navigator.language || "").slice(0, 2) === "bn";
	var T = bn ? {
		title: "আমাদের সেবা কেমন লেগেছে?", sub: "১ (ভালো না) থেকে ৫ (খুব ভালো) এর মধ্যে একটি স্কোর বেছে নিন।",
		note: "আর কিছু বলার থাকলে লিখুন (ঐচ্ছিক)", send: "পাঠান", thanks: "ধন্যবাদ! আপনার মতামত পেয়েছি.",
		gone: "এই লিংকটি আর কাজ করছে না।", fail: "এখন পাঠানো যায়নি। একটু পরে আবার চেষ্টা করুন।", pick: "আগে একটি স্কোর বেছে নিন।"
	} : {
		title: "How did we do?", sub: "Please choose a score from 1 (not good) to 5 (very good).",
		note: "Anything to add? (optional)", send: "Send", thanks: "Thank you. We got your rating.",
		gone: "This link is no longer valid.", fail: "We could not send that. Please try again in a moment.", pick: "Please choose a score first."
	};
	document.getElementById("r-title").textContent = T.title;
	document.getElementById("r-sub").textContent = T.sub;
	document.getElementById("r-notel").textContent = T.note;
	send.textContent = T.send;

	function paint() {
		Array.prototype.forEach.call(stars.children, function (btn, i) {
			btn.setAttribute("aria-checked", String(i + 1 === chosen));
			btn.classList.toggle("on", i + 1 <= chosen);
		});
		send.disabled = !chosen;
	}
	for (var i = 1; i <= 5; i++) {
		(function (n) {
			var b = document.createElement("button");
			b.type = "button";
			b.setAttribute("role", "radio");
			b.setAttribute("aria-checked", "false");
			b.setAttribute("aria-label", String(n));
			b.textContent = String(n);
			b.addEventListener("click", function () { chosen = n; paint(); });
			stars.appendChild(b);
		})(i);
	}
	paint();
	if (boot.closed) { // used, expired or unknown: say so now, not after a send
		token = "";
		stars.hidden = true; send.hidden = true; note.hidden = true;
		document.getElementById("r-notel").hidden = true; document.getElementById("r-sub").hidden = true;
		msg.textContent = T.gone;
		return;
	}

	send.addEventListener("click", function () {
		if (!chosen) { msg.textContent = T.pick; return; }
		send.disabled = true;
		fetch(boot.api + "csat_submit", {
			method: "POST", credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store",
			headers: { "Content-Type": "text/plain;charset=UTF-8" },
			body: JSON.stringify({ token: token, rating: chosen, comment: note.value })
		}).then(function (r) { return r.json(); }).then(function (res) {
			if (res && res.ok) {
				token = "";
				stars.hidden = true; send.hidden = true; note.hidden = true;
				msg.textContent = T.thanks;
			} else {
				msg.textContent = (res && res.error) || T.fail; send.disabled = false;
			}
		}).catch(function () { msg.textContent = T.fail; send.disabled = false; });
	});
})();
