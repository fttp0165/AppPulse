# AppPulse 部署手冊(首次上線、更新、回滾)

**建立日期:** 2026-12-22 10:12
**最後更新:** 2026-12-22 12:11
**版本:** v1.1
**對應問題:** Q-20261218-1416(M3 上線)
**產出日期時間:** 2026-12-22 10:12 (UTC+8)
**適用版本:** AppPulse 0.4.0 起;cats-portal 分支 `claude/sso-apppulse`(合併進 main 之後以 main 為準)

---

## 0. 一張圖看順序

```
 🟦 cats-portal(/opt/cats-portal)          🟨 AppPulse(/opt/apppulse)
 ────────────────────────────────          ─────────────────────────
 A1 合併 PR、git pull
 A2 跑 client-apppulse.sh  ─── secret ──→  B1 clone、填 .env
 A3 跑 groups-sporton.sh                    B2 docker compose up
                                            B3 在 portal-gateway 裡驗兩行 ──→ 輸出貼回 Claude
 C1 解註 /feedback/(另一個 PR)  ◀──────────┘
 C2 低峰 ops/gateway-apply.sh
 ─────────── D 雙方一起跑冒煙清單 ───────────
 E  首頁頁尾連結(另一個 PR)
```

🔴 **B3 一定要在 C2 之前。** `apppulse-web` 不存在時解註 gateway,nginx 回 `[emerg]` → gateway 起不來 → 它綁 80/443 → **PLM、AES_KEY 和所有 App 一起中斷**。

圖例(整份手冊不變):🟦 `/opt/cats-portal` · 🟨 `/opt/apppulse` · 🟪 VM 主機層(不在任何專案目錄)· 🟩 GitHub 網頁。

---

## A. portal 建 client 與群組(portal 維運,約 10 分鐘)

### 🟩🟩🟩 A1|GitHub 網頁

合併 cats-portal 的 SSO-APPPULSE PR(分支 `claude/sso-apppulse`)。

### 🟦🟦🟦 A2|cats-portal|`/opt/cats-portal`|Cats VM 終端機

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/cats-portal`

```bash
cd /opt/cats-portal && git branch --show-current && git pull && bash idp/bootstrap/client-apppulse.sh
```

- 第一行輸出必須是 `main`。不是的話**停下來**:`git pull` 會回報成功,但拉到的不是你要的東西。
- 成功的最後幾行是 `✅ client 'apppulse' 就緒`。
- 交付檔 `/opt/cats-portal/idp/.env.keycloak.apppulse`(權限 600,含 secret)。🔴 **不要 `cat` 出來貼到聊天。**

### 🟦🟦🟦 A3|cats-portal|`/opt/cats-portal`|Cats VM 終端機

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/cats-portal`

```bash
cd /opt/cats-portal && bash idp/bootstrap/groups-sporton.sh
```

建 `/svc/apppulse-admin`(冪等,已存在的群組不動)。然後把 AppPulse 管理員放進這個群組:

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/cats-portal`

```bash
cd /opt/cats-portal && ./idp/ops/group-assign.sh 管理員帳號 /svc/apppulse-admin
```

`管理員帳號` 換成那個人的 Keycloak 帳號(英文登入名)。portal-admin 後台目前沒有這個群組的開關,所以用這支腳本。

⚠ 群組只在登入時讀:加進群組的人要**重新登入 AppPulse** 才會變管理員。

✅ A 完成。下面不會再叫你回 🟦 做 client 的事。

---

## B. 部署 AppPulse 容器(AppPulse,約 15 分鐘)

### 🟨🟨🟨 B1|AppPulse|`/opt/apppulse`|Cats VM 終端機

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt`

```bash
cd /opt && git clone https://github.com/fttp0165/AppPulse.git apppulse && cd /opt/apppulse && git branch --show-current
```

輸出要是 `main`。

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/apppulse`
> 📄 **編輯哪個檔:** `/opt/apppulse/.env`

```bash
cd /opt/apppulse && cp .env.example .env && chmod 600 .env && python3 -c "import secrets; print(secrets.token_hex(24))"
```

打開 `/opt/apppulse/.env`,填兩個值:

| 鍵 | 值 |
|---|---|
| `APPPULSE_DB_PASSWORD` | 上一行印出的那串英數字 |
| `APPPULSE_OIDC_CLIENT_SECRET` | `/opt/cats-portal/idp/.env.keycloak.apppulse` 裡 `APPPULSE_OIDC_CLIENT_SECRET=` 後面的值 |

其他鍵照 `.env.example` 的預設值。交付檔的鍵名和 `.env` 一一對應,只有 secret 要搬。

🔴 `.env` 不進 git(`.gitignore` 已擋)。

### 🟨🟨🟨 B2|AppPulse|`/opt/apppulse`|Cats VM 終端機

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/apppulse`

