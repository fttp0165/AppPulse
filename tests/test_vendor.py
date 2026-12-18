"""vendored 前端套件:零外部 CDN、檔案未被改動、淺色主題。"""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "app" / "static" / "vendor"
TEMPLATES = ROOT / "app" / "templates"


def _check_sha(pkg: str) -> None:
    lines = (VENDOR / pkg / "vendored.sha256").read_text().strip().splitlines()
    assert lines, f"{pkg} 的 vendored.sha256 是空的"
    for line in lines:
        digest, name = line.split()
        actual = hashlib.sha256((VENDOR / pkg / name).read_bytes()).hexdigest()
        assert actual == digest, f"{pkg}/{name} 與紀錄的 sha256 不符(被改過?)"


def test_bootstrap_vendored_intact():
    _check_sha("bootstrap")
    assert (VENDOR / "bootstrap" / "LICENSE").is_file()
    assert (VENDOR / "bootstrap" / "PROVENANCE.md").is_file()


def test_quill_vendored_intact():
    _check_sha("quill")
    assert (VENDOR / "quill" / "LICENSE").is_file()
    assert (VENDOR / "quill" / "PROVENANCE.md").is_file()


def test_bootstrap_bundle_js_not_vendored():
    # 目前不用 Bootstrap 的 JS 元件;收進來要先改 PROVENANCE 與本測試。
    assert not list(VENDOR.rglob("bootstrap*.js"))


def test_templates_have_no_external_resources():
    pattern = re.compile(r'(src|href)\s*=\s*"(https?:)?//', re.I)
    for tpl in TEMPLATES.rglob("*.html"):
        assert not pattern.search(tpl.read_text(encoding="utf-8")), f"{tpl.name} 引用了外部資源"


def test_templates_light_theme_only():
    # 憲法第四條:一律淺色,不得自動切深色。
    for tpl in TEMPLATES.rglob("*.html"):
        text = tpl.read_text(encoding="utf-8")
        assert 'data-bs-theme="dark"' not in text
        assert "prefers-color-scheme: dark" not in text
