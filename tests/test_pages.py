"""佔位首頁與靜態檔。"""

BOOTSTRAP = "/feedback/static/vendor/bootstrap/bootstrap.min.css"


def test_index_renders_light_bootstrap_page(client_no_db):
    # 首頁不依賴資料庫:M0 只是佔位頁。
    r = client_no_db.get("/feedback/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    html = r.text
    assert 'data-bs-theme="light"' in html
    assert f'href="{BOOTSTRAP}"' in html
    assert "問題回報" in html


def test_index_without_trailing_slash_redirects(client_no_db):
    r = client_no_db.get("/feedback", follow_redirects=False)
    assert r.status_code in (307, 308)
    assert r.headers["location"].endswith("/feedback/")


def test_vendored_bootstrap_is_served(client_no_db):
    r = client_no_db.get(BOOTSTRAP)
    assert r.status_code == 200
    assert "text/css" in r.headers["content-type"]


def test_security_headers(client_no_db):
    r = client_no_db.get("/feedback/")
    assert r.headers["x-content-type-options"] == "nosniff"
    # 零外部資源:CSP 只允許同源。
    assert "default-src 'self'" in r.headers["content-security-policy"]
