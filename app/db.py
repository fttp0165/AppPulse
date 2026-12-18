"""資料庫連線。

刻意不在 import 時建立 engine:測試要能用不同的 URL 各建一個 app,
共用模組層級的 engine 會讓測試互相污染。
"""

from sqlalchemy import Engine, create_engine, text


def make_engine(url: str) -> Engine:
    """建立 engine。

    - pool_pre_ping:PostgreSQL 重啟後舊連線會失效,取用前先探一下。
    - connect_timeout=3:healthz 在 DB 掛掉時要很快回 503,
      不能卡到 gateway 的 60 秒逾時。
    """
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})


def ping(engine: Engine) -> bool:
    """資料庫是否可用。任何例外都視為不可用(細節不往外傳,見 healthz)。"""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 —— 健康檢查只回答「通不通」
        return False
