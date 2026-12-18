# Quill(vendored)

- 套件:`quill@2.0.3`(npm registry,`npm pack` 取得)
- tarball sha256:`3a8a6cb4383b65e93552ea3da79a796eb0be5d2ca08390f1add0208fb23e6f42`
- 取得日期:2026-12-18(Q-20261218-1416,M0)
- 收錄檔案:`dist/quill.js`、`dist/quill.js.LICENSE.txt`、`dist/quill.snow.css`(未修改)、`LICENSE`(BSD-3-Clause)
- 用途:回報表單「詳細說明」的富文字編輯器(M1 起使用)。🔴 編輯器輸出的 HTML **不可信任**,伺服器端寫入前一律消毒(設計計畫書 §7)。
- ⚠ `quill.js` 檔尾的 `sourceMappingURL` 指向未收錄的 `.map`,同 Bootstrap 的處理。
- 檔案雜湊:`vendored.sha256`,由 `tests/test_vendor.py` 驗證
