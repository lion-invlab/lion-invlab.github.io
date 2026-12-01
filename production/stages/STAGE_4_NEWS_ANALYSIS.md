# Stage 4｜新聞與市場分析
版本：Main E2E v1.3（2026-11-28）

## 開工前讀取本階段 WR
- 開始工作前完整讀取本文件，確認可讀後直接執行新聞整理及市場分析。
- 不要求 WR、Git blob SHA、worker attestation 或上游 WR 證明。
- Stage 4 使用同一 Run 的 Stage 2 行情及 Stage 3 行事曆／財報成果；完成新聞與分析後直接交付 Stage 5。

## 輸入
Stage 2 凍結行情與 FedWatch、Stage 3 行事曆／財報投影、同一 Run 的 `stage4-research-bundle.json` 及來源資料、核准新聞來源及台灣時間截稿窗口。編輯內容 JSON 必須攜帶 `run_id`、`market_snapshot_sha256`、`research_bundle_sha256` 三個必填綁定欄位；Stage 4 直接使用同一 Run 的研究包及行情快照，不重複驗證上游 receipt SHA。

## 新聞
## FedWatch 政策情境判讀（強制）
- 分析前先讀取同一 Run Stage 2 FedWatch 的 `current_target_range`，並以最近一次 FOMC 官方政策聲明核實現行聯邦基金利率目標區間；不得直接照抄頁面 outcome 標籤作為「維持／升息／降息」結論。
- 逐一比較各目標 `rate_range` 與現行區間：相同區間＝維持不變；上移 0.25 個百分點＝升息一碼；下移 0.25 個百分點＝降息一碼。若原始 outcome 與區間比較結果不一致，保留原始擷取證據，分析文字採正確區間對應並揭露來源標籤衝突。
- 總結、宏觀分析及策略必須一致呈現現行區間、下次會議日期、維持／升息／降息機率；明確指出市場主定價及其對殖利率、美元、股市估值的可能傳導。不得將「維持目前利率」與「維持某個非現行目標區間」混為一談。
- Global Focus News 目標 5 則，主要來自鉅亨網及 Investing.com，聚焦總體經濟、政策與全球宏觀事件。
- Market Hot Headlines 目標 10 則，聚焦市場、企業及產業事件；每則摘要約 3–4 行，不重複指數報價清單。
- 以原始發布時間及時區判斷是否落在同一報告窗口；不得以頁面更新時間冒充發布時間。每則保留 HTTPS 原文 URL、發布時間、查核時間、來源及摘要。
- 週六製作的週一早報：新聞窗口自週五 12:00 台灣時間起，截止於 Stage 4 research bundle 建立當下的實際台灣時間；編輯內容的 news_cutoff_taipei 必須與 bundle cutoff 完全一致，不得使用週一 05:25 或週六固定預設時間。
- 週六、週日如另有重大新聞，僅能由使用者／人工明確決定是否置換週六已收錄新聞或修訂分析；不得自動把週日後續新聞寫入已交付的週一早報，也不得自動覆蓋已交付 Preview。

## 三層分析交付
1. **總結小卡：** 讀者 30 秒掌握市場主軸、核心矛盾、主要風險及明確立場。週一使用上週回顧與本週展望；週二至週五三段式回顧上一實際交易日並展望。避免逐項抄行情。
2. **市場深度解析：** 固定五層順序，不合併、不調換：
   - 政治與地緣政治局勢；
   - 政策傳導與企業／產業鏈影響；
   - 宏觀經濟傳導；
   - 金融市場定價、情緒與風險；
   - 機構資金動向與投資策略。
3. **盤面觀察重點／今日觀察：** 精簡列出可驗證訊號、確認條件及失效條件，不複製五層文章。

## 政治掃描
每日完成六領域：美國政策與政治、美中競爭、中東／俄烏／台海／朝鮮半島等地緣政治、貿易關稅制裁與出口管制、日本／歐洲／中國及主要經濟體政治、能源與戰略資源。區分正式生效、已宣布未實施、政治表態、市場預期及未核實消息。無重大已核實變化可明確說明，不硬湊。重大事件盡可能交代政策→產業企業→宏觀→市場→策略傳導；無證據環節標未知。