```bash
cd /opt/apppulse && docker compose build && docker compose up -d && sleep 30 && docker compose ps
```

兩個容器都要是 `healthy`。

- `apppulse-web` 起不來 → `docker compose logs apppulse-web --tail 50`。
- 最常見原因:`.env` 的 DB 密碼含特殊字元(只能用英數字),或 secret 沒填。

### 🟨🟨🟨 B3|AppPulse|`/opt/apppulse`|Cats VM 終端機(前置檢查)

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/apppulse`

```bash
docker exec portal-gateway getent hosts apppulse-web
```

```bash
docker exec portal-gateway wget -qO- http://apppulse-web:8000/feedback/healthz
```

```bash
docker network inspect cats-edge --format '{{range .Containers}}{{.Name}} {{end}}' | tr ' ' '\n' | grep apppulse
```

預期:

1. 第一行印出一個 IP 和 `apppulse-web`。
2. 第二行 `{"status":"ok","version":"0.4.0","db":"ok"}`(version 是你部署的那一版;`.env` 的 `APPPULSE_VERSION` 要與它一致)。
3. 第三行**只有** `apppulse-web`。出現 `apppulse-pg` = 資料庫上了共用網,**停下來**,那違反容器紅線。

🔴 **三行的輸出原文貼回給 Claude。** 它們要補進 gateway 段落的註解與 `tests/test_skeleton.sh` 的 `KNOWN`(portal 的規矩:先驗過才加)。

✅ B 完成。

---

## C. gateway 掛上 `/feedback/`(portal 維運,低峰,約 10 分鐘)

### C1|Claude 做、🟩 GitHub 合併

Claude 依 B3 的輸出做 APPPULSE-ROUTE:

1. 把 `default.conf` 的 `▼▼▼ APPPULSE-ACTIVATE` 段解註。
2. `KNOWN` 補 `apppulse-web`。
3. `gateway/staging` 加假上游。

開 PR → 你在 GitHub 合併。

### 🟦🟦🟦 C2|cats-portal|`/opt/cats-portal`|Cats VM 終端機(低峰)

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/cats-portal`

```bash
cd /opt/cats-portal && git branch --show-current && git pull && bash ops/gateway-apply.sh
```

它會依序:驗設定、備份、套用、驗路由。不通會自動回滾。

套用後從你的電腦瀏覽器開 `https://catsapp.sporton.com.tw/feedback/healthz`,要看到同一段 JSON。

---

## D. 冒煙清單(雙方一起,約 15 分鐘)

依契約 §7,**用無痕視窗**。做不到的項目如實打叉,不要略過。

| # | 動作 | 預期 | ☐ |
|---|---|---|---|
| 1 | 未登入開 `https://catsapp.sporton.com.tw/feedback/` | 轉到 `catsapp.sporton.com.tw/auth/` 登入頁 | ☐ |
| 2 | 登入 | 回到 AppPulse 首頁,右上角是中文姓名;頁面沒有「開發模式」紅標 | ☐ |
| 3 | 送一筆測試回報(系統選 AppPulse 本身、標題寫「冒煙測試」) | 得到 FB-編號,清單出現 | ☐ |
| 4 | 開 `https://catsapp.sporton.com.tw/feedback/new?app=rfwo` | 系統欄預選 RF 工作委託單 | ☐ |
| 5 | 管理員帳號(在 `/svc/apppulse-admin` 裡、**重新登入過**)開「系統管理」 | 看得到系統清單;能把第 3 步的人指定為 AppPulse 的處理人 | ☐ |
| 6 | 處理人回覆第 3 步那筆、改「已完成」 | 回報人那邊看到回覆、「新回覆」徽章、狀態已完成 | ☐ |
| 7 | **AppPulse 發起的登出**:按右上「登出」 | 到「已登出」頁;再開 `/feedback/` 要重新登入 | ☐ |
| 8 | 🔴 **IdP 發起的登出**:無痕視窗登入 AppPulse → 開 `https://catsapp.sporton.com.tw/` 從入口登出 → 換另一個帳號登入 → 開 `/feedback/` | **必須是新帳號**,不得仍是前一個人 | ☐ |
| 9 | 等 6 分鐘不動,再點任一頁 | 仍是登入狀態(驗證伺服器端 refresh;access token 只有 300 秒) | ☐ |

