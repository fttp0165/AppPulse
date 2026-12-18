"""登入、登出、session、front-channel logout、token 續期。"""

import httpx
import pytest
from sqlalchemy import text

from app.config import Settings
from app.main import create_app
from app.sessions import COOKIE_NAME
from tests.conftest import PUBLIC_URL, csrf_from, dev_login, engine_for, make_client, requires_db

ISSUER = "https://catsapp.sporton.com.tw/auth/realms/sporton"
INTERNAL = "http://keycloak:8080/auth/realms/sporton"
ADMIN_GROUP = "/svc/apppulse-admin"


def test_dev_login_and_sso_together_refuse_to_start():
    with pytest.raises(RuntimeError):
        create_app(Settings(dev_login=True, oidc_issuer=ISSUER))


@requires_db
def test_dev_login_route_absent_when_disabled(client_db):
    assert client_db.get("/feedback/dev-login").status_code == 404


@requires_db
def test_login_without_sso_configured_is_503(client_db):
    assert client_db.get("/feedback/oidc/login").status_code == 503


@requires_db
def test_session_cookie_flags_and_hashed_storage(dev_client, clean_db):
    dev_login(dev_client)
    raw = dev_client.cookies.get(COOKIE_NAME)
    assert raw
    engine = engine_for(clean_db)
    with engine.connect() as conn:
        ids = conn.execute(text("SELECT id FROM sessions WHERE sub = 'test-user-1'")).scalars().all()
    engine.dispose()
    # 資料庫裡存的是雜湊,不是 cookie 本身
    assert ids and raw not in ids


@requires_db
def test_cookie_attributes(dev_client):
    token = csrf_from(dev_client, "/feedback/dev-login")
    r = dev_client.post(
        "/feedback/dev-login", data={"csrf_token": token, "sub": "test-a", "name": "甲", "next": ""}
    )
    cookie = [v for k, v in r.headers.multi_items() if k == "set-cookie"][-1]
    for attr in ("HttpOnly", "SameSite=Lax", "Path=/feedback/", "Secure"):
        assert attr in cookie


@requires_db
def test_login_rotates_session_id(dev_client):
    csrf_from(dev_client, "/feedback/dev-login")  # 先拿到一個匿名 session
    before = dev_client.cookies.get(COOKIE_NAME)
    dev_login(dev_client)
    assert dev_client.cookies.get(COOKIE_NAME) != before  # 防 session fixation


@requires_db
def test_post_without_csrf_is_rejected(dev_client):
    dev_login(dev_client)
    assert dev_client.post("/feedback/oidc/logout", data={}).status_code == 403
    assert dev_client.post("/feedback/oidc/logout", data={"csrf_token": "wrong"}).status_code == 403


@requires_db
def test_logout_clears_session(dev_client):
    dev_login(dev_client)
    token = csrf_from(dev_client, "/feedback/")
    r = dev_client.post("/feedback/oidc/logout", data={"csrf_token": token})
    assert r.status_code == 303
    assert dev_client.get("/feedback/").status_code == 303  # 又要登入


@requires_db
@pytest.mark.parametrize("bad", ["//evil.example/x", "https://evil.example/", "/other/", "/feedback\\..\\x"])
def test_next_parameter_cannot_redirect_offsite(dev_client, bad):
    token = csrf_from(dev_client, "/feedback/dev-login")
    r = dev_client.post(
        "/feedback/dev-login", data={"csrf_token": token, "sub": "test-a", "name": "甲", "next": bad}
    )
    assert r.headers["location"] == "/feedback/"


# ── 真 OIDC 流程(以假 Keycloak 回應取代網路)────────────────────────────


def _make_oidc_client(db_url, upload_dir):
    return make_client(
        db_url,
        oidc_issuer=ISSUER,
        oidc_internal_base=INTERNAL,
        oidc_client_secret="test-secret",
        upload_dir=upload_dir,
    )


@pytest.fixture
def oidc_client(clean_db, tmp_path):
    return _make_oidc_client(clean_db, str(tmp_path))


def _fake_token(sub="test-sso-1", groups=(), expires_in=300, sid="kc-sid-1"):
    return {
        "access_token": "AT",
        "refresh_token": "RT",
        "id_token": "IDT",
        "expires_in": expires_in,
        "userinfo": {
            "sub": sub,
            "name_zh": "王測試",
            "name": "Test Wang",
            "sid": sid,
            "groups": list(groups),
        },
    }


def _sso_login(client, monkeypatch, **token_kwargs):
    r = client.get("/feedback/oidc/login?next=/feedback/help")
    assert r.status_code == 302
    seen = {}

    async def fake_authorize_access_token(request, **kwargs):
        seen.update(kwargs)
        return _fake_token(**token_kwargs)

    monkeypatch.setattr(
        client.app.state.oauth.keycloak, "authorize_access_token", fake_authorize_access_token
    )
    r = client.get("/feedback/oidc/callback?code=x&state=y")
    return r, seen


