"""健康檢查:給 compose healthcheck、gateway 冒煙與部署檢查用。"""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import __version__
from app.db import ping

router = APIRouter()
log = logging.getLogger(__name__)


@router.get("/healthz")
def healthz(request: Request) -> JSONResponse:
    """回 {"status", "version", "db"}。

    DB 連不上回 503 —— 否則部署檢查會把「容器起來了但沒接上 DB」當成健康。
    🔴 回應裡不放例外訊息:它可能含 DB 主機與帳號,而 healthz 經 gateway 對外可見。
    """
    if ping(request.app.state.engine):
        return JSONResponse({"status": "ok", "version": __version__, "db": "ok"})
    log.warning("healthz: database unreachable")
    return JSONResponse({"status": "error", "version": __version__, "db": "error"}, status_code=503)
