"""基準版本(M0):不建任何表,只確立 migration 鏈的起點。

M1 起的資料表(設計計畫書 §5)各自一個 revision 接在這之後。

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-18
"""

from collections.abc import Sequence

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