@requires_db
def test_login_redirects_to_keycloak_with_pkce(oidc_client):
    r = oidc_client.get("/feedback/oidc/login")
    assert r.status_code == 302
    loc = r.headers["location"]
    # 瀏覽器去對外網址;redirect URI 逐字是要向 portal 登記的值
    assert loc.startswith(f"{ISSUER}/protocol/openid-connect/auth?")
    assert "code_challenge_method=S256" in loc
    assert (
        f"redirect_uri={PUBLIC_URL.replace(':', '%3A').replace('/', '%2F')}%2Ffeedback%2Foidc%2Fcallback"
        in loc
    )


def test_server_side_endpoints_use_internal_address():
    from app.oidc import endpoints

    ep = endpoints(Settings(oidc_issuer=ISSUER, oidc_internal_base=INTERNAL))
    assert ep["issuer"] == ISSUER  # iss 絕不能改(契約 §2.4)
    assert ep["token_endpoint"].startswith(INTERNAL)
    assert ep["jwks_uri"].startswith(INTERNAL)
    assert ep["authorization_endpoint"].startswith(ISSUER)


@requires_db
def test_callback_logs_in_with_30s_leeway(oidc_client, monkeypatch):
    r, seen = _sso_login(oidc_client, monkeypatch)
    assert seen["leeway"] == 30  # 契約 §3.3 ±30 秒
    assert r.status_code == 303
    assert r.headers["location"] == "/feedback/help"
    html = oidc_client.get("/feedback/").text
    assert "王測試" in html  # 優先用 name_zh
    assert "(管理員)" not in html


@requires_db
def test_admin_group_grants_admin(oidc_client, monkeypatch):
    _sso_login(oidc_client, monkeypatch, groups=[ADMIN_GROUP])
    assert "(管理員)" in oidc_client.get("/feedback/").text


@requires_db
def test_frontchannel_logout_by_sid(oidc_client, monkeypatch, clean_db, tmp_path):
    _sso_login(oidc_client, monkeypatch, sid="kc-sid-9")
    # 另一個瀏覽器呼叫(Keycloak 的 iframe 不一定帶得到我們的 cookie)
    other = _make_oidc_client(clean_db, str(tmp_path))
    r = other.get(f"/feedback/oidc/frontchannel-logout?iss={ISSUER}&sid=kc-sid-9")
    assert r.status_code == 204
    assert "frame-ancestors 'self'" in r.headers["content-security-policy"]
    # 原本的瀏覽器被登出了
    assert oidc_client.get("/feedback/").status_code == 303


@requires_db
def test_frontchannel_logout_wrong_issuer_ignores_sid(oidc_client, monkeypatch, clean_db, tmp_path):
    _sso_login(oidc_client, monkeypatch, sid="kc-sid-9")
    other = _make_oidc_client(clean_db, str(tmp_path))
    assert other.get("/feedback/oidc/frontchannel-logout?iss=https://evil/&sid=kc-sid-9").status_code == 204
    assert oidc_client.get("/feedback/").status_code == 200


@requires_db
def test_frontchannel_logout_is_idempotent(client_db):
    for _ in range(2):
        assert client_db.get("/feedback/oidc/frontchannel-logout").status_code == 204
        assert client_db.get("/feedback/oidc/frontchannel-logout?sid=none").status_code == 204


def _keycloak(handler):
    return httpx.MockTransport(handler)


@requires_db
def test_expired_token_is_refreshed(oidc_client, monkeypatch):
    _sso_login(oidc_client, monkeypatch, expires_in=0)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"access_token": "AT2", "refresh_token": "RT2", "expires_in": 300})

    oidc_client.app.state.oidc_transport = _keycloak(handler)
    assert oidc_client.get("/feedback/").status_code == 200
    assert str(calls[0].url) == f"{INTERNAL}/protocol/openid-connect/token"
    assert b"grant_type=refresh_token" in calls[0].content
    # 換到新的之後不再續期
    assert oidc_client.get("/feedback/").status_code == 200
    assert len(calls) == 1


@requires_db
def test_refresh_rejected_logs_out(oidc_client, monkeypatch):
    # 帳號在 Keycloak 被停用 → refresh 被拒 → 這裡也要登出(契約 §3.3)
    _sso_login(oidc_client, monkeypatch, expires_in=0)
    oidc_client.app.state.oidc_transport = _keycloak(
        lambda req: httpx.Response(400, json={"error": "invalid_grant"})
    )
    assert oidc_client.get("/feedback/").status_code == 303


@requires_db
def test_keycloak_unreachable_keeps_session(oidc_client, monkeypatch):
    _sso_login(oidc_client, monkeypatch, expires_in=0)

    def boom(request):
        raise httpx.ConnectError("down")

    oidc_client.app.state.oidc_transport = _keycloak(boom)
    assert oidc_client.get("/feedback/").status_code == 200


@requires_db
def test_login_keeps_full_next_with_query(dev_client):
    target = "/feedback/new?app=rfwo&from=https%3A%2F%2Fcatsapp.sporton.com.tw%2Frfwo%2Fx"
    r = dev_client.get(target)
    r = dev_client.get(r.headers["location"])  # → /oidc/login?next=…
    r = dev_client.get(r.headers["location"])  # → /dev-login?next=…
    assert r.status_code == 200
    assert 'name="next" value="/feedback/new?app=rfwo&amp;from=https%3A%2F%2Fcatsapp' in r.text
