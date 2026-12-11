# MUSE Builder — 新版深度解析版式（2026-12-11）

MUSE 分支專用 Builder（`production/runner/build_review_html.py`，blob `0b5eac5b…`）
自 2026-12-11 起原生輸出使用者核准的新版深度解析版式，不再需要事後直接改版。
main 的正式 Builder 不受影響；本 Builder 未經 main 治理核准，僅供 MUSE 分支模擬／審核版使用。

## 新版式（使用者 2026-12-11 核准，適用之後每份早報）

- 深度解析頂部加「⏱ 五句速讀」：每點一句結論。
- 五大點各為可折疊 `<details class="market-analysis-layer muse-layer">`，
  **預設全部收起（含第一點）**，點開才看事件／推論／應對。
- 每個事件一張小卡（`.muse-event`，左紅線、留白加大）；群組標籤為 `<h4>`。
- 事件卡可貼方向標籤（`.muse-tag`）：利空／觀望，方向明確者才貼；
  推論與應對不貼標籤。
- 總結 400 字以內是寫稿規則（寫稿者遵守），Builder 不設硬性關卡。

## 新合約：結構化輸入（寫稿者提供）

小標題（例如「Nvidia 出口管制調查」）是編輯判斷，原文裡沒有，程式無法從文字猜出，
所以新版式吃結構化輸入，不是文字解析。`muse-sim/builder-adapter.py` 會把以下兩個
可選欄位從 `editorial.json` 原樣傳進 Builder 輸入：

- `market_analysis_takeaways`：`[{layer, label, takeaway}]`，五層各一句結論。
  五句齊全時才顯示五句速讀；缺任何一句就不顯示該條速讀。
- `market_analysis_structured`：每層一組有序群組
  `{group, items: [{sub, text, tag}]}`。
  - `group`：事件／推論／應對／先做什麼／分批加碼條件／重新防禦條件／失效條件／情境。
  - `sub`：小標題文字（不含 ▪️ 符號）；純文字段為 `null`。
  - `tag`：`"利空"`／`"觀望"`／`null`；僅接受於事件項目。
  - Builder 會嚴格驗證形狀，不合規就明確報錯，不靜默降級。

## 回退行為（向後相容）

- 兩個欄位都不存在時，Builder 完全照舊輸出：五層各為一段純文字 `<p>`，
  無速讀、無折疊、無卡片。已驗證：同一輸入下，新版 Builder 與舊版 MUSE Builder
  （blob `0a0be324…`）的可見內容逐字相同，僅 provenance 註解的 Builder blob 不同。
- 既有 `market_analysis.paragraphs` 欄位不動，仍為回退來源與收據文字來源。

## 驗證（2026-12-11，測試庫 `builder-run18/test-repo`）

- Test B（結構化）：以 12/11 測試輸入跑改版 Builder，
  輸出與直接編輯 #7 版逐字一致：5 個 details、0 個 open 屬性、35 張事件卡、
  15 個標籤（9 利空／6 觀望）、5 句速讀、總結 396 字元、44/44 連結、標籤平衡；
  其餘區段逐位元組一致（僅 provenance 註解的 Builder blob 與收據欄位不同，
  以及總結末尾多一個無害的 `<br/>`、details 屬性序列化順序不同）。
- Test C（回退）：以不含結構化欄位的原始輸入跑改版 Builder 與舊版 MUSE Builder，
  可見內容逐字相同。
- 測試庫加深取得釘選行事曆提交 `b3605661`（本地測試同步提交，非 main 提交）後才跑通；
  fixture 的釘選提交未改。
