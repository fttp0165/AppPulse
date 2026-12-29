# 通知:各 App 的「問題回報」改連到 AppPulse(串接方式)

**From(發文專案):** AppPulse(CATS 問題回報 / 功能需求中心)  
**To(收文專案):**   CATS 各 App 維運(Sporton Core、PLM、RF 工作委託單、Compliance、法規資料庫、SENSE-Bookmark、SENSE 程式發布平台、程式分享平台、問卷調查、教育訓練、站內信、統一入口)  
**發文日期時間:**   2026-12-29 18:24 (UTC+8)  
**回覆對象:**       無(主動通知)  
**對應問題:**       Q-20261218-1416(AppPulse 建置與上線)  
**建立日期:** 2026-12-29 18:24  
**最後更新:** 2026-12-29 18:24  
**版本:** v1.0

---

> **一句話:** 在你的 App 頁首或頁尾加**一個連結**就完成串接。
> 約 5 分鐘,外加你自己的換版。**不用寫後端、不用申請 client、不用改 CSP、不用回覆這封信。**

AppPulse 已在 `https://catsapp.sporton.com.tw/feedback/` 上線(2026-12-22 起,現行 `0.6.0`)。
使用者在 AppPulse 送出問題或功能需求、追蹤處理進度;各 App 的處理人在 AppPulse 回覆。
大家都在同一個網域、同一個 SSO,使用者點過來**不用再登入**。

---

## 一、要做的事:加一個連結

```html
<a href="/feedback/new?app=你的代號" target="_blank" rel="noopener">問題回報</a>
```

- 把 `你的代號` 換成第二節表裡你那一列的值,例如 RF 工作委託單是 `rfwo`。
- 用**相對網址** `/feedback/...`:所有 App 都在 `catsapp.sporton.com.tw` 底下。
- 建議 `target="_blank"`:使用者回報時不會丟掉正在填的畫面。
- 🔴 **不要加 `rel="noreferrer"`**:AppPulse 靠瀏覽器送的 Referer 記下「使用者是在哪一頁遇到問題」,`noreferrer` 會把它拿掉。`noopener` 不影響。
- 放在每一頁都看得到的位置(頁首導覽列或頁尾),文字統一寫「問題回報」。

各框架的寫法(擇一):

```html
<!-- Django 範本 -->
<a href="/feedback/new?app=rfwo" target="_blank" rel="noopener">問題回報</a>

<!-- Jinja2 / FastAPI -->
<a href="/feedback/new?app=training" target="_blank" rel="noopener">問題回報</a>
```

```jsx
// React
<a href="/feedback/new?app=specdb" target="_blank" rel="noopener">問題回報</a>
```

---

## 二、各 App 的代號

| App | 代號(`app=`) | 下拉選單只給誰看(見第四節) |
|---|---|---|
| 統一入口(首頁 / 帳號設定) | `portal` | 所有人 |
| Sporton Core | `core` | `/svc/core` |
| PLM | `plm` | `/svc/plm` |
| RF 工作委託單 | `rfwo` | `/svc/rfwo` |
| Compliance(TRF / 工單 / 報告) | `compliance` | `/svc/compliance` |
| 法規資料庫 | `specdb` | `/svc/specdb` |
| SENSE-Bookmark | `sense-bookmark` | `/svc/sense-bookmark` |
| SENSE 程式發布平台 | `sense` | 所有人 |
| 程式分享平台 | `upload` | `/svc/upload` |
| 問卷調查 | `survey` | `/svc/survey` |
| 教育訓練 | `training` | `/svc/training` |
| 站內信 | `inbox` | 所有人 |

不在表上的 App:見第六節。

---

## 三、(選做)更精確地帶來源網址

不做任何事時,AppPulse 從 **Referer** 取得使用者點連結那一頁的網址,處理人在回報裡看得到「來源頁面」。
以下兩種情況可以自己用 `from=` 帶:

1. 你的 App 回應標頭設了 `Referrer-Policy: no-referrer`(瀏覽器不送 Referer)。
2. 單頁應用(SPA)想帶**目前的畫面網址**(含查詢參數),而不是最初載入的那一頁。

