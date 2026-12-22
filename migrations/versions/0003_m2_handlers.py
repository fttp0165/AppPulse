"""M2:登入過的使用者、各系統處理人、稽核紀錄。

Revision ID: 0003_m2_handlers
Revises: 0002_m1_tickets
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003_m2_handlers"
down_revision: str | None = "0002_m1_tickets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("sub", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("username", sa.String(64)),
        sa.Column("email", sa.String(200)),
        sa.Column("last_login_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "app_handlers",
        sa.Column(
            "app_slug", sa.String(40), sa.ForeignKey("apps.slug", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "user_sub", sa.String(64), sa.ForeignKey("users.sub", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("created_by_sub", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_sub", sa.String(64), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("target", sa.String(100), nullable=False),
        sa.Column("detail", JSONB, nullable=False),
    )
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])


def downgrade() -> None:
    # 🔴 會刪掉處理人指派與稽核紀錄;正式環境降版前先 pg_dump。M1 的回報資料不受影響。
    for table in ("audit_log", "app_handlers", "users"):
        op.drop_table(table)
