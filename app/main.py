"""應用程式工廠。

為什麼不用 FastAPI 的 `root_path`:gateway **不剝前綴**,請求進來的路徑本來就是
`/feedback/...`。`root_path` 的語意是「前綴已被代理剝掉」,兩者混用時
Starlette 的路由比對與 url_for 會出現前綴重複或遺失。這裡改成把所有路由
明確掛在 `base_path` 底下,路徑在程式裡看得到、測試也直接打完整路徑。
"""

from datetime import timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import __version__, labels, oidc
from app.config import Settings
from app.db import make_engine
from app.routes import admin, auth, health, stats, tickets
from app.security import LoginRequired, csrf_token
from app.sessions import SessionMiddleware

HERE = Path(__file__).resolve().parent

# 零外部資源(設計計畫書 §7):只允許同源。
# Quill 會寫 inline style(文字顏色),所以 style-src 要 'unsafe-inline';script 不放寬。
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)

# 台灣沒有日光節約時間,固定 +8 即可;不依賴容器內有沒有 tzdata
TW = timezone(timedelta(hours=8), "UTC+8")


def _tw(value, fmt="%Y/%m/%d %H:%M"):
    return value.astimezone(TW).strftime(fmt) if value else ""


def create_app(settings: Settings | None = None) -> FastAPI:
    """建立 app。測試傳入自己的 Settings,正式環境讀環境變數。"""
    settings = settings or Settings()
    # 🔴 假登入與真 SSO 同時開 = 任何人都能自稱任何人。寧可起不來。
    if settings.dev_login and settings.oidc_issuer:
        raise RuntimeError("APPPULSE_DEV_LOGIN 不得與 APPPULSE_OIDC_ISSUER 同時設定")
    base = settings.base_path.rstrip("/")

    # 關掉自動文件頁:它們會掛在根路徑(不在 /feedback/ 底下),而且第一版沒有對外 API。
    app = FastAPI(title="AppPulse", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)
    app.state.oauth = oidc.build_oauth(settings)

    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals.update(
        base=base,
        version=__version__,
        csrf_token=csrf_token,
        KIND_LABELS=labels.KIND_LABELS,
        STATUS_LABELS=labels.STATUS_LABELS,
        STATUS_BADGES=labels.STATUS_BADGES,
        dev_login=settings.dev_login,
    )
    templates.env.filters["tw"] = _tw
    app.state.templates = templates

    router = APIRouter(prefix=base)
    router.include_router(health.router)
    router.include_router(auth.router)
    router.include_router(tickets.router)
    router.include_router(admin.router)
    router.include_router(stats.router)
    app.include_router(router)

    app.mount(f"{base}/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.get(base, include_in_schema=False)
    def _add_slash() -> RedirectResponse:
        # /feedback → /feedback/:使用者手打網址常漏結尾斜線。
        return RedirectResponse(f"{base}/", status_code=308)

    @app.exception_handler(LoginRequired)
    async def _login_required(request: Request, exc: LoginRequired):
        # 登入後回到原本要去的頁面(GET 才帶;POST 的目標頁不能直接用 GET 重開)
        target = request.url.path
        if request.url.query:
            target += f"?{request.url.query}"
        if request.method != "GET":
            target = f"{base}/"
        return RedirectResponse(f"{base}/oidc/login?next={quote(target, safe='/')}", status_code=303)

    @app.exception_handler(HTTPException)
    async def _http_error(request: Request, exc: HTTPException):
        # 使用者看得到的錯誤一律是中文頁面,不是 JSON
        return templates.TemplateResponse(
            request, "error.html", {"message": exc.detail, "retry": False}, status_code=exc.status_code
        )

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    # 最後加 = 最外層:session 要包住所有路由與例外處理
    app.add_middleware(
        SessionMiddleware, base_path=base, hours=settings.session_hours, secure=settings.cookie_secure
    )
    return app


# uvicorn 入口:`uvicorn app.main:app`
app = create_app()
