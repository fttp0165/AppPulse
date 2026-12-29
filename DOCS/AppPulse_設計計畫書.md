# AppPulse 設計計畫書:CATS 全平台問題回報 / 功能需求中心

**建立日期:** 2026-12-18 14:16
**最後更新:** 2026-12-29 18:24
**版本:** v0.9
**專案:** AppPulse(`fttp0165/AppPulse`)
**對應問題:** Q-20261218-1416(做一個 App,讓 CATS 上每個 App 的「問題回報」都連到這裡,記錄使用者對各 Web App 的問題與功能需求;前端 HTML + Bootstrap,後端 FastAPI)
**產出日期時間:** 2026-12-22 09:45 (UTC+8)(v0.1 初版約 14:19 產出)
**性質:** what / why / how 合一的設計計畫書;核可後再拆開發計畫(任務表)與規格書

---

## 0. 一句話

**一個獨立 App,掛在 `catsapp.sporton.com.tw/feedback/`。各 App 的「問題回報」連結只要帶上 `?app=自己的代號`,使用者就會進到同一個頁面回報;各 App 的負責人在同一個後台處理、回覆。**

---

## 1. 為什麼要做

| 現況 | 問題 |
|---|---|
| 入口首頁頁尾寫「問題回報請洽系統管理員」 | 沒有紀錄,口頭或私訊,事後查不到 |
| sporton-core 自己有一套問題回報(`FB-000043` 那頁) | 只收 sporton-core 的回報;其他 10 個 App 各自沒有或各做一套 |
| 每個新 App 都要重做「表單 + 我的回報 + 對話 + 管理後台」 | 重複工,且使用者在每個系統看到的回報方式都不一樣 |

**目標:**

1. 使用者**一個地方**看自己對所有系統的回報與回覆。
2. 各 App 負責人**只看到自己 App 的回報**,能改狀態、回覆。
3. 新 App 接入**只要加一個連結**,不用寫任何後端程式。

**不做(第一版):** 工單排程 / 指派工時 / SLA、對外部客戶開放、取代 sporton-core 現有那套(見 §9 決定 3)。

---

## 2. 使用者與權限

| 角色 | 誰 | 能做什麼 | 從哪裡來 |
|---|---|---|---|
| **回報人** | 任何已登入 CATS 的人 | 新增回報、看**自己**的回報、在自己的回報裡留言、上傳截圖 | Keycloak 登入即有(不需開通) |
| **App 處理人** | 各 App 的負責人 | 看**被指派的 App** 的全部回報;改狀態、回覆、內部備註 | AppPulse 後台由管理員指定(存 `sub`) |
| **AppPulse 管理員** | 平台管理員 | 看全部;管理 App 清單與處理人 | Keycloak 群組 `/svc/apppulse-admin` |

🔴 **授權只看當次登入的 `sub` 與本地角色表,不看姓名、email**(憲法 Keycloak/OIDC 紅線第一條)。

**回報表單的系統清單依群組過濾(UI-4,2026-12-29):** 每個系統可設「需要的群組」(預設 = portal 的開通群組 `/svc/…`;統一入口、站內信、SENSE 程式發布、AppPulse 本身不設)。回報人只看到不設群組的系統與自己 token `groups` 裡有的系統;從某系統連過來(`?app=`)一律照預選;處理人與管理員看全部。🔴 這是**顯示用過濾,不是授權** —— 送出時不檢查群組(回報某系統的問題不需要那個系統的權限)。
姓名、email 可存作顯示與通知用(契約 §4.2,v1.36 起平台內互通)。

---

## 3. 使用者流程

