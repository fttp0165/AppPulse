"""公開頁、靜態檔、安全標頭。"""

from tests.conftest import dev_login, requires_db

BOOTSTRAP = "/feedback/static/vendor/bootstrap/bootstrap.min.css"


def test_help_page_is_public_light_bootstrap(client_no_db):
    r = client_no_db.get("/feedback/help")
    assert r.status_code == 200
    html = r.text
    assert 'data-bs-theme="light"' in html
    assert f'href="{BOOTSTRAP}"' in html
    assert "使用教學" in html


def test_index_without_trailing_slash_redirects(client_no_db):
    r = client_no_db.get("/feedback")
    assert r.status_code in (307, 308)
    assert r.headers["location"].endswith("/feedback/")


def test_vendored_assets_are_served(client_no_db):
    for path in (BOOTSTRAP, "/feedback/static/vendor/quill/quill.js", "/feedback/static/js/report-form.js"):
        assert client_no_db.get(path).status_code == 200, path


def test_security_headers(client_no_db):
    r = client_no_db.get("/feedback/help")
    assert r.headers["x-content-type-options"] == "nosniff"
    csp = r.headers["content-security-policy"]
    # 零外部資源:只允許同源;script 不得放寬成 unsafe-inline
    assert "default-src 'self'" in csp
    assert "script-src 'self';" in csp
    assert "frame-ancestors 'none'" in csp


@requires_db
def test_index_requires_login(client_db):
    r = client_db.get("/feedback/new?app=rfwo")
    assert r.status_code == 303
    assert r.headers["location"] == "/feedback/oidc/login?next=/feedback/new%3Fapp%3Drfwo"


@requires_db
def test_index_after_login_shows_form_and_list(dev_client):
    dev_login(dev_client)
    html = dev_client.get("/feedback/").text
    assert 'action="/feedback/tickets"' in html
    assert "我送出的回報" in html
    assert "測試甲" in html
