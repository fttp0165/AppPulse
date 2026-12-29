"""回報人的頁面:新增回報、我送出的回報、單筆頁與留言、附件下載。"""

import logging
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.orm import selectinload

from app import labels, people, sanitize, tickets, uploads
from app.models import CLOSED_STATUSES, KINDS, STATUSES, App, Attachment, Ticket, TicketMessage
from app.security import User, require_user, verify_csrf

router = APIRouter()
log = logging.getLogger(__name__)

TITLE_MAX = 100
COMMENT_MAX = 5000
REASON_MAX = 1000
# UI-2:首頁分頁與展開用的參數。只收這兩種形狀,其他一律當沒給 —— 它們會被放回轉址網址與頁面裡
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
CODE_RE = re.compile(r"^FB-\d{6}$")


def get_db(request: Request):
    with DBSession(request.app.state.engine) as db:
        yield db


def _render(request: Request, name: str, status: int = 200, **ctx) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(request, name, ctx, status_code=status)


def _home(
    request, db, user, *, form=None, errors=None, status=200, app_slug=None, source=None, sys="", open_code=""
):
    """首頁:回報表單 + 我送出的回報(依系統分頁,UI-2)。

    sys = 目前的分頁(系統 slug);不在我的分頁裡就當「全部」。open_code = 要預先展開的那一筆(回覆後回來時用)。
    """
    form = form or {
        "app": app_slug or "",
        "kind": "bug",
        "title": "",
        "body_html": "",
        "source_url": source or "",
    }
    apps = tickets.reportable_apps(db, user, keep=form.get("app") or None)
    rows = tickets.my_tickets(db, user)
    tabs = tickets.tabs_for(rows)
    if sys not in {t.slug for t in tabs}:
        sys = ""
    shown = [r for r in rows if r.ticket.app_slug == sys] if sys else rows
    return _render(
        request,
        "index.html",
        status,
        user=user,
        apps=apps,
        form=form,
        errors=errors or [],
        rows=shown,
        all_count=len(rows),
        tabs=tabs,
        sys=sys,
        open_code=open_code if CODE_RE.match(open_code or "") else "",
    )


@router.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    sys: str = "",
    open: str = "",  # noqa: A002 —— 網址參數名稱,與畫面上的「展開」對應
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    return _home(request, db, user, sys=sys, open_code=open)


