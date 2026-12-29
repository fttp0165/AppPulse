# AppPulse · CATS 全平台問題回報 / 功能需求中心

**建立日期:** 2026-12-18 14:19
**最後更新:** 2026-12-29 15:38
**版本:** v0.9
**對應問題:** Q-20261218-1416

CATS 上每個 App 的「問題回報」都連到這裡(`catsapp.sporton.com.tw/feedback/`),
集中記錄使用者對各 Web App 的問題回報與功能需求,並由各 App 處理人回覆。

**目前狀態:** 🔨 M3 進行中 —— 程式完成(v0.6.0:回報人功能 + 處理人後台 `/feedback/manage/` + 統計 `/feedback/stats/` + 系統管理 `/feedback/admin/apps`);上線所需的 portal 端腳本與文件已備妥,**尚未部署到 CATS VM**(步驟見部署手冊)。

## 本機開發

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
APPPULSE_TEST_DATABASE_URL=postgresql+psycopg://使用者@127.0.0.1:5432/可丟棄的測試庫 .venv/bin/pytest -q
```

```bash
APPPULSE_DATABASE_URL=postgresql+psycopg://使用者@127.0.0.1:5432/apppulse .venv/bin/alembic upgrade head && .venv/bin/uvicorn app.main:app --reload
```

開 `http://127.0.0.1:8000/feedback/`。沒有 Keycloak 時用開發用假登入(🔴 只限本機):

```bash
APPPULSE_DEV_LOGIN=true APPPULSE_COOKIE_SECURE=false APPPULSE_UPLOAD_DIR=./uploads APPPULSE_DATABASE_URL=postgresql+psycopg://使用者@127.0.0.1:5432/apppulse .venv/bin/uvicorn app.main:app --reload
```

- 設計計畫書:[`DOCS/AppPulse_設計計畫書.md`](DOCS/AppPulse_設計計畫書.md)(HTML 版同名 `.html`)
- 架構圖:[`DOCS/AppPulse_架構圖.svg`](DOCS/AppPulse_架構圖.svg)
- 部署到 CATS VM:[`DOCS/AppPulse_部署手冊.md`](DOCS/AppPulse_部署手冊.md)(HTML 版同名 `.html`)
- 技術:FastAPI + Jinja2 + Bootstrap 5(vendored)+ PostgreSQL 15 + Keycloak SSO

## 版本歷史

| 版本 | 日期 | 修改人 | 摘要 |
|---|---|---|---|
| v0.9 | 2026-12-29 | Benny + Claude | 分頁列捲軸修正(UI-3)、系統下拉選單依群組過濾(UI-4),版本 0.6.0(Q-20261218-1416) |
| v0.8 | 2026-12-22 | Benny + Claude | 我送出的回報依系統分頁、展開回覆、送出前確認(UI-2),版本 0.5.0(Q-20261218-1416) |
| v0.7 | 2026-12-22 | Benny + Claude | 首頁改上下疊(UI-1),版本 0.4.1(Q-20261218-1416) |
| v0.6 | 2026-12-22 | Benny + Claude | M4a 統計儀表板,版本 0.4.0(Q-20261218-1416) |
| v0.5 | 2026-12-22 | Benny + Claude | 加部署手冊連結(M3,Q-20261218-1416) |
| v0.4 | 2026-12-22 | Benny + Claude | M2 完成(Q-20261218-1416) |
| v0.3 | 2026-12-18 | Benny + Claude | M1 完成、補開發用登入指令(Q-20261218-1416) |
| v0.2 | 2026-12-18 | Benny + Claude | M0 骨架完成、補本機開發指令(Q-20261218-1416) |
| v0.1 | 2026-12-18 | Benny + Claude | 初版(Q-20261218-1416) |
