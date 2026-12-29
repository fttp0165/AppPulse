"""ORM 模型(設計計畫書 §5)。

身分一律以 Keycloak 的 `sub` 認人(憲法 Keycloak/OIDC 紅線);
姓名、email 只是顯示與通知用的快取,不參與任何授權判斷。
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# 狀態與類型的值固定在這裡;中文標籤在 app/labels.py。
KINDS = ("bug", "feature")
STATUSES = ("new", "in_progress", "done", "wontfix")
CLOSED_STATUSES = ("done", "wontfix")


class Base(DeclarativeBase):
    pass


class Session(Base):
    """伺服器端 session。

    cookie 只放隨機 token;這裡存的是 token 的 sha256 —— 資料庫外洩時,
    拿到雜湊也無法冒用任何人的 session。
    `oidc_sid` 供 front-channel logout 依 Keycloak 的 sid 找到要刪的 session。
    """

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    sub: Mapped[str | None] = mapped_column(String(64), index=True)
    oidc_sid: Mapped[str | None] = mapped_column(String(128), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class App(Base):
    """可被回報的系統。slug = 掛載路徑去掉斜線(rfwo、core…)。"""

    __tablename__ = "apps"

    slug: Mapped[str] = mapped_column(String(40), primary_key=True)
    name_zh: Mapped[str] = mapped_column(String(60))
    # 驗證 from= 用:來源網址的路徑必須在這底下
    base_path: Mapped[str] = mapped_column(String(80))
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # UI-4:回報表單的下拉選單只給這個群組的人看(None = 所有人)。🔴 顯示用過濾,不是授權:
    # 送出時不檢查 —— 回報某系統的問題不需要那個系統的權限
    required_group: Mapped[str | None] = mapped_column(String(100), nullable=True)

    handlers: Mapped[list["AppHandler"]] = relationship(order_by="AppHandler.created_at")


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS}", name="ck_tickets_kind"),
        CheckConstraint(f"status IN {STATUSES}", name="ck_tickets_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    app_slug: Mapped[str] = mapped_column(ForeignKey("apps.slug"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(100))
    # 🔴 一律是消毒過的 HTML(app/sanitize.py);寫入前消毒,不信任前端
    body_html: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="new", server_default="new")
    status_reason: Mapped[str | None] = mapped_column(Text)
    reporter_sub: Mapped[str] = mapped_column(String(64), index=True)
    reporter_name: Mapped[str] = mapped_column(String(100))
    reporter_email: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    app: Mapped[App] = relationship()
    messages: Mapped[list["TicketMessage"]] = relationship(
        back_populates="ticket", order_by="TicketMessage.id", cascade="all, delete-orphan"
    )
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="ticket", order_by="Attachment.id", cascade="all, delete-orphan"
    )

    @property
    def code(self) -> str:
        """對外編號 FB-000001。由 id 推得,不另存欄位 —— 少一個會撞號的流水號。"""
        return f"FB-{self.id:06d}"


class TicketMessage(Base):
    """對話串。kind=status 是系統寫的狀態變更紀錄;is_internal 是處理人內部備註(M2)。"""

    __tablename__ = "ticket_messages"
    __table_args__ = (CheckConstraint("kind IN ('comment', 'status')", name="ck_messages_kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="comment", server_default="comment")
    author_sub: Mapped[str] = mapped_column(String(64))
    author_name: Mapped[str] = mapped_column(String(100))
    body_html: Mapped[str] = mapped_column(Text)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    ticket: Mapped[Ticket] = relationship(back_populates="messages")


class Attachment(Base):
    """附件中繼資料。檔案本體在 upload_dir/<storage_key>,檔名由伺服器亂數產生。"""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(50))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(64), unique=True)
    uploader_sub: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    ticket: Mapped[Ticket] = relationship(back_populates="attachments")


class TicketRead(Base):
    """每人每筆最後讀到的時間,用來算「新回覆」徽章。"""

    __tablename__ = "ticket_reads"

    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), primary_key=True)
    user_sub: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class KnownUser(Base):
    """登入過 AppPulse 的人(登入時更新)。

    管理員從這裡挑處理人 —— 不必向 Keycloak 管理 API 查人,AppPulse 就不需要比
    「一般 client」更高的權限。代價:沒登入過的人不能被指定為處理人。
    姓名、email 是顯示用快取(契約 §4.2),授權一律看 sub。
    """

    __tablename__ = "users"

    sub: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    username: Mapped[str | None] = mapped_column(String(64))
    email: Mapped[str | None] = mapped_column(String(200))
    last_login_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppHandler(Base):
    """某系統的處理人。沒有處理人的系統由平台管理員處理(設計計畫書 §9 -2)。"""

    __tablename__ = "app_handlers"

    app_slug: Mapped[str] = mapped_column(ForeignKey("apps.slug", ondelete="CASCADE"), primary_key=True)
    user_sub: Mapped[str] = mapped_column(ForeignKey("users.sub", ondelete="CASCADE"), primary_key=True)
    created_by_sub: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[KnownUser] = relationship()


class AuditLog(Base):
    """誰、何時、對什麼、做了什麼。只增不改;detail 不放回報內文與個資以外的必要資訊。"""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    actor_sub: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32))
    target: Mapped[str] = mapped_column(String(100))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
