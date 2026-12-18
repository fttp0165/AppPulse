"""Keycloak OIDC。

端點不走 discovery,直接由 issuer 推得(Keycloak 的路徑是固定的),理由:
① 容器內不能走對外網址取 token / JWKS(契約 §2.4),要換成內部位址;
   discovery 文件裡寫的是對外網址,拿到還是要改。
② 少一個啟動時的網路相依。
瀏覽器要去的端點(授權、登出)用對外網址;伺服器自己打的(token、JWKS)用內部位址;
`issuer` 一律是對外網址 —— token 的 iss 是對外網址,驗證時逐字比對。
"""

import logging
import time

import httpx
from authlib.integrations.starlette_client import OAuth
from fastapi import Request

from app.config import Settings

log = logging.getLogger(__name__)

# 驗 id_token 的時鐘容忍(契約 §3.3:±30 秒)
LEEWAY_SECONDS = 30
# access token 到期前多少秒就先續期:避免剛好在請求途中過期
REFRESH_MARGIN_SECONDS = 15


def endpoints(settings: Settings) -> dict[str, str]:
    issuer = settings.oidc_issuer.rstrip("/")
    internal = (settings.oidc_internal_base or issuer).rstrip("/")
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/protocol/openid-connect/auth",
        "end_session_endpoint": f"{issuer}/protocol/openid-connect/logout",
        "token_endpoint": f"{internal}/protocol/openid-connect/token",
        "jwks_uri": f"{internal}/protocol/openid-connect/certs",
    }


def build_oauth(settings: Settings) -> OAuth | None:
    if not settings.oidc_issuer:
        return None
    ep = endpoints(settings)
    oauth = OAuth()
    # register 的多餘參數會成為 server metadata(issuer、jwks_uri、end_session_endpoint)
    oauth.register(
        name="keycloak",
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret,
        authorize_url=ep["authorization_endpoint"],
        access_token_url=ep["token_endpoint"],
        client_kwargs={"scope": "openid profile email", "code_challenge_method": "S256"},
        **ep,
    )
    return oauth


def user_from_claims(claims: dict) -> dict:
    """把 id_token 的 claims 轉成存進 session 的使用者資料。

    姓名優先用 portal 的 `name_zh` mapper(中文姓名),沒有就退回 name / 帳號。
    """
    return {
        "sub": claims["sub"],
        "name": claims.get("name_zh")
        or claims.get("name")
        or claims.get("preferred_username")
        or claims["sub"],
        "email": claims.get("email"),
        "username": claims.get("preferred_username"),
        "groups": list(claims.get("groups") or []),
    }


def store_tokens(session: dict, token: dict) -> None:
    """只存續期需要的東西:refresh token、access token 到期時間、登出用的 id_token。

    access token 本身不存:AppPulse 不拿它去呼叫任何 API。
    """
    session["refresh_token"] = token.get("refresh_token")
    session["access_expires_at"] = int(time.time()) + int(token.get("expires_in", 300))
    if token.get("id_token"):
        session["id_token"] = token["id_token"]


async def ensure_fresh(request: Request) -> bool:
    """必要時續期。回 False = 應登出(Keycloak 明確拒絕)。

    Keycloak 連不上(網路錯誤、5xx)時**不登出**,下次請求再試:
    IdP 短暫故障不該把所有人踢出去;帳號停用要等 IdP 回來才會生效,這是取捨。
    """
    session = request.session
    if session.get("auth") == "dev":
        return True
    expires_at = session.get("access_expires_at", 0)
    if time.time() < expires_at - REFRESH_MARGIN_SECONDS:
        return True
    refresh_token = session.get("refresh_token")
    if not refresh_token:
        return False

    settings: Settings = request.app.state.settings
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": settings.oidc_client_id,
        "client_secret": settings.oidc_client_secret,
    }
    transport = getattr(request.app.state, "oidc_transport", None)  # 測試注入假 Keycloak
    try:
        async with httpx.AsyncClient(transport=transport, timeout=5) as client:
            r = await client.post(endpoints(settings)["token_endpoint"], data=data)
    except httpx.HTTPError:
        log.warning("token refresh: keycloak unreachable")
        return True
    if r.status_code in (400, 401):
        log.info("token refresh rejected; logging out")
        return False
    if r.status_code != 200:
        log.warning("token refresh: unexpected status %s", r.status_code)
        return True
    store_tokens(session, r.json())
    return True
