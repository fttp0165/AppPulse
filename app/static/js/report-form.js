// 回報表單:Quill 編輯器 + 貼上截圖變附件。
// 🔴 這裡做的檢查只是方便使用者;伺服器端會重新消毒與驗證(app/sanitize.py、app/uploads.py)。
(function () {
  "use strict";
  var form = document.getElementById("report-form");
  if (!form || typeof Quill === "undefined") return;

  var hidden = document.getElementById("body_html");
  var fileInput = document.getElementById("files");
  var fileList = document.getElementById("file-list");

  // 只開放伺服器白名單裡有的格式;image 不在其中,拖曳 / 貼上的圖片不會進到內文
  var quill = new Quill("#editor", {
    theme: "snow",
    placeholder: "做了什麼、預期什麼、實際發生什麼",
    formats: ["bold", "italic", "underline", "strike", "color", "background", "align", "list", "indent", "link"],
    modules: {
      toolbar: [
        ["bold", "italic", "underline", "strike"],
        [{ color: [] }, { background: [] }],
        [{ align: [] }],
        [{ list: "bullet" }, { list: "ordered" }],
        ["link", "clean"],
      ],
    },
  });
  // 送出失敗回到這頁時,把伺服器消毒過的內容放回編輯器
  if (hidden.value) quill.clipboard.dangerouslyPasteHTML(hidden.value);

  function renderFiles() {
    fileList.innerHTML = "";
    Array.prototype.forEach.call(fileInput.files, function (f) {
      var li = document.createElement("li");
      li.textContent = f.name + "(" + Math.ceil(f.size / 1024) + " KB)";
      fileList.appendChild(li);
    });
  }
  fileInput.addEventListener("change", renderFiles);

  // 在編輯器裡貼上截圖 → 加到附件欄,而不是塞進內文
  quill.root.addEventListener(
    "paste",
    function (e) {
      var items = (e.clipboardData && e.clipboardData.files) || [];
      var images = Array.prototype.filter.call(items, function (f) {
        return f.type === "image/png" || f.type === "image/jpeg";
      });
      if (!images.length) return;
      e.preventDefault();
      e.stopPropagation();
      var dt = new DataTransfer();
      Array.prototype.forEach.call(fileInput.files, function (f) { dt.items.add(f); });
      images.forEach(function (f, i) {
        var ext = f.type === "image/png" ? ".png" : ".jpg";
        var name = "截圖-" + new Date().toISOString().slice(0, 19).replace(/[:T]/g, "") + "-" + (i + 1) + ext;
        dt.items.add(new File([f], name, { type: f.type }));
      });
      fileInput.files = dt.files;
      renderFiles();
    },
    true
  );

  form.addEventListener("submit", function () {
    hidden.value = quill.getText().trim() ? quill.root.innerHTML : "";
  });
})();