第 8 項的 🔴:測試前一定要清 cookie 或用新的無痕視窗。否則「進 App」那一步被舊 cookie 放行,Keycloak 沒有 client session 可通知,症狀和「設定沒套用」一模一樣。

第 3 步的測試回報冒煙後可改成「不處理」並寫理由「冒煙測試」。

冒煙結果(勾選表 + 失敗項的畫面)貼回給 Claude,登記契約 §9 與對齊指南 §7。

---

## E. 首頁頁尾連結(冒煙通過後)

Claude 做 LAND-APPPULSE:

1. 入口首頁頁尾「問題回報請洽系統管理員」改成連到 `/feedback/?app=portal`。
2. 首頁版號 +0.1。
3. `DOCS/cats-portal_版本歷史.md` 加一列。

你合併 PR,VM 上 `/opt/cats-portal` `git pull`(landing 是靜態檔,不必重啟容器)。

---

## F. 日常:更新版本

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/apppulse`
> 📄 **編輯哪個檔:** `/opt/apppulse/.env`(把 `APPPULSE_VERSION` 改成新版號)

```bash
cd /opt/apppulse && git branch --show-current && git pull && grep -n '__version__' app/__init__.py
```

把 `.env` 的 `APPPULSE_VERSION` 改成上一行印出的版號,然後:

```bash
cd /opt/apppulse && docker compose build && docker compose up -d && sleep 30 && docker compose ps
```

資料庫 migration 在容器啟動時自動跑(`alembic upgrade head`)。

🔴 **有 migration 的版本,更新前先做 G 的備份。**

---

## G. 備份

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/apppulse`

```bash
mkdir -p /opt/apppulse-backup && docker exec apppulse-pg pg_dump -U apppulse -Fc apppulse > /opt/apppulse-backup/apppulse_$(date +%Y%m%d-%H%M).dump && chmod 600 /opt/apppulse-backup/*.dump
```

```bash
docker run --rm -v apppulse_apppulse-uploads:/data:ro -v /opt/apppulse-backup:/backup alpine tar czf /backup/uploads_$(date +%Y%m%d-%H%M).tgz -C /data .
```

- 資料庫只存附件的中繼資料,附件本體在 volume。**兩個都要備。**
- 🔴 備份檔含個資(回報人姓名、email、回報內容),不得放進 git、不得傳到聊天。
- volume 名稱的前綴是 compose 專案名(預設是目錄名 `apppulse`)。用 `docker volume ls | grep apppulse` 確認。

---

## H. 回滾與下線

### 版本回滾(新版有問題)

> 🖥️ **在哪執行:** Cats VM(ssh 進去)· 工作目錄 `/opt/apppulse`
> 📄 **編輯哪個檔:** `/opt/apppulse/.env`(`APPPULSE_VERSION` 改回舊版號)

```bash
cd /opt/apppulse && git log --oneline -5
```

`git checkout 舊版的commit` → `.env` 版號改回 → `docker compose build && docker compose up -d`。

⚠ 新版若有 migration,要先在容器裡 `alembic downgrade` 到舊版的 revision,或從 G 的備份還原。
動手前先備份。

### 🔴 整個下線:順序與上線相反

1. 🟦 先把 `default.conf` 的 `/feedback/` 段改回註解 → 低峰 `ops/gateway-apply.sh`。
2. 🟦 首頁頁尾連結改回文字。
3. 🟨 **然後**才 `docker compose down`(不加 `-v`,資料留著)。

順序反過來 = gateway 指向不存在的容器 → 下一次 reload `[emerg]` → 全平台中斷。

---

## 版本歷史

| 版本 | 日期 | 修改人 | 摘要 |
|---|---|---|---|
| v1.1 | 2026-12-22 | Benny + Claude | 適用版本改 0.4.0(M4a 統計儀表板)(Q-20261218-1416) |
| v1.0 | 2026-12-22 | Benny + Claude | 初版:首次上線 A–E、更新、備份、回滾(Q-20261218-1416) |