```
 任一 App 頁面                         AppPulse (/feedback/)
 ─────────────                         ─────────────────────
 [問題回報] 連結 ──────────────────→  /feedback/new?app=rfwo&from=<目前網址>
                                         │ 未登入 → Keycloak SSO(多半已登入,無感)
                                         ▼
                                       上:回報表單(系統已預選 rfwo、來源網址自動帶入;送出前確認)
                                       下:我送出的回報(依系統分頁;點一筆展開、直接回覆)
                                         │ 送出
                                         ▼
                                       FB-000044 建立 ─→ 通知該 App 處理人(站內信,M3)
                                                           │
 回報人收到「新回覆」徽章 ←───────────── 處理人回覆 / 改狀態 ◀┘
```

### 3.1 頁面清單

| 路徑 | 頁面 | 對應截圖 |
|---|---|---|
| `/feedback/` | 首頁 = 新增回報(上)+ 我送出的回報(下,依系統分頁 `?sys=`、展開可回覆;UI-1 / UI-2,2026-12-22) | 截圖整頁 |
| `/feedback/new?app=…&from=…` | 同上,系統欄位預選、來源網址帶入 | — |
| `/feedback/t/FB-000044` | 單筆回報:內容、附件、對話串 | 截圖的「▶ 展開」 |
| `/feedback/manage/` | 處理人:我負責的 App 的回報清單(篩選系統 / 類型 / 狀態) | 新增 |
| `/feedback/admin/apps` | 管理員:App 清單、處理人 | 新增 |
| `/feedback/help` | 使用教學 | 截圖右上「使用教學」 |

### 3.2 表單欄位(沿用截圖,加兩欄)

| 欄位 | 必填 | 說明 |
|---|---|---|
| **系統** | ✅ | **新增**。下拉,由 `?app=` 預選;從首頁直接進來時要自己選 |
| 類型 | ✅ | 問題回報 / 功能需求 |
| 標題 | ✅ | 一句話,≤ 100 字 |
| 詳細說明 | ✅ | 富文字(粗體、斜體、底線、顏色、清單、對齊)—— 伺服器端消毒後才存 |
| 截圖 / 附件 | — | **新增**。png / jpg / pdf,單檔 ≤ 5 MB、最多 5 個;可直接貼上截圖 |
| 來源網址、瀏覽器 | 自動 | 不顯示為輸入欄,由 `from=` 與 User-Agent 帶入,給處理人重現用 |

### 3.3 狀態

`新回報` → `處理中` → `已完成`;任一階段可轉 `不處理`(須填理由)。回報人在 `已完成` / `不處理` 後再留言 → 自動回到 `處理中`。

---

## 4. 架構

架構圖:`DOCS/AppPulse_架構圖.svg`

```
 瀏覽器 ──HTTPS──→ portal-gateway (location /feedback/,不剝前綴)
                      │  cats-edge 網路
                      ▼
                 apppulse-web (FastAPI + Uvicorn, :8000)
                      │  apppulse-internal 網路(不上 cats-edge、不曝 port)
                      ▼
                 apppulse-pg (PostgreSQL 15)        附件:volume /data/uploads
                      
 apppulse-web ──OIDC──→ Keycloak (/auth/)
 apppulse-web ──S2S──→ cats-inbox 推送 API(M3,憑證待立案)
```

### 4.1 技術選型

| 層 | 選擇 | 理由 |
|---|---|---|
| 後端 | **FastAPI** + Uvicorn | Benny 指定(Q-20261218-1416) |
| 頁面 | **伺服器端渲染 Jinja2 模板**,不做 SPA | 表單 + 清單為主,不需要前端建置工具;CSRF 用表單 token 直接處理 |
| 前端樣式 | **Bootstrap 5.3**,vendored 進 repo、**零外部 CDN** | Benny 指定;沿用 portal《Bootstrap5導入計畫》§1.1 五條(附 LICENSE + sha256、`data-bs-theme="light"`) |
| 富文字編輯器 | **Quill 2**(vendored) | 輕量、工具列與截圖一致;輸出 HTML |
| HTML 消毒 | **nh3**(白名單標籤 / 屬性) | 憲法:使用者 HTML 輸出前必須消毒;在**寫入時**消毒,不信任前端 |
| 資料庫 | **PostgreSQL 15** + SQLAlchemy 2 + Alembic | 憲法資料庫版本紅線;migration 可回滾 |
| SSO | **Authlib**(OIDC Authorization Code + PKCE,confidential client) | RS256 + JWKS 驗簽;±30 秒時鐘容忍 |
| Session | **伺服器端 session**(存 PG,cookie 只放隨機 id) | 🔴 token 不得落地到瀏覽器;Starlette 內建的 SessionMiddleware 是簽章 cookie,會把內容放在瀏覽器,不用 |
| 容器 | 二段 Dockerfile,prebuilt image | 容器紅線:禁 `build: .` 邊跑邊編譯 |

