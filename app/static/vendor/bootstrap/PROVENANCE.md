# Bootstrap(vendored)

- 套件:`bootstrap@5.3.9`(npm registry,`npm pack` 取得)
- tarball sha256:`06bdf78289c3c12ea99d40df84eedf6278c724c73eebf38f11f3a65b44ec8c94`
- 取得日期:2026-12-18(Q-20261218-1416,M0)
- 收錄檔案:`dist/css/bootstrap.min.css`(未修改,逐 byte 同上游)、`LICENSE`(MIT)
- 刻意不收:`bootstrap.bundle.js`(目前不需要 JS 元件;要用時再收並更新本檔與 `vendored.sha256`)
- ⚠ 檔尾的 `sourceMappingURL` 指向未收錄的 `.map`,只會在瀏覽器開發者工具出現一則 404,不影響頁面;為保持與上游逐 byte 相同而不刪。
- 檔案雜湊:`vendored.sha256`,由 `tests/test_vendor.py` 驗證
