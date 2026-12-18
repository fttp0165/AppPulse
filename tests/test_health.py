"""healthz:gateway 與部署檢查用的存活探針。"""

from app import __version__
from tests.conftest import requires_db


@requires_db
def test_healthz_ok_with_db(client_db):
    r = client_db.get("/feedback/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": __version__, "db": "ok"}


def test_healthz_503_when_db_unreachable(client_no_db):
    # 資料庫連不上時必須回 503,否則部署檢查會把「沒接上 DB」當成健康。
    r = client_no_db.get("/feedback/healthz")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "error"
    assert body["db"] == "error"


def test_healthz_does_not_leak_connection_details(client_no_db):
    # 錯誤訊息裡可能有 DB 主機、帳號;healthz 對 gateway 公開,不得外洩。
    text = client_no_db.get("/feedback/healthz").text
    assert "127.0.0.1" not in text
    assert "nobody" not in text


def test_routes_live_only_under_base_path(client_no_db):
    # gateway 不剝前綴:App 只在 /feedback/ 底下回應,根路徑不得有東西。
    assert client_no_db.get("/healthz").status_code == 404
    assert client_no_db.get("/").status_code == 404
