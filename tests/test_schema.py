"""migration 與 ORM 模型必須一致。

兩邊各寫一份,遲早會漂移:模型多一欄而 migration 沒建,
本機測試(用模型建表)會綠、正式環境(用 migration 建表)會炸。
"""

import os
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text

from app.models import Base
from tests.conftest import requires_db

ROOT = Path(__file__).resolve().parent.parent


@requires_db
def test_models_match_migrations(monkeypatch):
    url = os.environ["APPPULSE_TEST_DATABASE_URL"]
    monkeypatch.setenv("APPPULSE_DATABASE_URL", url)
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    engine = create_engine(url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        seeded = conn.execute(text("SELECT count(*) FROM apps")).scalar_one()
    engine.dispose()
    assert diff == [], f"模型與 migration 不一致:{diff}"
    assert seeded >= 10
