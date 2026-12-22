"""統計儀表板路由(M4a)。權限與 /manage/ 相同:平台管理員看全部、處理人看自己負責的系統。"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session as DBSession

from app import stats, tickets
from app.models import STATUSES
from app.routes.tickets import _render, get_db
from app.security import User, require_user

router = APIRouter()


@router.get("/stats/", response_class=HTMLResponse)
def stats_page(
    request: Request,
    app: str = "",
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    if not (user.is_admin or user.is_handler):
        raise HTTPException(status_code=403, detail="你目前沒有負責的系統;需要的話請找平台管理員指定")
    scope = tickets.manage_scope(db, user)
    apps = [a for a in tickets.active_apps(db) if scope is None or a.slug in scope]
    # 選單裡沒有的系統一律當「全部」:處理人手打別人的 slug 不會被回顯成已選
    if app not in {a.slug for a in apps}:
        app = ""
    result = stats.compute(db, scope=scope, app=app or None, now=datetime.now(UTC))
    return _render(
        request,
        "stats.html",
        user=user,
        apps=apps,
        app=app,
        stats=result,
        chart=stats.trend_svg(result.weeks),
        statuses=STATUSES,
    )
