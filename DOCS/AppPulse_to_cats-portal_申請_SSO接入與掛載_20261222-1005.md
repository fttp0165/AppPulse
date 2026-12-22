**建立日期:** 2026-12-22 10:05
**最後更新:** 2026-12-22 10:05
**版本:** v1.0(正式發文)
**From(發文專案):** AppPulse(CATS 全平台問題回報 / 功能需求中心)
**To(收文專案):** cats-portal 維運(統一入口平台)
**發文日期時間:** 2026-12-22 10:05 (UTC+8)
**回覆對象:** —(首次發文,非回覆)
**對應問題:** Q-20261218-1416(建問題回報中心 App);Q-20261218-1416-5(登入即可回報,Benny 2026-12-22 核可)

# AppPulse 致 cats-portal — 申請 SSO 接入與 gateway 掛載

**依據文件:** 貴方《帳號系統接入契約(SSO / OIDC)》**v4.33**(2026-12-17 16:40)、
《App 服務對齊指南》**v1.13**、《新 App 接入 SSO 指南》**v1.0**

---

## 零、一句話

AppPulse 是 CATS 各系統「問題回報」連結的共同落點:使用者在這裡回報任何一個系統的問題或功能需求,
該系統的處理人在這裡回覆。申請一支 **confidential client `apppulse`** 與子路徑 **`/feedback/`**(保留前綴)。
session 存在伺服器端(PostgreSQL),依 §10 提供 front-channel logout 端點。
程式側已完成並以 116 項離線測試驗證(AppPulse repo `main`,CI 綠燈);**真 Keycloak 尚未接過**,client 建立後要跑 §7 冒煙。

## 壹、我方是什麼

- 回報人:任何登入者都能送出回報、看自己的回報與回覆、補充留言。
- 處理人:由 AppPulse 管理員在 AppPulse 後台逐系統指定(存 `sub`),看得到、處理得了被指派系統的回報。
- 管理員:`/svc/apppulse-admin` 群組成員,看全部回報、維護系統清單與處理人。
- 設計計畫書:AppPulse repo `DOCS/AppPulse_設計計畫書.md` v0.4。

## 貳、申請項目(指南步驟 1 的九項)

| # | 項目 | 內容 |
|---|---|---|
| 1 | `client_id` | `apppulse` |
| 2 | 型別 | **confidential**(後端 `/feedback/oidc/callback` 執行授權碼交換;PKCE S256 照開) |
| 3 | redirect URI | `https://catsapp.sporton.com.tw/feedback/oidc/callback`(單值,**沒有結尾斜線**) |
| 4 | session 形態 + front-channel | **cookie / 伺服器 session**(cookie `apppulse_session` 只放隨機 token,資料在 PostgreSQL)→ front-channel URL `https://catsapp.sporton.com.tw/feedback/oidc/frontchannel-logout`(**沒有結尾斜線**,`session.required=true`) |
| 5 | post-logout 導回頁 | `https://catsapp.sporton.com.tw/feedback/logged-out`(**沒有結尾斜線**;是「已登出」頁,不是首頁 —— 落首頁會被立刻導回登入) |
| 6 | claims / mapper | `groups`(`full.path=true`;判斷管理員 `/svc/apppulse-admin`)、`name_zh`(中文姓名,`multivalued=false`) |
| 7 | 掛載路徑 + 剝不剝前綴 | `/feedback/`,**保留前綴**(`proxy_pass` 不加尾斜線;AppPulse 的路由全部帶 `/feedback`) |
| 8 | 上游 | `apppulse-web:8000`(container_name 與 cats-edge 上的名字都是 `apppulse-web`) |
| 9 | 特殊需求 | 上傳上限 **30m**(附件每筆 ≤5 MB、最多 5 個,加表單其他欄位);逾時用預設值即可(沒有長請求) |

🔴 三個網址都**沒有結尾斜線**,與 training / sense-bookmark 的 redirect URI 相反。路由出處:AppPulse `app/routes/auth.py`。