@router.get("/new", response_class=HTMLResponse)
def new(
    request: Request,
    app: str | None = None,
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    # 各 App 的連結可帶 from=目前網址(`from` 是 Python 保留字,直接讀 query);
    # 沒帶就用 Referer(同站導覽時瀏覽器會送)
    from_ = request.query_params.get("from") or request.headers.get("referer")
    app_row = db.get(App, app) if app else None
    if app_row is None or not app_row.is_active:
        return _home(request, db, user)
    source = tickets.normalize_source(request.app.state.settings.public_url, app_row, from_)
    return _home(request, db, user, app_slug=app_row.slug, source=source)


@router.post("/tickets", dependencies=[Depends(verify_csrf)])
async def create_ticket(
    request: Request,
    app: str = Form(""),
    kind: str = Form(""),
    title: str = Form(""),
    body_html: str = Form(""),
    source_url: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    settings = request.app.state.settings
    title = title.strip()
    body = sanitize.clean_rich_html(body_html)
    form = {"app": app, "kind": kind, "title": title, "body_html": body, "source_url": source_url}
    errors = []

    app_row = db.get(App, app) if app else None
    if app_row is None or not app_row.is_active:
        errors.append("請選擇系統")
    if kind not in KINDS:
        errors.append("請選擇類型")
    if not title:
        errors.append("請填標題")
    elif len(title) > TITLE_MAX:
        errors.append(f"標題最多 {TITLE_MAX} 字")
    if not sanitize.plain_text(body):
        errors.append("請填詳細說明")
    try:
        valid_files = await uploads.validate(files)
    except uploads.UploadError as exc:
        errors.append(str(exc))
        valid_files = []
    if errors:
        return _home(request, db, user, form=form, errors=errors, status=400)

    ticket = Ticket(
        app_slug=app_row.slug,
        kind=kind,
        title=title,
        body_html=body,
        reporter_sub=user.sub,
        reporter_name=user.name,
        reporter_email=user.email,
        # 隱藏欄位也可能被竄改:再驗一次
        source_url=tickets.normalize_source(settings.public_url, app_row, source_url),
        user_agent=(request.headers.get("user-agent") or "")[:300] or None,
    )
    db.add(ticket)
    db.flush()  # 取得 id
    for f in valid_files:
        key = uploads.store(settings.upload_dir, f.data)
        db.add(
            Attachment(
                ticket_id=ticket.id,
                filename=f.filename,
                mime=f.mime,
                size=len(f.data),
                sha256=f.sha256,
                storage_key=key,
                uploader_sub=user.sub,
            )
        )
    tickets.mark_read(db, ticket.id, user.sub)
    db.commit()
    log.info("ticket created id=%s app=%s by sub=%s", ticket.id, ticket.app_slug, user.sub)
    return RedirectResponse(f"{settings.base_path}/t/{ticket.code}?created=1", status_code=303)


def _load_visible(db: DBSession, code: str, user: User) -> Ticket:
    """取一筆回報;不存在或沒權限一律 404 —— 不讓人藉由 403 / 404 的差別猜出別人的編號存在。"""
    ticket_id = tickets.parse_code(code)
    ticket = (
        db.scalar(
            select(Ticket)
            .where(Ticket.id == ticket_id)
            .options(
                selectinload(Ticket.messages), selectinload(Ticket.attachments), selectinload(Ticket.app)
            )
        )
        if ticket_id
        else None
    )
    if ticket is None or not tickets.can_view(db, ticket, user):
        raise HTTPException(status_code=404, detail="找不到這筆回報")
    return ticket


def _ticket_page(request, db, user, ticket, status=200, **extra):
    """單筆頁。能處理的人多看到:內部備註、處理區塊、回報人聯絡資訊與瀏覽器。"""
    manager = tickets.can_manage(db, ticket, user)
    messages = [m for m in ticket.messages if manager or not m.is_internal]
    return _render(
        request,
        "ticket.html",
        status,
        user=user,
        t=ticket,
        messages=messages,
        manager=manager,
        statuses=STATUSES,
        **extra,
    )


@router.get("/t/{code}", response_class=HTMLResponse)
def show_ticket(
    request: Request,
    code: str,
    created: int = 0,
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    ticket = _load_visible(db, code, user)
    tickets.mark_read(db, ticket.id, user.sub)
    db.commit()
    return _ticket_page(request, db, user, ticket, created=bool(created))


@router.post("/t/{code}/messages", dependencies=[Depends(verify_csrf)])
def add_message(
    request: Request,
    code: str,
    body: str = Form(""),
    internal: bool = Form(False),
    back: str = Form(""),
    sys: str = Form(""),
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    ticket = _load_visible(db, code, user)
    base = request.app.state.settings.base_path
    manager = tickets.can_manage(db, ticket, user)
    # 內部備註只有能處理的人能寫;回報人送來的 internal 旗標直接忽略(否則他自己的留言會被藏起來)
    internal = internal and manager
    text = body.strip()
    if not text or len(text) > COMMENT_MAX:
        error = "請輸入留言" if not text else f"留言最多 {COMMENT_MAX} 字"
        return _ticket_page(request, db, user, ticket, 400, error=error, body=body)

    db.add(
        TicketMessage(
            ticket_id=ticket.id,
            author_sub=user.sub,
            author_name=user.name,
            body_html=sanitize.text_to_html(text),
            is_internal=internal,
        )
    )
    is_reporter = ticket.reporter_sub == user.sub
    # 回報人在結案後再留言 = 問題還在:自動回到處理中(設計計畫書 §3.3)
    if is_reporter and ticket.status in CLOSED_STATUSES:
        _change_status(db, ticket, user, "in_progress", note="回報人再次留言,狀態改回「處理中」")
    # 處理人第一次公開回覆 = 已經在處理:新回報 → 處理中。內部備註不算(回報人看不到)
    elif manager and not is_reporter and not internal and ticket.status == "new":
        _change_status(db, ticket, user, "in_progress")
    db.flush()
    tickets.mark_read(db, ticket.id, user.sub)
    db.commit()
    if back == "home":
        # UI-2:從首頁展開處回覆 → 回到同一個分頁、那一筆保持展開。
        # sys 只收 slug 的形狀:它會被放進 Location,不能讓外部網址或換行字元混進來
        query = f"sys={sys}&" if SLUG_RE.match(sys) else ""
        return RedirectResponse(f"{base}/?{query}open={ticket.code}#{ticket.code}", status_code=303)
    return RedirectResponse(f"{base}/t/{ticket.code}#messages", status_code=303)


@router.post("/t/{code}/read", dependencies=[Depends(verify_csrf)])
def mark_ticket_read(
    code: str, user: User = Depends(require_user), db: DBSession = Depends(get_db)
) -> Response:
    """首頁展開一筆 = 看過了:清掉「新回覆」徽章(UI-2)。

    與單筆頁同一套可見性:看不到的回報一律 404(不洩漏編號存在與否)。
    """
    ticket = _load_visible(db, code, user)
    tickets.mark_read(db, ticket.id, user.sub)
    db.commit()
    return Response(status_code=204)


def _change_status(db, ticket, user, new_status, *, reason=None, note=None):
    """改狀態:寫狀態紀錄(對話串裡看得到)+ 稽核紀錄。"""
    old = ticket.status
    ticket.status = new_status
    if new_status == "wontfix" or reason:
        ticket.status_reason = reason
    elif new_status != "done":
        ticket.status_reason = None
    label = labels.STATUS_LABELS[new_status]
    body = note or f"狀態改為「{label}」"
    if reason:
        body += f":{sanitize.text_to_html(reason)}"
    db.add(
        TicketMessage(
            ticket_id=ticket.id, kind="status", author_sub=user.sub, author_name=user.name, body_html=body
        )
    )
    people.audit(db, user.sub, "status_change", ticket.code, old=old, new=new_status)


@router.post("/t/{code}/status", dependencies=[Depends(verify_csrf)])
def set_status(
    request: Request,
    code: str,
    status: str = Form(""),
    reason: str = Form(""),
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    ticket = _load_visible(db, code, user)  # 看不到的一律 404(別的系統的處理人也是)
    if not tickets.can_manage(db, ticket, user):
        # 看得到但不能處理 = 回報人本人。他知道這筆存在,回 403 沒有洩漏任何東西
        raise HTTPException(status_code=403, detail="只有處理人可以改狀態")
    reason = reason.strip()
    error = None
    if status not in STATUSES:
        error = "請選擇狀態"
    elif status == "wontfix" and not reason:
        error = "「不處理」要寫理由,回報人會看到"
    elif len(reason) > REASON_MAX:
        error = f"理由最多 {REASON_MAX} 字"
    if error:
        return _ticket_page(request, db, user, ticket, 400, status_error=error)
    if status != ticket.status or (reason and reason != ticket.status_reason):
        _change_status(db, ticket, user, status, reason=reason or None)
        tickets.mark_read(db, ticket.id, user.sub)
        db.commit()
    return RedirectResponse(f"{request.app.state.settings.base_path}/t/{ticket.code}", status_code=303)


@router.get("/manage/", response_class=HTMLResponse)
def manage(
    request: Request,
    app: str = "",
    status: str = "open",
    kind: str = "",
    q: str = "",
    page: int = 1,
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    """處理人清單:我負責的系統的回報(管理員看全部)。"""
    if not (user.is_admin or user.is_handler):
        raise HTTPException(status_code=403, detail="你目前沒有負責的系統;需要的話請找平台管理員指定")
    if status not in ("open", "all", *STATUSES):
        status = "open"
    if kind not in KINDS:
        kind = ""
    q = q.strip()[:100]
    rows, total = tickets.manage_tickets(
        db, user, app=app or None, status=status, kind=kind or None, q=q or None, page=max(page, 1)
    )
    scope = tickets.manage_scope(db, user)
    apps = [a for a in tickets.active_apps(db) if scope is None or a.slug in scope]
    pages = max((total + tickets.PAGE_SIZE - 1) // tickets.PAGE_SIZE, 1)
    return _render(
        request,
        "manage.html",
        user=user,
        rows=rows,
        total=total,
        apps=apps,
        filters={"app": app, "status": status, "kind": kind, "q": q},
        page=max(page, 1),
        pages=pages,
        statuses=STATUSES,
    )


@router.get("/attachments/{attachment_id}")
def download(
    request: Request,
    attachment_id: int,
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    att = db.get(Attachment, attachment_id)
    if att is None or not tickets.can_view(db, att.ticket, user):
        raise HTTPException(status_code=404, detail="找不到附件")
    path = uploads.path_for(request.app.state.settings.upload_dir, att.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="附件檔案遺失")
    # 圖片直接顯示(方便看截圖),其他一律下載;檔名用 RFC 5987 編碼支援中文
    disposition = "inline" if att.mime in uploads.INLINE_TYPES else "attachment"
    headers = {
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(att.filename)}",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cache-Control": "private, no-store",
    }
    return FileResponse(path, media_type=att.mime, headers=headers)


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return _render(request, "help.html")
