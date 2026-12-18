"""應用程式工廠。

為什麼不用 FastAPI 的 `root_path`:gateway **不剝前綴**,請求進來的路徑本來就是
`/feedback/...`。`root_path` 的語意是「前綴已被代理剝掉」,兩者混用時
Starlette 的路由比對與 url_for 會出現前綴重複或遺失。這裡改成把所有路由
明確掛在 `base_path` 底下,路徑在程式裡看得到、測試也直接打完整路徑。
"""

from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import __version__
from app.config import Settings
from app.db import make_engine
from app.routes import health, pages

HERE = Path(__file__).resolve().parent

# 零外部資源(設計計畫書 §7):只允許同源。
# Quill 會寫 inline style(文字顏色、對齊),所以 style-src 要 'unsafe-inline';
# script 不放寬。
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


def create_app(settings: Settings | None = None) -> FastAPI:
    """建立 app。測試傳入自己的 Settings,正式環境讀環境變數。"""
    settings = settings or Settings()
    base = settings.base_path.rstrip("/")

    # 關掉自動文件頁:它們會掛在根路徑(不在 /feedback/ 底下),而且第一版沒有對外 API。
    app = FastAPI(title="AppPulse", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.engine = make_engine(settings.database_url)

    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals.update(base=base, version=__version__)
    app.state.templates = templates

    router = APIRouter(prefix=base)
    router.include_router(health.router)
    router.include_router(pages.router)
    app.include_router(router)

    app.mount(f"{base}/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.get(base, include_in_schema=False)
    def _add_slash() -> RedirectResponse:
        # /feedback → /feedback/:使用者手打網址常漏結尾斜線。
        return RedirectResponse(f"{base}/", status_code=308)

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    return app


# uvicorn 入口:`uvicorn app.main:app`
app = create_app()