## 參、請貴方裁示

**無待裁示題。** 唯一的契約偏離已由 Benny 核可,這裡只請登記:

- **Q-20261218-1416-5:登入即可回報、不需開通**(偏離契約 §4 第 3 條「首登零角色 → 403 待開通頁」)。
  - Benny 2026-12-22 核可。
  - 理由:回報入口若要先開通,使用者遇到問題時就回報不了。先例是 cats-inbox 首登自動授 `reader`(DI-2)。
  - 範圍:任何登入者只能看到**自己的**回報;處理人和管理員的權限照 deny-by-default(處理人要由管理員指定,管理員要在群組裡)。
  - 請登記在契約 §6 AppPulse 那一列。

## 肆、我方已完成的契約義務(程式側)

| 條文 | 做法 | 證據(AppPulse repo) |
|---|---|---|
| §4 第 1 條、§0 | Authorization Code + PKCE S256;RS256 驗簽(Authlib,JWKS 走內部位址) | `app/oidc.py`、`tests/test_auth.py` |
| §4.2(v4.0) | 身分只認 `sub`;姓名、email 存在回報上當顯示用 | `app/models.py` |
| §4 第 3 條 | **偏離**:登入即可回報(見參) | 設計計畫書 §9 |
| §4 第 4 條 | 處理人由 AppPulse 後台指定;管理員看群組 | `tests/test_manage.py`(反向測試) |
| §3.2、§3.3 | ±30 秒;**伺服器端 refresh**(到期前 15 秒續期;被拒即刪本地 session;Keycloak 連不上不登出) | `app/oidc.py` `ensure_fresh()` |
| §2.4 | token / JWKS 走 `http://keycloak:8080/auth/realms/sporton`,`iss` 保持對外字串 | `app/oidc.py` `endpoints()` |
| §4 第 7 條 | 未登入 303 到登入;角色不足 403;別人的回報 404(不洩漏編號存在) | `tests/test_tickets.py` |
| §4.10 | token 只在伺服器 session;前端 JS 全部 vendored,沒有外部 CDN | `tests/test_vendor.py` |
| §10.3 / §10.3a | `GET /feedback/oidc/frontchannel-logout`:免認證、冪等、回 204、只刪 session;收 `iss` / `sid`,`iss` 不符不刪 | `tests/test_auth.py` |
| §4 第 9 條 | 測試只用假帳號(`test-*`) | `tests/` |

⚠ **§4 第 11 條(自家停用能力):** AppPulse 沒有逐人停用功能。Keycloak 停用帳號後,下一次 refresh 被拒即登出(≤5 分鐘)。
處理人可在 AppPulse 後台移除,立即生效。

## 伍、部署(步驟 4,我方負責)

- 部署目錄:`/opt/apppulse`(VM `cats-platform`)。
- `apppulse-web`:只上 `cats-edge` + 內部網路 `apppulse-internal`,只 `expose 8000`,**不發布 port**。
- `apppulse-pg`(`postgres:15.15-alpine`):只在 `apppulse-internal`(`internal: true`),不上 cats-edge、不曝 port。
- 健康檢查:`http://apppulse-web:8000/feedback/healthz` → `{"status":"ok","version":"0.3.0","db":"ok"}`。
- 步驟手冊:AppPulse repo `DOCS/AppPulse_部署手冊.md`。

## 陸、交付後我方要做的事

1. 收到 `idp/.env.keycloak.apppulse`(安全管道)→ 把 secret 填進 `/opt/apppulse/.env`。
2. 起容器,在 portal-gateway 裡驗兩行前置(見部署手冊 B 節)。
3. 貴方解註 gateway 預備段、低峰套用後,一起跑 §7 冒煙,結果回報。

## 版本歷史

| 版本 | 日期 | 修改人 | 摘要 |
|---|---|---|---|
| v1.0 | 2026-12-22 | Benny + Claude | 正式發文(Q-20261218-1416) |
