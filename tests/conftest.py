"""測試共用設定。

資料庫測試需要一個**可丟棄**的 PostgreSQL:由環境變數
`APPPULSE_TEST_DATABASE_URL` 提供(CI 用 postgres:15 service)。
沒設就跳過需要資料庫的測試,而不是連到某個猜出來的預設庫 ——
猜錯的話會在別人的資料庫上跑 migration。
"""

import os

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

TEST_DB_URL = os.environ.get("APPPULSE_TEST_DATABASE_URL")

# CI 上一定要有資料庫:否則資料庫測試會「全綠」地被跳過,CI 等於沒驗。
if os.environ.get("CI") and not TEST_DB_URL:
    raise RuntimeError("CI 必須設定 APPPULSE_TEST_DATABASE_URL")

# 一個一定連不上的位址:port 1 沒有服務,連線會立刻被拒,不必等逾時。
UNREACHABLE_DB_URL = "postgresql+psycopg://nobody:nopass@127.0.0.1:1/none"

requires_db = pytest.mark.skipif(
    not TEST_DB_URL, reason="未設定 APPPULSE_TEST_DATABASE_URL(需要可丟棄的 PostgreSQL)"
)


def make_client(database_url: str) -> TestClient:
    """以指定資料庫建立測試用 client(每個測試一個 app,互不共用連線池)。"""
    return TestClient(create_app(Settings(database_url=database_url)))


@pytest.fixture
def client_no_db() -> TestClient:
    """資料庫連不上的 app:頁面與靜態檔不該因此壞掉,只有 healthz 回 503。"""
    return make_client(UNREACHABLE_DB_URL)


@pytest.fixture
def client_db() -> TestClient:
    if not TEST_DB_URL:
        pytest.skip("未設定 APPPULSE_TEST_DATABASE_URL")
    return make_client(TEST_DB_URL)
