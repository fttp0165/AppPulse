"""使用者看得到的頁面(M0 只有佔位首頁)。"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    """首頁。M1 會換成「新增回報 + 我送出的回報」。"""
    return request.app.state.templates.TemplateResponse(request, "index.html")
