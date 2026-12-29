"""UI-4:各系統「需要的群組」—— 回報表單的系統下拉選單依使用者群組過濾。

空值 = 所有人都看得到。預設值照 portal 的開通群組(cats-portal `idp/bootstrap/groups-sporton.sh`);
這是**顯示用**的過濾,不是授權(dev-log 2026-12-29_UI-4)。

Revision ID: 0004_app_required_group
Revises: 0003_m2_handlers
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_app_required_group"
down_revision: str | None = "0003_m2_handlers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 只寫入有 portal 開通群組的系統;portal、inbox、sense、feedback 維持空值(所有人看得到)
DEFAULT_GROUPS = {
    "core": "/svc/core",
    "plm": "/svc/plm",
    "rfwo": "/svc/rfwo",
    "compliance": "/svc/compliance",
    "specdb": "/svc/specdb",
    "sense-bookmark": "/svc/sense-bookmark",
    "upload": "/svc/upload",
    "survey": "/svc/survey",
    "training": "/svc/training",
}


def upgrade() -> None:
    op.add_column("apps", sa.Column("required_group", sa.String(100), nullable=True))
    apps = sa.table("apps", sa.column("slug", sa.String), sa.column("required_group", sa.String))
    for slug, group in DEFAULT_GROUPS.items():
        # 管理員在 M2 之後新增的系統不在這張表裡 → 不動(維持空值)
        op.execute(apps.update().where(apps.c.slug == slug).values(required_group=group))


def downgrade() -> None:
    op.drop_column("apps", "required_group")
