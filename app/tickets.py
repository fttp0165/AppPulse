"""回報的查詢與權限(畫面無關的邏輯放這裡,路由只負責收參數與算繪)。"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DBSession
from sqlalchemy.orm import selectinload

from app import people
from app.models import App, Ticket, TicketMessage, TicketRead
from app.security import User

CODE_RE = re.compile(r"FB-(\d{6,9})")


def parse_code(code: str) -> int | None:
    m = CODE_RE.fullmatch(code)
    return int(m.group(1)) if m else None


def can_manage(db: DBSession, ticket: Ticket, user: User) -> bool:
    """能處理(改狀態、回覆、看內部備註):平台管理員,或該系統的處理人。

    🔴 一律比 sub,不比姓名或 email(同名同姓、改名都會出錯)。
    處理人指派每次從資料庫讀:管理員移除後立即失效。
    """
    return user.is_admin or ticket.app_slug in people.handled_slugs(db, user.sub)


def can_view(db: DBSession, ticket: Ticket, user: User) -> bool:
    """能看:回報人本人,或能處理的人。"""
    return ticket.reporter_sub == user.sub or can_manage(db, ticket, user)


def active_apps(db: DBSession) -> list[App]:
    return list(db.scalars(select(App).where(App.is_active).order_by(App.sort_order, App.slug)))


def reportable_apps(db: DBSession, user: User, keep: str | None = None) -> list[App]:
    """回報表單下拉選單要列的系統(UI-4)。

    - 管理員、處理人:全部(他們要能替別人轉單、也要看得到所有系統)。
    - 其他人:不設群組的系統 + 自己 token groups 裡有那個群組的系統。
    - keep:從某系統連過來(?app=)或送出失敗回到表單時已選的系統,一律保留 ——
      人都從那個系統點過來了,不能因為群組資料不齊就讓他回報不了。
    """
    apps = active_apps(db)
    if user.is_admin or user.is_handler:
        return apps
    groups = set(user.groups)
    return [a for a in apps if a.required_group is None or a.required_group in groups or a.slug == keep]


def normalize_source(public_url: str, app: App, value: str | None) -> str | None:
    """來源網址:只收本站、且路徑在該系統底下的網址,其餘丟掉。

    這個網址會顯示給處理人點,不檢查就能被拿來塞釣魚連結。
    """
    if not value:
        return None
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    site = urlsplit(public_url)
    if parts.scheme or parts.netloc:
        if parts.scheme != site.scheme or parts.netloc != site.netloc:
            return None
    path = parts.path or "/"
    if not path.startswith("/") or path.startswith("//") or not path.startswith(app.base_path):
        return None
    query = f"?{parts.query}" if parts.query else ""
    return f"{public_url}{path}{query}"[:500]


@dataclass
class TicketRow:
    """「我送出的回報」一列。"""

    ticket: Ticket
    comment_count: int
    has_new_reply: bool
    # UI-2:首頁展開時顯示的對話。🔴 已濾掉內部備註 —— 這一列是給回報人看的
    messages: list[TicketMessage]


@dataclass
class Tab:
    """「我送出的回報」的一個系統分頁。"""

    slug: str
    name: str
    count: int


def tabs_for(rows: list["TicketRow"]) -> list[Tab]:
    """我回報過的系統,依系統清單的排序;沒回報過的系統不出分頁(避免一排空分頁)。"""
    seen: dict[str, tuple[App, int]] = {}
    for r in rows:
        app, n = seen.get(r.ticket.app_slug, (r.ticket.app, 0))
        seen[r.ticket.app_slug] = (app, n + 1)
    ordered = sorted(seen.values(), key=lambda x: (x[0].sort_order, x[0].slug))
    return [Tab(slug=a.slug, name=a.name_zh, count=n) for a, n in ordered]


def my_tickets(db: DBSession, user: User) -> list[TicketRow]:
    """使用者自己的回報,新的在前,附對話數與「新回覆」旗標。

    新回覆 = 有**別人**留的(非內部)留言,晚於我最後一次打開這筆的時間;
    從沒打開過就和建立時間比。
    """
    visible = and_(
        TicketMessage.ticket_id == Ticket.id,
        TicketMessage.kind == "comment",
        TicketMessage.is_internal.is_(False),
    )
    comment_count = select(func.count()).where(visible).correlate(Ticket).scalar_subquery()
    last_read = (
        select(TicketRead.last_read_at)
        .where(TicketRead.ticket_id == Ticket.id, TicketRead.user_sub == user.sub)
        .correlate(Ticket)
        .scalar_subquery()
    )
    latest_other = (
        select(func.max(TicketMessage.created_at))
        .where(visible, TicketMessage.author_sub != user.sub)
        .correlate(Ticket)
        .scalar_subquery()
    )
    rows = db.execute(
        select(Ticket, comment_count, latest_other, last_read)
        .where(Ticket.reporter_sub == user.sub)
        .order_by(Ticket.id.desc())
        .limit(200)
        # 首頁要展開每一筆(說明、附件、對話),一次撈齊,不要每列各查一次
        .options(selectinload(Ticket.messages), selectinload(Ticket.attachments), selectinload(Ticket.app))
    ).all()
    return [
        TicketRow(
            ticket=t,
            comment_count=count,
            has_new_reply=latest is not None and (read is None or latest > read),
            messages=[m for m in t.messages if not m.is_internal],
        )
        for t, count, latest, read in rows
    ]


def mark_read(db: DBSession, ticket_id: int, user_sub: str) -> None:
    stmt = insert(TicketRead).values(ticket_id=ticket_id, user_sub=user_sub, last_read_at=datetime.now(UTC))
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["ticket_id", "user_sub"], set_={"last_read_at": stmt.excluded.last_read_at}
        )
    )


OPEN_STATUSES = ("new", "in_progress")
PAGE_SIZE = 50


@dataclass
class ManageRow:
    ticket: Ticket
    comment_count: int
    unread: bool  # 有我沒看過的動態(新回報,或別人的新留言)


def manage_scope(db: DBSession, user: User) -> list[str] | None:
    """處理人看得到哪些系統;None = 全部(平台管理員)。"""
    if user.is_admin:
        return None
    return sorted(people.handled_slugs(db, user.sub))


def manage_tickets(
    db: DBSession,
    user: User,
    *,
    app: str | None,
    status: str,
    kind: str | None,
    q: str | None,
    page: int,
) -> tuple[list[ManageRow], int]:
    """處理人清單。回傳(這一頁, 總筆數)。

    篩選條件全部疊在「我負責的系統」之上:帶 app=別人的系統也只會得到空清單。
    """
    scope = manage_scope(db, user)
    conds = []
    if scope is not None:
        conds.append(Ticket.app_slug.in_(scope))
    if app:
        conds.append(Ticket.app_slug == app)
    if status == "open":
        conds.append(Ticket.status.in_(OPEN_STATUSES))
    elif status != "all":
        conds.append(Ticket.status == status)
    if kind:
        conds.append(Ticket.kind == kind)
    if q:
        # 參數化的 ILIKE;跳脫萬用字元,使用者打 % 不會變成「全部」
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conds.append(Ticket.title.ilike(pattern, escape="\\"))

    public = and_(
        TicketMessage.ticket_id == Ticket.id,
        TicketMessage.kind == "comment",
        TicketMessage.is_internal.is_(False),
    )
    comment_count = select(func.count()).where(public).correlate(Ticket).scalar_subquery()
    last_read = (
        select(TicketRead.last_read_at)
        .where(TicketRead.ticket_id == Ticket.id, TicketRead.user_sub == user.sub)
        .correlate(Ticket)
        .scalar_subquery()
    )
    # 處理人看得到內部備註,所以別的處理人寫的內部備註也算新動態
    latest_other = (
        select(func.max(TicketMessage.created_at))
        .where(TicketMessage.ticket_id == Ticket.id, TicketMessage.author_sub != user.sub)
        .correlate(Ticket)
        .scalar_subquery()
    )
    total = db.scalar(select(func.count()).select_from(Ticket).where(*conds)) or 0
    rows = db.execute(
        select(Ticket, comment_count, latest_other, last_read)
        .where(*conds)
        .order_by(Ticket.id.desc())
        .limit(PAGE_SIZE)
        .offset(max(page - 1, 0) * PAGE_SIZE)
    ).all()
    result = [
        ManageRow(
            ticket=t,
            comment_count=count,
            unread=read is None or (latest is not None and latest > read),
        )
        for t, count, latest, read in rows
    ]
    return result, total
