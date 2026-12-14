/* Public Help Center: live search suggestions and the "was this helpful" answer. No libraries, no inline script.
   Everything from the server is put on the page with textContent, never as markup. */
(function () {
  "use strict";

  function el(tag, text, cls) {
    var node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }

  function unwrap(response) {
    return response.json().then(function (body) {
      var data = body && body.message;
      if (!data || !data.ok) throw new Error((data && data.error) || "error");
      return data.data;
    });
  }

  function setupSearch() {
    var form = document.querySelector("form.hc-search");
    if (!form) return;
    var input = form.querySelector("input[name=q]");
    var list = form.querySelector(".hc-suggest");
    var timer = null, last = "";
    function hide() { list.hidden = true; list.textContent = ""; }
    input.addEventListener("input", function () {
      var q = input.value.trim();
      clearTimeout(timer);
      if (q.length < 2) { hide(); return; }
      timer = setTimeout(function () {
        if (q === last) return;
        last = q;
        var url = form.dataset.api + "?portal=" + encodeURIComponent(form.dataset.portal) +
          "&locale=" + encodeURIComponent(form.dataset.locale) + "&q=" + encodeURIComponent(q);
        fetch(url, { headers: { "Accept": "application/json" }, credentials: "omit" }).then(unwrap).then(function (data) {
          list.textContent = "";
          (data.hits || []).slice(0, 6).forEach(function (hit) {
            var li = el("li");
            var a = el("a", hit.title);
            a.href = form.dataset.link + encodeURIComponent(hit.slug);
            li.appendChild(a);
            list.appendChild(li);
          });
          list.hidden = !list.children.length;
        }).catch(hide);
      }, 250);
    });
    document.addEventListener("click", function (event) { if (!form.contains(event.target)) hide(); });
    input.addEventListener("keydown", function (event) { if (event.key === "Escape") hide(); });
  }

  function setupFeedback() {
    var box = document.getElementById("hc-feedback");
    if (!box) return;
    var status = document.getElementById("hc-fb-status");
    var more = document.getElementById("hc-fb-more");
    var comment = document.getElementById("hc-fb-comment");
    var chosen = null;

    function send(helpful, text) {
      var body = new URLSearchParams({ portal: box.dataset.portal, article: box.dataset.article,
        helpful: helpful ? "1" : "0", comment: text || "" });
      return fetch(box.dataset.api, { method: "POST", body: body, credentials: "omit",
        headers: { "Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded" } }).then(unwrap);
    }
    function done(saved) {
      box.querySelector(".hc-fb-buttons").hidden = true;
      more.hidden = true;
      status.textContent = saved ? box.dataset.thanks : box.dataset.already;
    }
    Array.prototype.forEach.call(box.querySelectorAll("[data-helpful]"), function (button) {
      button.addEventListener("click", function () {
        chosen = button.dataset.helpful === "1";
        send(chosen, "").then(function (data) {
          if (chosen || !data.saved) { done(data.saved); return; }
          box.querySelector(".hc-fb-buttons").hidden = true;
          more.hidden = false;
          status.textContent = box.dataset.thanks;
        }).catch(function () { status.textContent = box.dataset.error; });
      });
    });
    var sendButton = document.getElementById("hc-fb-send");
    if (sendButton) sendButton.addEventListener("click", function () {
      var text = comment.value.trim();
      if (!text) { more.hidden = true; return; }
      send(false, text).then(function () { more.hidden = true; status.textContent = box.dataset.thanks; })
        .catch(function () { status.textContent = box.dataset.error; });
    });
  }

  setupSearch();
  setupFeedback();
})();
