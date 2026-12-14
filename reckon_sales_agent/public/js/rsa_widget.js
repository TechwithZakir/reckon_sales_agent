// Reckon chat widget loader. Add to a website:
// <script src="https://<site>/assets/reckon_sales_agent/js/rsa_widget.js" data-key="<public key>" async></script>
// It only places a small iframe from the Reckon site on the page. The chat itself runs inside that frame, so the
// host website's scripts and styles cannot read or change it. The frame is allowed only on the websites the owner listed.
(function () {
	"use strict";
	var script = document.currentScript;
	if (!script || window.RSAWidget) return;
	var key = script.getAttribute("data-key") || "";
	if (!/^[A-Za-z0-9]{24}$/.test(key)) return;
	var site;
	try { site = new URL(script.src).origin; } catch (err) { return; }

	var frame = document.createElement("iframe");
	frame.src = site + "/chat/" + key + "/frame";
	frame.title = "Chat";
	frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox");
	frame.setAttribute("referrerpolicy", "no-referrer");
	frame.setAttribute("loading", "lazy");
	frame.style.cssText = "position:fixed;bottom:16px;right:16px;width:76px;height:76px;border:0;background:transparent;" +
		"color-scheme:normal;z-index:2147483000;max-width:100vw;max-height:100vh";
	var ready = false;
	var queue = [];

	function post(msg) {
		if (ready && frame.contentWindow) frame.contentWindow.postMessage(msg, site);
		else queue.push(msg);
	}

	window.addEventListener("message", function (event) {
		if (event.origin !== site || event.source !== frame.contentWindow) return;
		var data = event.data;
		if (!data || data.rsa !== 1 || typeof data.type !== "string") return;
		if (data.type === "ready") {
			ready = true;
			post({ rsa: 1, type: "page", url: location.origin + location.pathname, mobile: window.innerWidth < 520 });
			queue.splice(0).forEach(post);
		} else if (data.type === "size") {
			var w = Math.max(60, Math.min(Number(data.width) || 76, 440));
			var h = Math.max(60, Math.min(Number(data.height) || 76, 720));
			var full = !!data.full;
			frame.style.width = full ? "100vw" : w + "px";
			frame.style.height = full ? "100vh" : h + "px";
			frame.style.bottom = full ? "0" : "16px";
			frame.style[data.side === "Left" ? "left" : "right"] = full ? "0" : "16px";
			frame.style[data.side === "Left" ? "right" : "left"] = "auto";
		}
	});

	function mount() { document.body.appendChild(frame); }
	if (document.body) mount(); else document.addEventListener("DOMContentLoaded", mount);

	window.RSAWidget = {
		open: function () { post({ rsa: 1, type: "open" }); },
		close: function () { post({ rsa: 1, type: "close" }); },
		toggle: function () { post({ rsa: 1, type: "toggle" }); }
	};
})();
