"""Alembic:必須能升到 head、也能降回 base(憲法:遷移必須可回滾)。"""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config

from tests.conftest import requires_db

ROOT = Path(__file__).resolve().parent.parent


@requires_db
def test_upgrade_and_downgrade_roundtrip(monkeypatch):
    monkeypatch.setenv("APPPULSE_DATABASE_URL", os.environ["APPPULSE_TEST_DATABASE_URL"])
    cfg = Config(str(ROOT / "alembic.ini"))
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