### 4.2 掛載與 gateway

- 子路徑 **`/feedback/`**,**不剝前綴**(FastAPI 設 `root_path="/feedback"`,所有連結與靜態檔都帶前綴;與 `/inbox/`、`/rfwo/` 同型)。
- 上傳上限 `client_max_body_size 30M`(5 檔 × 5 MB + 表單)。
- 容器名 `apppulse-web`(不叫 `web`,避免和 PLM 撞名 —— rf-workorder T64 的教訓)。

---

## 5. 資料模型

```
apps                 系統清單(由管理員維護,首批照憲法系統清單建)
  slug PK            'rfwo'、'core'、'plm'…(= 掛載路徑去斜線)
  name_zh            '工作委託單'
  base_path          '/rfwo/'(驗 from= 用)
  is_active

app_handlers         誰負責哪個 App
  app_slug FK, user_sub, created_by_sub, created_at

tickets              回報
  id                 自增
  code               'FB-000001'(全平台流水號,唯一)
  app_slug FK, kind ('bug'|'feature'), title, body_html(已消毒)
  status ('new'|'in_progress'|'done'|'wontfix'), status_reason
  reporter_sub, reporter_name, reporter_email(顯示 / 通知用快取)
  source_url, user_agent
  created_at, updated_at

ticket_messages      對話串(回報人與處理人的留言、狀態變更紀錄)
  ticket_id FK, author_sub, author_name, body_html, is_internal(內部備註,回報人看不到)
  created_at

attachments          附件(檔案在 volume,DB 只存中繼資料)
  ticket_id FK, message_id FK nullable, filename, mime, size, sha256, storage_key

ticket_reads         「新回覆」徽章:每人每筆最後讀到哪
  ticket_id FK, user_sub, last_read_at

audit_log            誰在何時對哪筆做了什麼(狀態、指派、刪除)
```

截圖上的「對話 N」= `ticket_messages` 中非內部備註的筆數;「新回覆」= 有晚於 `ticket_reads.last_read_at` 的他人留言。

---

## 6. 各 App 怎麼接(接入成本)

### 6.1 必做:一個連結

> 給各 App 維運的完整說明(代號表、框架寫法、自我驗證、禁止事項):`DOCS/AppPulse_to_各App維運_通知_問題回報串接方式_20261229-1824.md`(2026-12-29,DOC-1)。

```html
<a href="/feedback/new?app=rfwo">問題回報</a>
```

- `app=` 填自己的代號(§5 `apps.slug`)。
- 來源網址**不必自己帶**:AppPulse 讀 `Referer`;App 想精確帶可加 `&from=` + 目前網址(URL 編碼)。
- 🔴 `from=` 只接受 `catsapp.sporton.com.tw` 底下、且路徑在該 App `base_path` 內的網址,其他值丟掉 —— 防止被當成開放轉址或塞惡意連結給處理人點。

### 6.2 選做(M4):浮動「回報」鈕

比照 cats-inbox 的浮動窗(portal 對齊指南 §8),提供一段可貼的片段,右下角一顆「回報」鈕。
第一版不做:連結就夠用,浮動鈕要每個 App 調 CSP,成本高。

### 6.3 不做:API 寫入

第一版不開放 App 以程式寫入回報(要 S2S 憑證,契約 §11)。有需求再立案。

---

## 7. 安全

