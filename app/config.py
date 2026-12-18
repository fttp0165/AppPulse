"""設定:一律由環境變數提供(前綴 APPPULSE_),不寫死任何祕密。

新增欄位時,`.env.example` 或 `docker-compose.yml` 必須同時出現對應的
`APPPULSE_<欄位大寫>`,否則 `tests/test_deploy.py` 會紅燈。
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APPPULSE_")

    # gateway 以子路徑轉發且**不剝前綴**(設計計畫書 §4.2),
    # 所以 App 自己把所有路由掛在這個前綴底下。結尾不加斜線。
    base_path: str = "/feedback"

    # SQLAlchemy URL。預設值只供本機開發;正式環境由 compose 組出。
    database_url: str = "postgresql+psycopg://apppulse:apppulse@localhost:5432/apppulse"
