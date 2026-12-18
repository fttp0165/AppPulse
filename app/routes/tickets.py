"""回報人的頁面:新增回報、我送出的回報、單筆頁與留言、附件下載。"""

import logging
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.orm import selectinload

from app import sanitize, tickets, uploads
from app.models import CLOSED_STATUSES, KINDS, App, Attachment, Ticket, TicketMessage
from app.security import User, require_user, verify_csrf

router = APIRouter()
log = logging.getLogger(__name__)

TITLE_MAX = 100
COMMENT_MAX = 5000


def get_db(request: Request):
    with DBSession(request.app.state.engine) as db:
        yield db


def _render(request: Request, name: str, status: int = 200, **ctx) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(request, name, ctx, status_code=status)


def _home(request, db, user, *, form=None, errors=None, status=200, app_slug=None, source=None):
    apps = tickets.active_apps(db)
    form = form or {
        "app": app_slug or "",
        "kind": "bug",
        "title": "",
        "body_html": "",
        "source_url": source or "",
    }
    return _render(
        request,
        "index.html",
        status,
        user=user,
        apps=apps,
        form=form,
        errors=errors or [],
        rows=tickets.my_tickets(db, user),
    )


@router.get("/", response_class=HTMLResponse)
def index(request: Request, user: User = Depends(require_user), db: DBSession = Depends(get_db)):
    return _home(request, db, user)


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
    if ticket is None or not tickets.can_view(ticket, user):
        raise HTTPException(status_code=404, detail="找不到這筆回報")
    return ticket


@router.get("/t/{code}", response_class=HTMLResponse)
def show_ticket(
    request: Request,
    code: str,
    created: int = 0,
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    ticket = _load_visible(db, code, user)
    # 內部備註只有處理人看得到(M2);M1 先以管理員為準
    messages = [m for m in ticket.messages if user.is_admin or not m.is_internal]
    tickets.mark_read(db, ticket.id, user.sub)
    db.commit()
    return _render(request, "ticket.html", user=user, t=ticket, messages=messages, created=bool(created))


@router.post("/t/{code}/messages", dependencies=[Depends(verify_csrf)])
def add_message(
    request: Request,
    code: str,
    body: str = Form(""),
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    ticket = _load_visible(db, code, user)
    base = request.app.state.settings.base_path
    text = body.strip()
    if not text or len(text) > COMMENT_MAX:
        messages = [m for m in ticket.messages if user.is_admin or not m.is_internal]
        error = "請輸入留言" if not text else f"留言最多 {COMMENT_MAX} 字"
        return _render(
            request, "ticket.html", 400, user=user, t=ticket, messages=messages, error=error, body=body
        )

    db.add(
        TicketMessage(
            ticket_id=ticket.id,
            author_sub=user.sub,
            author_name=user.name,
            body_html=sanitize.text_to_html(text),
        )
    )
    # 回報人在結案後再留言 = 問題還在:自動回到處理中(設計計畫書 §3.3)
    if ticket.reporter_sub == user.sub and ticket.status in CLOSED_STATUSES:
        ticket.status = "in_progress"
        db.add(
            TicketMessage(
                ticket_id=ticket.id,
                kind="status",
                author_sub=user.sub,
                author_name=user.name,
                body_html="回報人再次留言,狀態改回「處理中」",
            )
        )
    db.flush()
    tickets.mark_read(db, ticket.id, user.sub)
    db.commit()
    return RedirectResponse(f"{base}/t/{ticket.code}#messages", status_code=303)


@router.get("/attachments/{attachment_id}")
def download(
    request: Request,
    attachment_id: int,
    user: User = Depends(require_user),
    db: DBSession = Depends(get_db),
):
    att = db.get(Attachment, attachment_id)
    if att is None or not tickets.can_view(att.ticket, user):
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
