"""平台管理員:維護可回報的系統清單與各系統處理人(設計計畫書 §2、§8 M2)。

只有 /svc/apppulse-admin 群組能進;每一筆異動都寫稽核紀錄。
"""

import re

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.orm import selectinload

from app import people
from app.models import App, AppHandler, KnownUser
from app.routes.tickets import _render, get_db
from app.security import User, require_admin, verify_csrf

router = APIRouter(prefix="/admin")

# slug 會出現在網址與 ?app= 參數:只收小寫英數與連字號,免得要處理跳脫
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
# 掛載路徑:/ 開頭、/ 結尾(驗證來源網址時用前綴比對,沒有結尾斜線 /rf 會吃到 /rfwo)
PATH_RE = re.compile(r"^/([A-Za-z0-9._-]+/)*$")
NAME_MAX = 60
PATH_MAX = 80
# UI-4:Keycloak 群組完整路徑(/svc/rfwo)。只收英數、底線、連字號、點與斜線:它會被放回頁面的 value 屬性
GROUP_RE = re.compile(r"^(/[A-Za-z0-9._-]+)+$")
GROUP_MAX = 100


def _page(request, db, user, status=200, **extra):
    apps = db.scalars(
        select(App)
        .options(selectinload(App.handlers).selectinload(AppHandler.user))
        .order_by(App.sort_order, App.slug)
    ).all()
    known = db.scalars(select(KnownUser).order_by(KnownUser.name)).all()
    return _render(request, "admin_apps.html", status, user=user, apps=apps, known=known, **extra)


def _validate(
    name_zh: str, base_path: str, sort_order: str, required_group: str = ""
) -> tuple[dict, str | None]:
    name_zh, base_path, group = name_zh.strip(), base_path.strip(), required_group.strip()
    if group and (len(group) > GROUP_MAX or not GROUP_RE.fullmatch(group)):
        return {}, "需要的群組要寫完整路徑,例如 /svc/rfwo(空白 = 所有人都看得到)"
    if not name_zh or len(name_zh) > NAME_MAX:
        return {}, f"系統名稱必填,最多 {NAME_MAX} 字"
    if len(base_path) > PATH_MAX or not PATH_RE.fullmatch(base_path):
        return {}, "掛載路徑要以 / 開頭、以 / 結尾,例如 /rfwo/"
    try:
        order = int(sort_order)
    except ValueError:
        return {}, "排序要填數字"
    return {
        "name_zh": name_zh,
        "base_path": base_path,
        "sort_order": order,
        "required_group": group or None,
    }, None


@router.get("/apps", response_class=HTMLResponse)
def apps_page(request: Request, user: User = Depends(require_admin), db: DBSession = Depends(get_db)):
    return _page(request, db, user)


@router.post("/apps", dependencies=[Depends(verify_csrf)])
def create_app(
    request: Request,
    slug: str = Form(""),
    name_zh: str = Form(""),
    base_path: str = Form(""),
    sort_order: str = Form("100"),
    required_group: str = Form(""),
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    slug = slug.strip()
    values, error = _validate(name_zh, base_path, sort_order, required_group)
    if not SLUG_RE.fullmatch(slug):
        error = "代號只能用小寫英文、數字、連字號,最多 40 字"
    elif error is None and db.get(App, slug) is not None:
        error = f"代號「{slug}」已經有了"
    if error:
        return _page(request, db, user, 400, error=error)
    db.add(App(slug=slug, is_active=True, **values))
    people.audit(db, user.sub, "app_create", slug, **values)
    db.commit()
    return RedirectResponse(f"{request.app.state.settings.base_path}/admin/apps", status_code=303)


@router.post("/apps/{slug}", dependencies=[Depends(verify_csrf)])
def update_app(
    request: Request,
    slug: str,
    name_zh: str = Form(""),
    base_path: str = Form(""),
    sort_order: str = Form("100"),
    is_active: bool = Form(False),  # 沒勾 = 停用。停用只是不出現在下拉選單,舊回報照常可看可處理
    required_group: str = Form(""),
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    app_row = db.get(App, slug)
    if app_row is None:
        raise HTTPException(status_code=404, detail="找不到這個系統")
    values, error = _validate(name_zh, base_path, sort_order, required_group)
    if error:
        return _page(request, db, user, 400, error=error)
    values["is_active"] = is_active
    changed = {k: v for k, v in values.items() if getattr(app_row, k) != v}
    if changed:
        for k, v in changed.items():
            setattr(app_row, k, v)
        people.audit(db, user.sub, "app_update", slug, **changed)
        db.commit()
    return RedirectResponse(f"{request.app.state.settings.base_path}/admin/apps", status_code=303)


@router.post("/apps/{slug}/handlers", dependencies=[Depends(verify_csrf)])
def add_handler(
    request: Request,
    slug: str,
    user_sub: str = Form(""),
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    if db.get(App, slug) is None:
        raise HTTPException(status_code=404, detail="找不到這個系統")
    target = db.get(KnownUser, user_sub.strip())
    if target is None:
        # 只能從登入過的人挑:確保 sub 是真的 Keycloak 帳號,不是打錯字
        return _page(request, db, user, 400, error="這個人還沒有登入過 AppPulse,請他先登入一次再指定")
    if db.get(AppHandler, (slug, target.sub)) is None:
        db.add(AppHandler(app_slug=slug, user_sub=target.sub, created_by_sub=user.sub))
        people.audit(db, user.sub, "handler_add", slug, user_sub=target.sub, name=target.name)
        db.commit()
    return RedirectResponse(f"{request.app.state.settings.base_path}/admin/apps", status_code=303)


@router.post("/apps/{slug}/handlers/{user_sub}/delete", dependencies=[Depends(verify_csrf)])
def remove_handler(
    request: Request,
    slug: str,
    user_sub: str,
    user: User = Depends(require_admin),
    db: DBSession = Depends(get_db),
):
    row = db.get(AppHandler, (slug, user_sub))
    if row is not None:
        db.delete(row)
        people.audit(db, user.sub, "handler_remove", slug, user_sub=user_sub)
        db.commit()
    return RedirectResponse(f"{request.app.state.settings.base_path}/admin/apps", status_code=303)