| 項目 | 做法 |
|---|---|
| XSS | 富文字寫入時以 nh3 白名單消毒;模板一律自動跳脫;CSP `default-src 'self'` |
| CSRF | 所有 POST 帶表單 token(雙重提交 + SameSite=Lax cookie) |
| SQL | 一律 SQLAlchemy ORM / 參數化查詢 |
| 附件 | 驗副檔名 + 檔頭 magic bytes;以隨機 `storage_key` 存檔;下載時帶 `Content-Disposition: attachment` 與 `X-Content-Type-Options: nosniff`;下載前檢查權限(回報人本人 / 該 App 處理人 / 管理員) |
| 越權 | 每個讀寫都過同一個 `can_view(ticket, user)` / `can_manage(ticket, user)`;以測試逐條反向驗證 |
| 祕密 | client secret、DB 密碼、session 金鑰只走 `.env`,`.env.example` 列全 |
| Log | 應用 log 只記 `sub`,不記姓名、email、回報內容 |

---

## 8. 分期

| 期 | 內容 | 驗收 | 估時(Claude 寫程式 + Benny 驗收) |
|---|---|---|---|
| **M0 骨架** ✅ 2026-12-18 完成(`DOCS/dev-logs/2026-12-18_M0_專案骨架.md`;docker build 由 CI 驗) | repo 結構、FastAPI hello、Dockerfile、compose、PG、Alembic、CI(pytest + lint)、vendored Bootstrap / Quill | CI 綠;`docker compose up` 後 `/feedback/healthz` 回 200 | 1 天 |
| **M1 回報人** ✅ 2026-12-18 完成(`DOCS/dev-logs/2026-12-18_M1_回報人功能.md`;真 Keycloak 待 M3 冒煙) | SSO 登入、新增回報(含 `?app=`)、我送出的回報、單筆頁 + 留言、附件 | 截圖頁面的功能全部可用(本機假 IdP) | 2–3 天 |
| **M2 處理人** ✅ 2026-12-22 完成(`DOCS/dev-logs/2026-12-22_M2_處理人後台.md`) | 處理人清單 / 篩選、改狀態、回覆、內部備註、新回覆徽章、管理員維護 App 與處理人 | 處理人只看得到自己的 App(反向測試) | 2 天 |
| **M3 上線** 🔨 2026-12-22 repo 端備妥、VM 未執行(`DOCS/dev-logs/2026-12-22_M3_上線接入.md`;逐步指令見 `DOCS/AppPulse_部署手冊.md`) | portal 建 client、cats-edge、gateway 路由、冒煙、首頁頁尾連結改指向 `/feedback/` | 依《新App接入SSO指南》步驟 2–8 | 1 天 + 低峰窗口 |
| **M4 擴充** 🔨 統計儀表板 ✅ 2026-12-22(M4a,`DOCS/dev-logs/2026-12-22_M4a_統計儀表板.md`);站內信等 cats-inbox 推送憑證、換連結等 M3 上線、浮動鈕暫緩(§6.2) | 站內信通知(cats-inbox 推送 API)、各 App 換連結、浮動鈕、統計儀表板 | 逐 App | 各 App 0.5 小時(只換連結) |

---

## 9. 決定(採建議值;不同意請直接回編號)

| 編號 | 題目 | 採用 | 理由 |
|---|---|---|---|
| Q-20261218-1416-1 | 掛載路徑 | **`/feedback/`** | 使用者看得懂;repo 名 AppPulse 不影響網址 |
| Q-20261218-1416-2 | 誰是各 App 處理人 | **先全部由管理員處理**,再由管理員在後台逐 App 指定 | 第一版不必先問齊 11 個 App 的負責人 |
| Q-20261218-1416-3 | sporton-core 既有的問題回報 | **第一版並存,不搬資料**;日後要合併,另立案並取得 sporton_core 書面同意 | 雙邊契約:動 sporton_core 介面須對方書面同意 |
| Q-20261218-1416-4 | 回報人看得到別人的回報嗎 | **看不到**,只看自己的 | 回報可能含個資截圖;要公開「已知問題」另做 |