## 分析品質
- 事實、推論、情境及策略分開；每項重大判斷說明傳導機制、受影響資產、定價及投資動作。
- 建議必須具體回答先做什麼、優先降低何種風險、何種條件分批加碼、何種情況重新防禦及失效條件。
- 總結、五層文章與盤面觀察不得重複貼文。繁體中文，專業術語首次出現以中文解釋。
- 五層文章及總結的來源證據留在內部資料／收據；這兩個可見區域不得顯示來源列／連結／收折來源區。其他行情、新聞、行事曆來源標示照母版保留。
- AI 融資鏈成為市場主軸時，檢查可查證投資／採購承諾、預付款、長約、債務、私募信貸、融資成本、信用利差、現金流及再融資能力；嚴格區分融資收緊、信用重新定價、個別違約及系統性崩解，無證據不得下結論。

## 局部更新
只修改總結或五層文章文字時，使用 DOM 局部更新器，只改指定文字槽位，保留非目標 DOM/CSS/JS/互動及 provenance，輸出局部更新收據；不得重跑行情、行事曆、新聞或完整 Builder。資料來源變動或版面結構變動才執行受影響模組及完整組裝。

## 輸出
5 則焦點新聞、10 則熱門頭條、三段 summary_points、五層 market_analysis、六領域 political_scan、盤面觀察重點及完整來源證據。交給 Stage 5。


## Main Run state contract v1.3
- Stage 4 使用同一 Run 的行情快照、行事曆與財報輸出；以 Run ID 及日期確認資料歸屬，不做上游 WR receipt／SHA 鏈式驗證。ChatGPT worker 對 run-state.json 僅能讀取，不得 claim、更新 lease、改狀態、改 state_version 或提交 run-state.json。Stage 4=DEFERRED 且 Stage 3 PASS 時可提交同一 Run 的 editorial JSON，由 GitHub acceptance runner 轉移狀態；RUNNING 時不得搶占；SUBMITTED 時只讀取既有內容，不重新研究或覆寫；PASS 時直接結束；FAILED 只等待已核准的 GitHub recover 流程。若同一 Run 已存在 editorial JSON，重試只重送既有檔案，不得重新研究或改寫。
- ChatGPT Stage 4 worker 只負責完成並提交唯一路徑 `production/runs/<run_id>/stage4-editorial-content.json`，禁止寫入或讀取 `production/input/report-content-YYYY-MM-DD.json` 日期共用檔；worker 不得修改 run-state.json。
- 編輯內容至少包含 run_id、report_date、trading_date、market_snapshot_sha256、research_bundle_sha256。worker 提交同一 Run 的編輯內容後，由 Main GitHub workflow 呼叫 `accept_stage_submission.py --stage STAGE_4`，只確認 Stage 3 已完成及 Run／日期相符，隨即由唯一 state writer 將 Stage 4 更新為 SUBMITTED；快照／Research Bundle／內容完整性與品質檢查全部交由 Stage 5 QA，不在 Stage 4 acceptance 重複執行。檔案 SHA 可留作紀錄，不作額外交接 Gate。
- Stage 4 editorial JSON commit message 可使用 `[tac-stage4-submit:<run_id>]` 作為稽核標籤，但它不是 Workflow 觸發器。正式排程的同一 workflow run 會在 Stage 3 完成後等待該檔案，並由 handoff acceptor 寫入 Stage 4 SUBMITTED 狀態及 SHA，再自動執行 Stage 4–6。
- Stage 4 Runner 讀取本階段 WR，並處理研究包、行情快照及內容後，寫出 stage4-analysis-receipt.json，再將 Stage 4 由 SUBMITTED 改為 PASS、Stage 5 設為 READY。Stage 3 資料未交付或 Run／日期不符時，不得把不完整內容交給 Stage 5。ChatGPT worker 不得自行推進 PASS。


## Stage 4 → Stage 5 固定交付契約（v1.0）
開工前必須完整讀取 `production/contracts/STAGE4_STAGE5_HANDOFF.md`。該文件是 Stage 4 編輯 JSON 的唯一 canonical schema。開始新聞研究前，先建立符合 schema 的資料骨架；每則新聞都必須保留原始發布時間、來源時區、台北換算時間及查核時間。來源時區未標示時，`published_at_tw` 必須使用 `無法換算（原文未標示時區）`，不得自行推定。五層分析每筆來源必須使用 `label`、`url`、`status`，並具 `published_at` 或 `checked_at`。截止時間一律使用 `YYYY-MM-DD HH:MM` 台北時間。交付前逐欄確認 5 則焦點新聞、10 則頭條、三段總結、五層分析、政治掃描及 Run／SHA 綁定均符合契約；不得將 Builder 的欄位要求留待 Stage 5 才發現。
