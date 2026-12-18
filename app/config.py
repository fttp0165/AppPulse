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

    # 對外網址(scheme + host,不含路徑)。組 OIDC redirect URI、驗 from= 來源網址用。
    public_url: str = "https://catsapp.sporton.com.tw"

    # ── OIDC(Keycloak)────────────────────────────────────────────
    # issuer = 對外網址,token 的 iss 必須逐字等於它(契約 §2.4:iss 絕不能改)。
    # 空字串 = 未設定 SSO(只允許搭配 dev_login 在本機開發)。
    oidc_issuer: str = ""
    # 容器內取 token / JWKS 走內部位址(契約 §2.4);空字串 = 與 issuer 相同。
    oidc_internal_base: str = ""
    oidc_client_id: str = "apppulse"
    oidc_client_secret: str = ""
    # 平台管理員群組:成員看得到全部回報(需 client 的 groups mapper)
    admin_group: str = "/svc/apppulse-admin"

    # ── session ───────────────────────────────────────────────────
    # 最長壽命對齊 SSO session 最長 10 小時(契約 §3.3)
    session_hours: int = 10
    # 正式環境走 HTTPS,cookie 一律 Secure;只有本機 http 開發才關
    cookie_secure: bool = True

    # 🔴 開發用假登入。正式環境絕不可開;設了 oidc_issuer 時開啟會拒絕啟動。
    dev_login: bool = False

    # 附件存放目錄(compose 掛 volume)
    upload_dir: str = "/data/uploads"
