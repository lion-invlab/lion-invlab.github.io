# 2026-12-11 早報 — 使用者直接編輯（無 Builder 重跑）

- 時間：2026-12-11 07:05 台北，使用者指示「直接修改審核版就好 不用再 run」
- 編輯方式：直接編輯審核版 HTML（edit_1211_direct.py），未執行 Builder；builder-input.json 未動（仍為 Builder 產出時的 fixture）。
- 改動內容：
  - 總結精簡：同樣 3 點，實質內容、數字與觸發條件全數保留，行話改白話；summary_points 約 1005 → 941 字元。
  - 深度解析五大層：每層由一段長文拆成小段，附小標題（第 1–4 層：事實／推論／應對；第 5 層：事實／推論／先做什麼／分批加碼條件／重新防禦條件／失效條件／情境），文字略為精簡（market_analysis 約 2967 → 2890 字元）。
  - 標題、數字、觸發值、連結、行情、行事曆、新聞皆未動。
- 驗證：HTML 標籤平衡、無巢狀 `<p>`、禁用語（「之後再觀察」「持續關注」）0 處；editorial.json 同步改動（僅 summary_points 與 market_analysis 兩鍵）。
- 檔案：muse-sim/2026-12-11-review-builder.html（389,322 bytes，編輯前 389,420）、muse-sim/2026-12-11-editorial.json；原檔備份於 /tmp/2026-12-11-review-builder.orig.html、/tmp/2026-12-11-editorial.orig.json。
- 交付：MUSE 分支本提交；main 僅 preview/main/2026-12-11-review-muse.html（與本檔逐位元組一致），非正式發布。

## 直接編輯 #2 — 2026-12-11 07:20 台北（使用者截圖指示）

- 指示：深度解析多事件段落按事件分段（附小標題），五層皆比照辦理；總結更精簡，且總結內不再贅述指數行情漲跌幅。
- 編輯方式：直接編輯審核版 HTML（edit_1211_direct2.py），未執行 Builder；builder-input.json 未動。
- 改動內容：
  - 總結精簡：3 點保留，904 → 739 字元；移除總結內全部指數／板塊漲跌幅（道瓊／標普／那斯達克 -3%、半導體／科技 -3.51%／-4.15%、VIX／金銀 %），主因、FedWatch 機率、2 年期 4.769%、關鍵樞紐與應對條件全數保留。
  - 深度解析五層按事件分段：political 8 段、policy_industry 8 段、macro 7 段、markets 7 段、strategy 11 段；每段附小標題（例：Nvidia 出口管制調查／Nscale／撥款／瑞士央行；策略情境拆為基準／風險／嚴重）。
  - 其餘內容（標題、行情、行事曆、新聞、連結、📌 美股觀察、五點核心觀察）皆未動。
- 驗證：HTML 標籤平衡、無巢狀 `<p>`；editorial.json 同步改動（僅 summary_points 與 market_analysis 兩鍵，market_analysis 2890 → 3192 字元，增長僅因小標題）。
- 檔案：muse-sim/2026-12-11-review-builder.html（390,121 bytes，編輯前 389,322）、muse-sim/2026-12-11-editorial.json；原檔備份於 /tmp/2026-12-11-review-builder.edit1.html、/tmp/2026-12-11-editorial.edit1.json。
- 交付：MUSE 分支本提交；main 僅 preview/main/2026-12-11-review-muse.html（與本檔逐位元組一致），非正式發布。

## 直接編輯 #4 — 2026-12-11 07:37 台北（使用者指示）

- 指示：(1) 深度解析「事實」改叫「事件」；(2) 總結不要再拆成事實／推論／應對，總結更精簡。
- 編輯方式：直接編輯審核版 HTML（edit_1211_direct4.py），未執行 Builder；builder-input.json 未動。
- 改動內容：
  - 深度解析五層皆改為使用者指定的版式：群組標籤（「事件 ｜」「推論 ｜」「應對 ｜」等）獨立一行，下方每個事件各一段、前面加 ▪️ 小標題（例：▪️Nvidia 出口管制調查／▪️Nscale 暫停建設／▪️美國政府撥款／▪️瑞士央行；策略情境拆為 ▪️基準／▪️風險／▪️嚴重）；單一事件的群組為標籤行＋純文字段。
  - 「事實」→「事件」：五層皆改，HTML 內「事件 ｜」5 處、「事實 ｜」0 處；editorial.json market_analysis 五層皆由「事實：」改為「事件：」。
  - 總結改寫：不再拆成事實／推論／應對，三點各寫成一段緊湊文字，739 → 559 字元；總結內仍無指數漲跌幅贅述。
  - 其餘內容（標題、數字、觸發值、連結、行情、行事曆、新聞）皆未動。
