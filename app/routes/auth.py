"""登入 / 登出 / front-channel logout / 開發用假登入。

路徑(向 portal 申請 client 時照這裡逐字登記,**都沒有結尾斜線**):
  redirect URI      {public_url}/feedback/oidc/callback
  post logout       {public_url}/feedback/logged-out
  front-channel     {public_url}/feedback/oidc/frontchannel-logout
"""

import logging
from urllib.parse import quote

from authlib.integrations.base_client import OAuthError
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app import oidc, people
from app.security import verify_csrf
from app.sessions import delete_sessions_by_oidc_sid

router = APIRouter()
log = logging.getLogger(__name__)


def safe_next(request: Request, value: str | None) -> str:
    """登入後要回去的地方:只接受本 App 底下的相對路徑,防開放轉址。"""
    base = request.app.state.settings.base_path.rstrip("/")
    if value and value.startswith(f"{base}/") and not value.startswith("//") and "\\" not in value:
        return value
    return f"{base}/"


def _render(request: Request, name: str, status: int = 200, **ctx) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(request, name, ctx, status_code=status)


@router.get("/oidc/login")
async def login(request: Request, next: str | None = None):
    settings = request.app.state.settings
    target = safe_next(request, next)
    if settings.dev_login:
        # next 要編碼:裡面的 & 不編碼會被當成 dev-login 自己的參數,from= 就掉了
        return RedirectResponse(f"{settings.base_path}/dev-login?next={quote(target)}", status_code=303)
    oauth = request.app.state.oauth
    if oauth is None:
        return _render(request, "error.html", 503, message="尚未設定單一登入(SSO),請聯絡系統管理員。")
    request.session["login_next"] = target
    redirect_uri = f"{settings.public_url}{settings.base_path}/oidc/callback"
    return await oauth.keycloak.authorize_redirect(request, redirect_uri)


@router.get("/oidc/callback")
async def callback(request: Request):
    oauth = request.app.state.oauth
    if oauth is None:
        return _render(request, "error.html", 503, message="尚未設定單一登入(SSO)。")
    try:
        token = await oauth.keycloak.authorize_access_token(request, leeway=oidc.LEEWAY_SECONDS)
    except OAuthError as exc:
        # 最常見:state 不符(使用者按了上一頁、或開了兩個登入分頁)。讓他重來即可。
        log.info("oidc callback failed: %s", exc.error)
        return _render(request, "error.html", 400, message="登入沒有完成,請再試一次。", retry=True)
    claims = token.get("userinfo") or {}
    if not claims.get("sub"):
        return _render(request, "error.html", 400, message="登入資訊不完整,請再試一次。", retry=True)

    target = safe_next(request, request.session.get("login_next"))
    session = request.session
    session.clear()
    session.rotate()  # 換新的 session id,防 session fixation
    session["user"] = oidc.user_from_claims(claims)
    session["oidc_sid"] = claims.get("sid")
    session["auth"] = "oidc"
    oidc.store_tokens(session, token)
    people.record_login(request.app.state.engine, session["user"])
    return RedirectResponse(target, status_code=303)


@router.post("/oidc/logout", dependencies=[Depends(verify_csrf)])
async def logout(request: Request):
    """本地登出,再導去 Keycloak 結束 SSO session(否則下一次點登入會直接登回來)。"""
    settings = request.app.state.settings
    id_token = request.session.get("id_token")
    request.session.clear()
    after = f"{settings.public_url}{settings.base_path}/logged-out"
    oauth = request.app.state.oauth
    if oauth is None or not id_token:
        return RedirectResponse(f"{settings.base_path}/logged-out", status_code=303)
    return await oauth.keycloak.logout_redirect(
        request, post_logout_redirect_uri=after, id_token_hint=id_token
    )


@router.get("/logged-out", response_class=HTMLResponse)
async def logged_out(request: Request):
    return _render(request, "logged_out.html")


@router.get("/oidc/frontchannel-logout")
async def frontchannel_logout(request: Request, sid: str | None = None, iss: str | None = None):
    """Keycloak 登出時以 iframe 呼叫(契約 §10.3)。

    - 免認證、冪等、回 204。
    - 🔴 只准刪 session:被任意第三方呼叫的最壞後果必須是「使用者被登出」。
    - 帶 sid:刪掉同一個 Keycloak session 的所有本地 session(含別的分頁、別的裝置的同一次登入)。
      iss 不符就不信 sid(那不是我們的 IdP 發的),只清這個瀏覽器自己的 cookie。
    """
    settings = request.app.state.settings
    if sid and (not iss or iss.rstrip("/") == settings.oidc_issuer.rstrip("/")):
        delete_sessions_by_oidc_sid(request.app.state.engine, sid)
    if request.session:
        request.session.clear()
    response = Response(status_code=204)
    # 這個回應要能被 Keycloak 的登出頁(同站)以 iframe 載入
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'self'"
    response.headers["Cache-Control"] = "no-store"
    return response


# ── 開發用假登入(APPPULSE_DEV_LOGIN=true 才存在)────────────────────────


@router.get("/dev-login", response_class=HTMLResponse, include_in_schema=False)
async def dev_login_form(request: Request, next: str | None = None):
    if not request.app.state.settings.dev_login:
        return Response(status_code=404)
    return _render(request, "dev_login.html", next=safe_next(request, next))


@router.post("/dev-login", include_in_schema=False, dependencies=[Depends(verify_csrf)])
async def dev_login(
    request: Request,
    sub: str = Form(...),
    name: str = Form(...),
    admin: bool = Form(False),
    groups: str = Form(""),  # UI-4:一行一個群組路徑,模擬 token 的 groups(只有開發模式有這一頁)
    next: str = Form(""),
):
    settings = request.app.state.settings
    if not settings.dev_login:
        return Response(status_code=404)
    session = request.session
    session.clear()
    session.rotate()
    session["auth"] = "dev"
    session["user"] = {
        "sub": sub.strip()[:64],
        "name": name.strip()[:100] or sub,
        "email": None,
        "username": sub.strip()[:64],
        "groups": ([settings.admin_group] if admin else [])
        + [g.strip()[:100] for g in groups.splitlines() if g.strip()][:50],
    }
    people.record_login(request.app.state.engine, session["user"])
    return RedirectResponse(safe_next(request, next), status_code=303)
