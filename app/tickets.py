"""回報的查詢與權限(畫面無關的邏輯放這裡,路由只負責收參數與算繪)。"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DBSession

from app.models import App, Ticket, TicketMessage, TicketRead
from app.security import User

CODE_RE = re.compile(r"FB-(\d{6,9})")


def parse_code(code: str) -> int | None:
    m = CODE_RE.fullmatch(code)
    return int(m.group(1)) if m else None


def can_view(ticket: Ticket, user: User) -> bool:
    """回報人本人或平台管理員。M2 加:該 App 的處理人。

    🔴 一律比 sub,不比姓名或 email(同名同姓、改名都會出錯)。
    """
    return user.is_admin or ticket.reporter_sub == user.sub


def active_apps(db: DBSession) -> list[App]:
    return list(db.scalars(select(App).where(App.is_active).order_by(App.sort_order, App.slug)))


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
    ).all()
    return [
        TicketRow(
            ticket=t,
            comment_count=count,
            has_new_reply=latest is not None and (read is None or latest > read),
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