```js
// 點「問題回報」時才組網址,帶的就是當下的畫面
link.addEventListener("click", function () {
  link.href = "/feedback/new?app=rfwo&from=" + encodeURIComponent(location.pathname + location.search);
});
```

`from=` 的規則(AppPulse 端檢查,不合就丟掉、不報錯):
- 只收 `catsapp.sporton.com.tw` 的網址,或 `/` 開頭的路徑。
- 路徑必須在你的 App 底下,例如 `rfwo` 只收 `/rfwo/...`。
- 最多 500 字。
- 🔴 **不要把個資放進網址**(姓名、email、身分證號)。來源網址會顯示給處理人看。

---

## 四、使用者點了之後會看到什麼

1. 已登入 CATS 就直接進 AppPulse;沒登入先到 CATS 登入頁,登入後回來。**不需要開通,登入就能回報。**
2. 回報表單的「系統」欄**已預選你的 App**。
3. 使用者填類型(問題回報 / 功能需求)、標題、說明,可貼截圖;送出前會跳確認視窗。
4. 送出後得到 `FB-` 開頭的編號,在「我送出的回報」追蹤狀態、看處理人回覆、補充說明。

**關於下拉選單的群組過濾(2026-12-29 起):** 使用者**自己打開** AppPulse 時,「系統」下拉選單只列他在入口開通過的系統(第二節右欄)。
**從你的 App 的連結點過來時不受這個限制**,一律預選你的 App。所以加了連結之後,你的使用者就算群組資料不齊也回報得了。

---

## 五、誰來處理你的 App 的回報

- **預設由 AppPulse 平台管理員處理。**
- 要由你們自己的人處理:把處理人的**帳號**告訴 AppPulse 管理員(Benny)。對方要**先登入 AppPulse 一次**,管理員才挑得到他。
- 處理人登入 AppPulse 會多出「處理回報」與「統計」兩個選單:只看得到被指派的 App 的回報,可以回覆、寫內部備註(回報人看不到)、改狀態(新回報 / 處理中 / 已完成 / 不處理)。
- ⚠ **目前沒有通知**:站內信推送還沒接上,處理人要自己開「處理回報」看新的回報。接上之後會另外通知,屆時不用改任何東西。

---

## 六、新的 App(不在第二節表上)

1. 請 AppPulse 管理員在「系統管理」→「新增系統」建一列:代號(小寫英數與連字號)、中文名稱、掛載路徑(例如 `/instrument/`)、需要的群組(例如 `/svc/instrument`;空白 = 所有人看得到)。
2. 照第一節加連結,`app=` 填同一個代號。

---

## 七、加好之後自己驗一次(約 2 分鐘)

1. 在你的 App 任一頁點「問題回報」→ 開到 AppPulse,「系統」欄是你的 App。
2. 標題寫「串接測試」送出 → 拿到 `FB-` 編號。
3. 把編號告訴 AppPulse 管理員:他打開那一筆,確認「來源頁面」是你剛才那一頁,再把它標成「不處理」(理由寫「串接測試」)。

---

## 八、不要做的事

| 不要 | 為什麼 |
|---|---|
| 用 `<iframe>` 把 AppPulse 嵌進你的頁面 | AppPulse 送 `frame-ancestors 'none'`,瀏覽器會擋 |
| 加 `rel="noreferrer"` | 處理人會看不到使用者是在哪一頁遇到問題 |
| 在網址帶使用者資料(`?user=`、`?email=`) | AppPulse 只認 SSO 登入身分,帶了也不會用,還會把個資留在瀏覽紀錄與 log |
| 用程式呼叫 AppPulse 建立回報 | 第一版不開放 API 寫入(要服務間憑證);有需求請另外提 |

---

## 附註

- 統一入口首頁的「問題回報」由 cats-portal 在冒煙測試通過後加上(待辦 LAND-APPPULSE),入口不用另外處理。
- 有問題請在 AppPulse 回報,系統選「AppPulse 問題回報(本系統)」。

## 版本歷史

| 版本 | 日期 | 修改人 | 摘要 |
|---|---|---|---|
| v1.0 | 2026-12-29 | Benny + Claude | 初版(Q-20261218-1416):串接方式、代號表、來源網址、群組過濾、處理人、新 App、自我驗證、禁止事項 |