- 驗證：HTML 標籤平衡、無巢狀 `<p>`；editorial.json 同步改動（僅 summary_points 與 market_analysis 兩鍵）。
- 檔案：muse-sim/2026-12-11-review-builder.html（390,116 bytes，編輯前 390,121）、muse-sim/2026-12-11-editorial.json；原檔備份於 /tmp/2026-12-11-review-builder.edit2.html、/tmp/2026-12-11-editorial.edit2.json。
- 交付：MUSE 分支本提交；main 僅 preview/main/2026-12-11-review-muse.html（與本檔逐位元組一致），非正式發布。

## 直接編輯 #5 — 2026-12-11 07:47 台北（使用者指示）

- 指示：之後總結請控制在 400 字以內（標題＋內文合計）。
- 編輯方式：直接編輯審核版 HTML（edit_1211_direct5.py），未執行 Builder；builder-input.json 未動。
- 改動內容：
  - 總結三點全部改寫更短：559 → 390 字元（標題＋內文合計 396 字元，低於 400 字上限）；仍不拆成事實／推論／應對，仍無指數漲跌幅贅述；主因、FedWatch 76.3%、2 年期 4.769%、關鍵樞紐與應對條件全數保留。
  - 其餘內容（標題、深度解析事件／▪️版式、行情、行事曆、新聞、連結）皆未動。
- 驗證：HTML 標籤平衡、無巢狀 `<p>`；editorial.json 同步改動（僅 summary_points 一鍵）。
- 檔案：muse-sim/2026-12-11-review-builder.html（389,743 bytes，編輯前 390,116）、muse-sim/2026-12-11-editorial.json；原檔備份於 /tmp/2026-12-11-review-builder.edit4.html、/tmp/2026-12-11-editorial.edit4.json。
- 交付：MUSE 分支本提交；main 僅 preview/main/2026-12-11-review-muse.html（與本檔逐位元組一致），非正式發布。

## 直接編輯 #6 — 2026-12-11 08:00 台北（使用者指示）

- 指示：市場深度解析過長、容易產生閱讀障礙；使用者核准試看版式（「很棒 就這樣改」）。
- 編輯方式：直接編輯審核版 HTML（edit_1211_direct6.py），未執行 Builder；builder-input.json 未動。
- 改動內容（僅深度解析區，文字一字未改）：
  - 深度解析頂部新增「⏱ 五句速讀」：每點一句結論（政治／政策／宏觀／市場／策略）。
  - 五層改為可折疊 <details class="market-analysis-layer muse-layer">：第一層預設展開，其餘四層收起；summary 顯示層標題＋一句結論。
  - 35 個事件卡片（.muse-event），群組標籤改為 <h4>（事件／推論／應對／先做什麼／分批加碼條件／重新防禦條件／失效條件／情境）。
  - 方向標籤僅貼在「事件」項目：9 個利空、6 個觀望；推論／應對不貼標籤。
  - 新增限定範圍 CSS（.muse-speed／details.muse-layer／.muse-event／.muse-tag）；既有 .event 類別未動（屬另一區段）。
  - 總結仍為 396 字元、標題不變、44 項 Investing.com 連結完整。
- 驗證：HTML 標籤平衡；editorial.json 同步改動（僅新增 market_analysis_takeaways 5 項與 market_analysis_layout 註記）。
- 檔案：muse-sim/2026-12-11-review-builder.html（394,558 bytes，編輯前 389,743）、muse-sim/2026-12-11-editorial.json；原檔備份於 /tmp/2026-12-11-review-builder.edit5.html、/tmp/2026-12-11-editorial.edit5.json。
- 交付：MUSE 分支本提交；main 僅 preview/main/2026-12-11-review-muse.html（與本檔逐位元組一致），非正式發布。

## 直接編輯 #7 — 2026-12-11 08:10 台北（使用者指示）

- 指示：深度解析五層預設應全部收折（包含第一層）。
- 編輯方式：直接編輯審核版 HTML，未執行 Builder；builder-input.json 與 editorial.json 未動（開闔狀態不記錄於 editorial）。
- 改動內容（僅一處）：移除第一層（政治）<details> 的 `open` 屬性；五層現皆預設收起，僅顯示標題＋一句結論。
- 驗證：市場深度解析區內具 `open` 屬性的 <details> 為 0 處；五句速讀、35 張事件卡、15 個方向標籤、總結 396 字元皆未動。
- 檔案：muse-sim/2026-12-11-review-builder.html（394,553 bytes，編輯前 394,558）；原檔備份於 /tmp/2026-12-11-review-builder.edit6.html。
- 交付：MUSE 分支本提交；main 僅 preview/main/2026-12-11-review-muse.html（與本檔逐位元組一致），非正式發布。
