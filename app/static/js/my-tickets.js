// UI-2(Q-20261218-1416):首頁「我送出的回報」展開即標已讀、送出前確認。
// 🔴 這裡只是方便使用者;沒有 JS 時展開與送出照樣能用(只是不跳確認、徽章要開單筆頁才清)。
(function () {
  "use strict";

  // ── 展開一筆 = 看過了:清掉「新回覆」 ─────────────────────────
  var base = document.body.getAttribute("data-base") || "/feedback";
  var tokenInput = document.querySelector('input[name="csrf_token"]');
  document.querySelectorAll("details.mine-item").forEach(function (d) {
    d.addEventListener("toggle", function () {
      var badge = d.querySelector(".new-reply");
      if (!d.open || !badge || !tokenInput) return;
      var body = new URLSearchParams();
      body.set("csrf_token", tokenInput.value);
      fetch(base + "/t/" + encodeURIComponent(d.dataset.code) + "/read", {
        method: "POST",
        body: body,
        credentials: "same-origin",
      }).then(function (r) {
        if (r.ok) badge.remove();
      });
    });
  });
  // 從回覆回來時(?open=FB-…)把那一筆捲到畫面中間
  var opened = document.querySelector("details.mine-item[open]");
  if (opened) opened.scrollIntoView({ block: "center" });

  // ── 送出前確認 ──────────────────────────────────────────────
  var dialog = document.getElementById("confirm-dialog");
  var bodyBox = document.getElementById("confirm-body");
  if (!dialog || typeof dialog.showModal !== "function") return; // 舊瀏覽器:直接送出

  function row(label, value) {
    var p = document.createElement("div");
    var b = document.createElement("span");
    b.className = "text-secondary";
    b.textContent = label + ":";
    p.appendChild(b);
    p.appendChild(document.createTextNode(value)); // textContent,不用 innerHTML:標題是使用者輸入
    return p;
  }

  function describe(form) {
    bodyBox.innerHTML = "";
    if (form.dataset.confirm === "report") {
      var app = form.querySelector("#app");
      var kind = form.querySelector("#kind");
      var files = form.querySelector("#files");
      bodyBox.appendChild(row("系統", app.options[app.selectedIndex].text));
      bodyBox.appendChild(row("類型", kind.options[kind.selectedIndex].text));
      bodyBox.appendChild(row("標題", form.querySelector("#title").value));
      bodyBox.appendChild(row("附件", (files.files.length || 0) + " 個"));
    } else {
      var text = form.querySelector("textarea").value.trim();
      bodyBox.appendChild(row("回覆", text.length > 80 ? text.slice(0, 80) + "…" : text));
    }
  }

  var pending = null;
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (form.dataset.confirmed === "1") return; // 已按「確定送出」:放行(report-form.js 接著把說明欄寫進隱藏欄位)
      e.preventDefault();
      e.stopImmediatePropagation();
      pending = form;
      describe(form);
      dialog.showModal();
    });
  });
  dialog.addEventListener("close", function () {
    var form = pending;
    pending = null;
    if (!form || dialog.returnValue !== "ok") return;
    form.dataset.confirmed = "1";
    form.requestSubmit();
  });
})();
