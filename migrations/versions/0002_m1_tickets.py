"""M1:session、系統清單、回報、對話、附件、已讀。

系統清單的首批資料取自 cats-portal 憲法「系統清單」(2026-12-18 v1.50);
沒有畫面的系統(instrument-query、Sporton AI)不收 —— 使用者不會在那裡遇到問題。
日後增減由管理員在後台維護(M2),不再改 migration。

Revision ID: 0002_m1_tickets
Revises: 0001_baseline
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0002_m1_tickets"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SEED_APPS = [
    # slug, 中文名, 掛載路徑, 排序
    ("portal", "統一入口(首頁 / 帳號設定)", "/", 10),
    ("core", "Sporton Core", "/core/", 20),
    ("plm", "PLM", "/plm/", 30),
    ("rfwo", "RF 工作委託單", "/rfwo/", 40),
    ("compliance", "Compliance(TRF / 工單 / 報告)", "/compliance/", 50),
    ("specdb", "法規資料庫", "/specdb/", 60),
    ("sense-bookmark", "SENSE-Bookmark", "/sense-bookmark/", 70),
    ("sense", "SENSE 程式發布平台", "/sense/", 80),
    ("upload", "程式分享平台", "/upload/", 90),
    ("survey", "問卷調查", "/survey/", 100),
    ("training", "教育訓練", "/training/", 110),
    ("inbox", "站內信", "/inbox/", 120),
    ("feedback", "AppPulse 問題回報(本系統)", "/feedback/", 130),
]


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("data", JSONB, nullable=False),
        sa.Column("sub", sa.String(64)),
        sa.Column("oidc_sid", sa.String(128)),
        _ts("created_at"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sessions_sub", "sessions", ["sub"])
    op.create_index("ix_sessions_oidc_sid", "sessions", ["oidc_sid"])
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])

    apps = op.create_table(
        "apps",
        sa.Column("slug", sa.String(40), primary_key=True),
        sa.Column("name_zh", sa.String(60), nullable=False),
        sa.Column("base_path", sa.String(80), nullable=False),
        sa.Column("sort_order", sa.Integer, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False),
    )
    op.bulk_insert(
        apps,
        [
            {"slug": s, "name_zh": n, "base_path": p, "sort_order": o, "is_active": True}
            for s, n, p, o in SEED_APPS
        ],
    )

    op.create_table(
        "tickets",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("app_slug", sa.String(40), sa.ForeignKey("apps.slug"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(100), nullable=False),
        sa.Column("body_html", sa.Text, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        sa.Column("status_reason", sa.Text),
        sa.Column("reporter_sub", sa.String(64), nullable=False),
        sa.Column("reporter_name", sa.String(100), nullable=False),
        sa.Column("reporter_email", sa.String(200)),
        sa.Column("source_url", sa.String(500)),
        sa.Column("user_agent", sa.String(300)),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("kind IN ('bug', 'feature')", name="ck_tickets_kind"),
        sa.CheckConstraint("status IN ('new', 'in_progress', 'done', 'wontfix')", name="ck_tickets_status"),
    )
    op.create_index("ix_tickets_app_slug", "tickets", ["app_slug"])
    op.create_index("ix_tickets_reporter_sub", "tickets", ["reporter_sub"])

    op.create_table(
        "ticket_messages",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticket_id", sa.Integer, sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="comment"),
        sa.Column("author_sub", sa.String(64), nullable=False),
        sa.Column("author_name", sa.String(100), nullable=False),
        sa.Column("body_html", sa.Text, nullable=False),
        sa.Column("is_internal", sa.Boolean, nullable=False, server_default=sa.false()),
        _ts("created_at"),
        sa.CheckConstraint("kind IN ('comment', 'status')", name="ck_messages_kind"),
    )
    op.create_index("ix_ticket_messages_ticket_id", "ticket_messages", ["ticket_id"])

    op.create_table(
        "attachments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("ticket_id", sa.Integer, sa.ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("mime", sa.String(50), nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(64), nullable=False, unique=True),
        sa.Column("uploader_sub", sa.String(64), nullable=False),
        _ts("created_at"),
    )
    op.create_index("ix_attachments_ticket_id", "attachments", ["ticket_id"])

    op.create_table(
        "ticket_reads",
        sa.Column("ticket_id", sa.Integer, sa.ForeignKey("tickets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_sub", sa.String(64), primary_key=True),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    # 🔴 降版會刪掉所有回報資料;正式環境降版前先 pg_dump(憲法:動資料前先備份)。
    # 附件檔案在 volume 上,不隨降版刪除。
    for table in ("ticket_reads", "attachments", "ticket_messages", "tickets", "apps", "sessions"):
        op.drop_table(table)
