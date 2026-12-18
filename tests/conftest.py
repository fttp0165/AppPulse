"""測試共用設定。

資料庫測試需要一個**可丟棄**的 PostgreSQL:由環境變數
`APPPULSE_TEST_DATABASE_URL` 提供(CI 用 postgres:15 service)。
沒設就跳過需要資料庫的測試,而不是連到某個猜出來的預設庫 ——
猜錯的話會在別人的資料庫上跑 migration、清空資料表。

測試資料一律現造假帳號(sub = test-…),不放任何真實人員資料(憲法第三條 3)。
"""

import os
import re
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.main import create_app

ROOT = Path(__file__).resolve().parent.parent
TEST_DB_URL = os.environ.get("APPPULSE_TEST_DATABASE_URL")

# CI 上一定要有資料庫:否則資料庫測試會「全綠」地被跳過,CI 等於沒驗。
if os.environ.get("CI") and not TEST_DB_URL:
    raise RuntimeError("CI 必須設定 APPPULSE_TEST_DATABASE_URL")

# 一個一定連不上的位址:port 1 沒有服務,連線會立刻被拒,不必等逾時。
UNREACHABLE_DB_URL = "postgresql+psycopg://nobody:nopass@127.0.0.1:1/none"
PUBLIC_URL = "https://catsapp.sporton.com.tw"

requires_db = pytest.mark.skipif(
    not TEST_DB_URL, reason="未設定 APPPULSE_TEST_DATABASE_URL(需要可丟棄的 PostgreSQL)"
)


def make_client(database_url: str, **overrides) -> TestClient:
    """以指定資料庫建立測試用 client(每個測試一個 app,互不共用連線池)。

    base_url 用 https:cookie 是 Secure 的,http 的測試 client 不會送回去。
    """
    settings = Settings(database_url=database_url, public_url=PUBLIC_URL, **overrides)
    return TestClient(create_app(settings), base_url="https://testserver", follow_redirects=False)


@pytest.fixture
def client_no_db() -> TestClient:
    """資料庫連不上的 app:公開頁與靜態檔不該因此壞掉,只有 healthz 回 503。"""
    return make_client(UNREACHABLE_DB_URL)


@pytest.fixture(scope="session")
def migrated_db() -> str:
    """整個測試期間只升級一次 schema。"""
    if not TEST_DB_URL:
        pytest.skip("未設定 APPPULSE_TEST_DATABASE_URL")
    os.environ["APPPULSE_DATABASE_URL"] = TEST_DB_URL
    try:
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    finally:
        os.environ.pop("APPPULSE_DATABASE_URL", None)
    return TEST_DB_URL


@pytest.fixture
def clean_db(migrated_db) -> str:
    """每個測試前清空業務資料(apps 種子保留)。"""
    engine = create_engine(migrated_db)
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE ticket_reads, attachments, ticket_messages, tickets, sessions "
                "RESTART IDENTITY CASCADE"
            )
        )
    engine.dispose()
    return migrated_db


@pytest.fixture
def client_db(migrated_db) -> TestClient:
    return make_client(migrated_db)


@pytest.fixture
def dev_client(clean_db, tmp_path) -> TestClient:
    """開發用假登入開啟的 app(本機沒有 Keycloak 時的測試替身)。"""
    return make_client(clean_db, dev_login=True, upload_dir=str(tmp_path / "uploads"))


@pytest.fixture
def make_dev_client(clean_db, tmp_path):
    """同一個資料庫、多個瀏覽器(不同使用者)。"""

    def _make() -> TestClient:
        return make_client(clean_db, dev_login=True, upload_dir=str(tmp_path / "uploads"))

    return _make


CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def csrf_from(client: TestClient, path: str) -> str:
    r = client.get(path)
    assert r.status_code == 200, f"{path} → {r.status_code}"
    m = CSRF_RE.search(r.text)
    assert m, f"{path} 沒有 csrf_token"
    return m.group(1)


def dev_login(
    client: TestClient, sub: str = "test-user-1", name: str = "測試甲", admin: bool = False
) -> None:
    token = csrf_from(client, "/feedback/dev-login")
    data = {"csrf_token": token, "sub": sub, "name": name, "next": "/feedback/"}
    if admin:
        data["admin"] = "true"
    r = client.post("/feedback/dev-login", data=data)
    assert r.status_code == 303


def engine_for(url: str):
    return create_engine(url)