**契約偏離(Benny 決定,不採預設值代決):**

| 編號 | 題目 | 決定 | 理由 | 後續 |
|---|---|---|---|---|
| Q-20261218-1416-5 | 登入即可回報、不需開通?(偏離契約 §4 第 3 條「首登零角色 → 待開通頁」) | ✅ **核可偏離**(Benny 2026-12-22):任何登入者都能回報;只能看自己的回報 | 回報入口要是還得先開通,使用者遇到問題時就回報不了;cats-inbox 首登授 `reader` 是經核可的先例(DI-2) | M3 申請 client 時,寫進申請函並請 portal 登記在契約 §6(開通政策偏離) |

---

## 10. portal 側要配合的事(M3 才動,現在不動)

1. `idp/bootstrap/client-apppulse.sh`:confidential client `apppulse`。以下三個值**都沒有結尾斜線**,逐字登記:
   - redirect URI:`https://catsapp.sporton.com.tw/feedback/oidc/callback`
   - post logout:`https://catsapp.sporton.com.tw/feedback/logged-out`
   - front-channel logout:`https://catsapp.sporton.com.tw/feedback/oidc/frontchannel-logout`(`session.required=true`)
   - mapper:`groups`(判斷管理員)、`name_zh`(中文姓名)
   - session 形態聲明(契約 §10.2):**伺服器 session**(cookie 只放 session id)
2. Keycloak 群組 `/svc/apppulse-admin`。
3. gateway `location /feedback/`(不剝前綴、30M、低峰 `ops/gateway-apply.sh`)。
4. 首頁頁尾「問題回報請洽系統管理員」→ 連到 `/feedback/`。
5. 登記:憲法系統清單、契約 §9、對齊指南 §7。

---

## 版本歷史

| 版本 | 日期 | 修改人 | 摘要 |
|---|---|---|---|
| v0.9 | 2026-12-29 | Benny + Claude | §6.1 指向給各 App 的串接通知(DOC-1;Q-20261218-1416) |
| v0.8 | 2026-12-29 | Benny + Claude | §2 補回報表單系統清單依群組過濾(UI-4,版本 0.6.0,含 migration 0004;Q-20261218-1416) |
| v0.7 | 2026-12-22 | Benny + Claude | §3 首頁改上下疊、我送出的回報依系統分頁與展開回覆、送出前確認(UI-1 / UI-2,版本 0.5.0;Q-20261218-1416) |
| v0.6 | 2026-12-22 | Benny + Claude | §8 M4:統計儀表板(M4a)完成,`/feedback/stats/`,版本 0.4.0(Q-20261218-1416) |
| v0.5 | 2026-12-22 | Benny + Claude | §8 M3 標記進行中:申請函、部署手冊、portal 分支 `claude/sso-apppulse`(client 腳本、群組、gateway 註解預備段、契約 §6 / §9 登記)備妥,VM 未執行(Q-20261218-1416) |
| v0.4 | 2026-12-22 | Benny + Claude | §8 M2 標記完成;§9 Q-20261218-1416-5 Benny 核可(登入即可回報,屬契約 §4 第 3 條偏離,M3 申請時登記)(Q-20261218-1416) |
| v0.3 | 2026-12-18 | Benny + Claude | §8 M1 標記完成;§9 新增待決題 Q-20261218-1416-5(登入即可回報 = 契約偏離);§10 補上要登記的三個網址與 mapper(Q-20261218-1416) |
| v0.2 | 2026-12-18 | Benny + Claude | Benny 核可(Q-20261218-1416);§8 M0 標記完成 |
| v0.1 | 2026-12-18 | Benny + Claude | 初版草案(Q-20261218-1416):定位、權限、流程、FastAPI + Bootstrap 架構、資料模型、接入方式、安全、分期、四題採建議值 |
