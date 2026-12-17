> 已作廢；唯一權威規則見 `production/WORK_RULE.md`。本檔僅供歷史追溯，不得作為執行規則。

---

# Stage 2｜44 項行情及獨立 FedWatch
版本：Main E2E v1.8（2026-12-12｜ChatGPT Web Reader 直接頁面證據；不依賴 Box）

## 開工前讀取本階段 WR
- 開始本階段工作前，完整讀取本文件（UTF-8）；確認內容可讀即可。
- 這是工作指令，不是額外驗收關卡。不得要求 Stage 1–4 提交 WR SHA、Git blob SHA 或跨階段 WR 證明。
- 讀取本階段 WR 後，直接依下列工作內容執行；完成即交付下一階段。

 
Stage 2 必須先完整讀取本文件及確認本文件完整可讀後，直接建立／修改行情 fixture 並擷取行情。

## 美股收盤時點與擷取邊界
- 台灣冬令 04:45（15:45 ET）是 Stage 1 建立 Run 的時間；美股尚未收盤。Stage 1 僅建立 Run／鎖定治理版本／交付 handoff，不代表可開始正式收盤行情擷取。
- Stage 2 worker 排程為台灣冬令 05:00（16:00 ET），即美股正式收盤時點；只有在 Stage 1 的同一 Run handoff 已建立後，才可開始行情頁讀取。
- `report_cutoff_taipei` 是資料截點而非排程啟動時間：美東 16:25，台灣夏令 04:25／冬令 05:25。各商品仍須依自身市場已完成交易時段、實際歷史表格日期及資料可讀性判定；不得把 04:45 盤中值當收盤，也不得因 05:00 到點就把尚未更新的歷史表格當成已核實收盤。尚未出現收盤列時，只能維持 PENDING 並依本 WR 刷新同一來源，或在交付期限到達時如實標示來源狀態；不得用盤中價、舊值或未核准來源替代。

## Stage 2 ChatGPT 擷取工作者開工前必讀
- 在讀取任何使用者截圖、Investing.com Historical Data 頁或建立 observation 前，必須先完整讀取本 WR；隨後等待唯一同一 run_id 的 Stage 1 Run 已提交 `run-context.json`、`stage1-fixture.json`、`stage1-receipt.json`、`run-state.json`。確認 Run ID、report_date 與 trading_date 相符後，即可開始擷取。Stage 2 worker 採多檢查點冪等喚醒（2026-12-16 修復）：冬令 05:10、05:25、05:40、05:55、06:10（夏令各提前 1 小時）。每次喚醒先讀 run-state：無完整 handoff 或無 Run 時本次直接結束、等下一檢查點，不得要求使用者回覆或改用其他 Run；Stage2=READY/DEFERRED 且無 Observation 時擷取提交；SUBMITTED/PASS/PARTIAL 時不重做。worker 不得建立新 Run、不得預擷取、不得修改 run-state.json（GitHub production workflow 是唯一 state writer）、不得停用或自行改動排程。
- 正式 Observation 唯一路徑為 `production/runs/<run_id>/market-history-web-observations.json`，不得使用 `production/input/market-history-web-observations-YYYY-MM-DD.json` 日期共用檔。根層必須包含同一 Run 的識別資訊及日期，不附 Stage WR SHA。
- 同日期明確 rerun 時，必須使用新的 Run ID 與獨立 Run 目錄；不得刪除、覆寫或沿用任何舊 Run 的 observation bundle、截圖、FedWatch 或網頁讀取紀錄。所有 44 列的 `prior_observation_reused` 必須為 false，`captured_at_utc` 必須記錄本輪實際擷取時間；Stage 2 不得使用 `--reuse-observations`。
- 能源與金屬期貨（WTI、Brent、Gold、Silver）必須從 Investing.com 歷史頁標題擷取當前選定合約的完整 `contract_label`（含合約月份與頁面顯示代碼），寫入該 observation 的 `contract_label`；`page_title` 必須保留完整商品標題。不得自行推算月份、只填通用商品名稱，或用前一 Run 的合約標籤。Stage 2 populate fixture 會將本輪 `contract_label` 寫入報告資料，供快照驗證與商品名稱顯示。
- Observation bundle 根層必須包含同一 Run 的 `run_id`、`report_date`、`trading_date`、`captured_at_utc`；另包含獨立的 `fedwatch` 物件（不計入 44 列）：`status`、`source_name`、`source_url`、`report_date`、`trading_date`、`captured_at_utc`、`target_meeting`、`current_target_range`、`updated_at_tw`、`probabilities`、`web_reader_ref`、`web_line_start`、`web_line_end`、`reason`。主來源固定 Investing.com Fed Rate Monitor；已核實時逐一記錄頁面顯示的 outcome、rate_range、probability，機率總和須為 100%；無法讀取或沒有可用資料時，明確標示 TOOL_READ_FAILURE／SOURCE_NO_DATA，probabilities 留空並寫明原因，不得沿用舊機率或推估。
- Stage 2 Runner 必須將 FedWatch 物件寫入 Run 的 `report-data.json`，並將狀態及 observation SHA 寫入 Stage 2 receipt／summary；不得讓模板中的空 `fedwatch: {}` 靜默流入 Builder。
- ChatGPT Stage 2 worker 完成後提交同一 Run 的 Observation；不得直接修改 run-state.json。唯一 Main GitHub production workflow 呼叫 `accept_stage_submission.py --stage STAGE_2`，接收器只確認 Run ID、report_date、trading_date 與目前 Run 相符，隨即交給 Stage 2 Runner。44 列資料、來源證據及欄位狀態只在 Stage 2 資料轉換時處理一次，不再另跑重複的 Stage 2 handoff validator；完整跨階段資料與內容 QA 由 Stage 5 負責。Stage 2 Runner 完成 fixture／Observation／來源清單／receipt 輸出後，將 Stage 2 更新為 PASS 或 PARTIAL，並自動交付 Stage 3。Stage 2 Runner 直接讀取本文件作為工作規範，不要求 Stage 1 pinned WR SHA。

## 輸入
Stage 1 run-context、`production/MASTER_WR.md`、`production/contracts/SOURCE_POLICY.md`、選定母版欄位、當日對話中使用者截圖辨識結果（若存在）。

## 執行順序
1. 建立本輪 blank-first market fixture：清除所有舊 close/change/score/OHLC、舊 Observation、截圖紀錄與含舊數字的備註；保留欄位身分、來源 URL、quote_type、日期及非行情內容。不得沿用舊 fixture 數值。
2. 直接讀取當次對話中使用者提供的截圖；只要商品身分、交易日期及欄位數值可辨識，即將已辨識欄位直接寫入同一 Run 的 Observation，來源類型標記 `USER_SCREENSHOT`。不要求原圖另行上傳 GitHub、建立 sidecar、封存路徑或 SHA-256。不得因圖片封存／雜湊程序阻擋 Stage 2。截圖提供的欄位直接採用，不重抓、不覆蓋；缺欄才補讀。商品身分或日期無法辨識時，該欄維持 PENDING，不得猜值。
3. 對仍需讀取的項目，瀏覽器直接開啟核准來源的 Historical Data 頁，讀取實際歷史數據表格及指定交易日列。44 項（含日經225）一律依 Fixture／SOURCE_POLICY 指定的 Investing.com 商品 Historical Data 頁讀取；日經225使用 Investing.com Nikkei 225 Historical Data（https://www.investing.com/indices/japan-ni225-historical-data），讀取該頁實際顯示的商品名稱、日期、Price、Open、High、Low、Change % 欄位。不得改用 Nikkei Indexes 官方頁、Daily Summary、搜尋摘要、Yahoo Finance、第三方 API 或其他未核准來源；不得繞過 Cloudflare。必須如實記錄 Investing.com 頁面所標示的商品口徑，不得將 CFD／衍生報價宣稱為交易所官方現貨指數；若商品名稱或口徑與 Fixture 指定身分不符，按商品身分不符狀態記錄，不得自行換源。
4. 同時最多開啟 4 個不同歷史資料頁（concurrency=4）。每頁獨立記錄商品／合約、日期、Close／Price、Change／Change %、必要 OHLC、URL、查核時間、讀取方法與狀態。不得縮短 timeout 或提高並行數規避限制。已完整由截圖提供欄位的頁面不開啟。
5. 第一輪完整掃描 44 項；符合標的、交易日、欄位、口徑及證據者立即鎖定。後續只刷新 PENDING／缺欄／有具體疑義項目；不重抓已鎖定值。頁面表格可讀但無目標日期列為 SOURCE_NO_DATA；工具無法讀取頁面／表格列為 TOOL_READ_FAILURE。只有同時附上指定交易日、官方交易日曆來源 URL、官方來源類型及可回查證據，才可標記 MARKET_CLOSED；單憑歷史表格沒有該日期列，或只回傳 MARKET_CLOSED 字串，不得推定休市。正式休市列的數值欄顯示「-」，變動欄顯示「休市」；不得兩欄都顯示休市。

5a. **未更新歷史列的重試讀取上限（本規則適用全部 44 項；MOVE 備援另依專屬規則）：**
   - 第一輪頁面已成功載入，但歷史表格沒有目標日期列，或第一輪工具／頁面讀取失敗時，該列先列入「待重讀清單」；第一輪結果不得直接成為最終 SOURCE_NO_DATA／TOOL_READ_FAILURE。
   - 第一輪 44 項掃描完成後，對待重讀清單逐項重試；**單一項目的總讀取次數上限為 5 次（包含第一輪，亦即最多 4 次重讀）**。每次重讀前至少等待 60 秒，並以全新頁面導覽重新開啟同一個核准來源 URL，重新等待頁面及歷史表格載入，重新確認商品／合約身分、目標日期列、Close／Price、Change % 與必要 OHLC。不得只重看舊分頁、沿用舊頁面文字或沿用先前搜尋結果。每次重讀後若已取得符合日期、商品身分、欄位及口徑要求的完整資料，立即鎖定該列並停止重試；不得為了湊滿 5 次而重抓已核實資料。
   - 第二輪必須使用相同的原始來源 URL；不得添加未核准 query parameter、cache-busting token、代理、登入、API、Cloudflare bypass 或其他方式規避來源限制。正常重新導覽／重新載入及等待頁面更新是允許的。
   - 任一重讀若取得正確目標日期列，採該次讀取證據；該列可依完整欄位／身分／口徑規則 VERIFIED。先前各次未更新或讀取失敗的結果均保留在 attempts 歷程中，不得刪除或覆寫。
   - 達到第 5 次仍可讀取表格但沒有目標日期列，最終狀態才可為 SOURCE_NO_DATA；達到第 5 次仍無法讀取頁面／表格，最終狀態才可為 TOOL_READ_FAILURE。若各次狀態不同，最終狀態依最後一次實際讀取結果判定，並保留全部讀取差異；若中途已取得完整有效資料，則立即 VERIFIED 並停止，不必繼續讀滿 5 次。
   - 每筆 Observation 必須記錄實際 attempt_count（1 至 5）並保留 attempts 陣列；每次 attempt 至少記錄 attempt_number、source_url、started_at_utc、finished_at_utc、read_status、observed_date、observed_row_text、web_reader_ref 及可用的 line range。頂層欄位與 web_reader_ref 必須指向最終採用的那次讀取；不得把先前時間或 reader ref 假裝成最後一次證據。
   - 重讀只處理仍為 PENDING／缺欄／有具體疑義的列；已 VERIFIED 或已由有效使用者截圖完整提供的項目不得重抓。達到 5 次上限後即停止，不得無限輪詢；未完成項目如實交付，不得為了補齊 44 項而犧牲來源規則或 Stage 3–6 時間。
   - MOVE 不必為了啟用備援而完成五次重讀；Investing.com 首次直接讀取後若頁面不可讀或尚無目標日期列，即依 MOVE 專屬規則使用 TradingView 備援。其他 43 列仍依本節五次讀取上限處理。

6. 建立 44 列 Observation、source manifest、metadata audit、fixture 及 Stage 2 receipt，綁定 workflow_run_id、attempt、report/trading date、batch_id 與 SHA-256。各列狀態計數必須完整覆蓋 44 項且總數等於 44；不得把 PENDING、MISSING、CLOSED、TOOL_READ_FAILURE 或 SOURCE_NO_DATA 併記成 VERIFIED。Observation SHA 是標準化觀察紀錄 SHA，不得冒充原始 HTTP response SHA。
7. FedWatch 獨立讀取 Investing.com Fed Rate Monitor，記錄當下時間、會議日期、現行利率區間、各目標區間機率及來源；CME 僅作方法／交叉核對。
7a. **FedWatch 現行利率基準與情境對應（強制）：** `current_target_range` 不得只從 Fed Rate Monitor 的 outcome 標籤反推；必須先以最近一次聯準會 FOMC 官方政策聲明核實當前聯邦基金利率目標區間，記錄官方公告日期與 URL，再與 Fed Rate Monitor 顯示的各 `rate_range` 對照。與現行區間完全相同者才標記 `hold`；高一碼（+0.25 個百分點）標記 `hike`；低一碼（-0.25 個百分點）標記 `cut`。若頁面 outcome 標籤、區間與官方現行基準互相矛盾，保留頁面原始 outcome／range／probability，不得竄改原始 observation；另在正規化欄位依區間差異重新分類並註明衝突。必須檢查所有機率合計 100%，並清楚區分「現行政策區間」與「下次會議結果區間」。
7a. 【Main MOVE 唯一正式來源及寬鬆盤後備援規則】MOVE 是 ICE BofAML 美國公債市場選擇權波動度指數，且是唯一具有本項專屬備援路徑的行情列。優先序：①本次當日有效且商品、日期及數值可辨識的使用者截圖；②固定 Investing.com MOVE Historical Data 主來源；③Investing.com 首次直接讀取後若頁面不可讀或目標日期列尚未出現，即可使用 TradingView ICE:MOVE（`https://www.tradingview.com/symbols/ICE-MOVE/`），不必為了啟用備援完成五次重讀。TradingView 備援接受兩種情況：A. 頁面有可辨識目標日期的日線收盤列，按一般歷史列核對；B. 非盤中交易時段直接開啟商品頁後，最新顯示值可視為最近一次已完成交易時段的收盤，不要求頁面另有日期化歷史表格列。B 情況必須記錄 `quote_basis=LATEST_NON_SESSION_QUOTE_AS_CLOSE`、`market_session_status=NON_SESSION`、頁面顯示的 Last／Price、Change %、完整可見頁面文字及當次擷取時間；若頁面沒有日期，`observed_date` 依本輪 report cutoff 與市場交易日判定為最近一個已完成交易日，並註明 `observed_date_basis=INFERRED_FROM_LATEST_NON_SESSION_QUOTE`。不得把盤中即時值當收盤；若 SIFMA 官方日曆確認目標日全天休市，仍標 MARKET_CLOSED，不得把更早的舊值冒充當日收盤。TradingView 必須明確識別為 ICE BofAML U.S. Bond Market Option Volatility Estimate Index，來源角色記為 BACKUP_1、來源類型記為 TRADINGVIEW_HISTORICAL_PAGE，不得偽裝成 Investing.com。備援只可更新 risk:move，其他 43 列必須逐位元保持不變；不得套用至其他 43 項。
8. 將本輪已核實 S&P 500 現貨正式收盤交接至既有 `data/tac-chart3/sp500_daily_increment.jsonl`。沿用既有 append 程式、SHA、防重、日期遞增及衝突停止規則；不得另抓第二份報價、不得重建歷史底稿。Stage 2 只負責追加並提交增量帳，不得自行 dispatch 或等待 Chart 3 合併；Chart 3 merge workflow 僅在 Main 早報 Stage 6 成功、整條 production workflow 完成後觸發，屬非阻塞支線。
9. 截圖純輸入、截圖與歷史頁混合、純歷史頁及官方觀察均逐欄記錄來源。截圖來源仍依商品契約標示 Investing.com 對應商品頁；不得在報告正文寫「依使用者截圖」。

## 輸出
market fixture、44-row Observation bundle、source manifest、metadata audit、Stage 2 snapshot receipt、FedWatch object、Chart 3 S&P500 increment handoff、未結項目清單及耗時統計。

## 驗收與交接
44 項逐項有值或明確狀態；未核實值不得進入分析當成事實；PENDING 不得讓 Runner crash；Stage 3–6 對行情快照唯讀。首次 concurrency=4 真實早報測試須記錄起訖、總耗時、實際網頁讀取數及各狀態數。

## 截圖輸入規則
使用者截圖由 ChatGPT 直接辨識並轉錄至本輪 Observation，不再要求獨立 sidecar 或原圖封存。最小欄位為 `group`、`name`、`data_date`、`source_url`、`instrument_identity`、`fields`；欄位物件包含 `value`、`field_name`、`captured_at`，可含 `quote_timestamp`。不得要求 `evidence_path`、`evidence_sha256` 或 GitHub 原圖。保留商品身分、日期、核准來源 URL 與欄位標籤的基本判讀；無法辨識者標 PENDING。


## 官方休市 Observation 證據契約（Main）
- `trading_date` 是 Run 共用的日期錨點，不是所有商品的強制報價日期。44 項每一列必須依該商品所屬市場交易日曆及 report cutoff，採用最近一個已完成交易時段的實際資料日期；每列 `target_date` 必須等於該列實際讀取的歷史表格日期，並回填為 Fixture 的 `source.data_date`。不同市場允許不同日期，不得為了統一日期而把 11/25 美股收盤錯標為 11/26，亦不得把舊值標成新日期。
- 歷史頁沒有目標日期列時，先記錄 `SOURCE_NO_DATA`；只有進一步取得官方市場行事曆證據才可改為 `MARKET_CLOSED`。
- `MARKET_CLOSED` Observation 必須使用同一組可回查欄位：`source_page_fetched=true`、`source_url`、`target_date`、`instrument_identity_status=VERIFIED`、`field_mapping_status=VERIFIED`、`closure_evidence_url`、`closure_evidence_reader_ref`、`closure_evidence_line_start/end`、`provenance=CURRENT_CHATGPT_WEB_OPEN_OBSERVATION`、`read_method=CHATGPT_WEB_OPEN_HISTORICAL_PAGE`、`prior_observation_reused=false`、`finished_at_utc`。
- `closure_evidence_url` 必須為官方交易所／官方市場營運機構網域；頁面缺列、任意 HTTPS、非官方內容或沒有當次瀏覽器 reader 行號，均不得標 CLOSED。
- Fixture bootstrap 與 Source Verification Manifest 必須採用同一套 `closure_evidence_*` 欄位，不得一端要求 `market_calendar_*` 別名而另一端只產生 `closure_evidence_*`。
- Schema 已列明上述欄位；測試需涵蓋無證據、非官方網域及完整官方證據三種情境。

## Main Run state contract v1.3
- Stage 2 只能操作 Stage 1 明確建立的同一 run_id；不得以 report_date 單獨識別 Run，不得自行建立新 Run。
- ChatGPT worker 對 run-state.json 僅能讀取，不得 claim、更新 lease、改狀態、改 state_version 或提交 run-state.json。Stage 2=READY 時可擷取；Stage 2=DEFERRED 且同一 Run 前置條件已具備時可提交 Observation，由 GitHub acceptance runner 轉移狀態；RUNNING 時不得搶占；SUBMITTED 時交由 Runner 處理；PASS/PARTIAL 時不得重做；FAILED 只等待已核准的 GitHub recover 流程。
- Stage 2 Observation 唯一路徑為 `production/runs/<run_id>/market-history-web-observations.json`；截圖辨識結果直接記錄於 Observation，不要求 sidecar 或原圖封存。ChatGPT worker 提交後回讀確認檔案已成功提交；handoff acceptor 只確認 Run ID 及日期，將 Stage 2 更新為 SUBMITTED，不要求 Observation SHA 作為額外交接 Gate。
- Stage 2 Runner 讀取同一 Run 的 SUBMITTED Observation，完成一次資料轉換及輸出後將 Stage 2 更新為 PASS/PARTIAL，並交付 Stage 3。ChatGPT worker 不得修改任何 Stage 狀態；若 Runner 尚未完成，不得重抓或自行推進狀態。
- PARTIAL 是終態，不得重新開啟；未核實欄位必須保留明確狀態，不得以其他 Run 或舊日期資料補值。
- Stage 2 完成後由 GitHub capture job 自動接續 Stage 3；worker 只讀取狀態等待 Stage 3 PASS，不得自行執行 Stage 3、改寫行事曆 DB 或建立第二套 receipt。


## 直接網頁讀取證據（Main Stage 2 v1.8；不使用 Box）
- Stage 2 唯一網頁讀取方式為 ChatGPT Web Reader 直接開啟 WR 指定的來源 URL，讀取當次頁面內容及實際歷史表格；不得使用 Box by Simular、Box 雲端電腦、Box browser 工具或任何需要 Box credits 的環境。
- 正式歷史列 Observation 必須使用 `read_method=CHATGPT_WEB_OPEN_HISTORICAL_PAGE`，並記錄當次 Web Reader 的 `web_reader_ref`、`web_line_start`、`web_line_end`、`page_title`、`source_url`、`observed_row_text`、`observed_date`、`started_at_utc`、`finished_at_utc`。reader ref 與行號必須來自本輪實際開啟的頁面，不得沿用其他回合、舊 Run 或搜尋摘要的 ref。
- 只有當次頁面內容可讀、商品身分與欄位口徑符合 Fixture、實際歷史表格中存在目標交易日列，且列值可在指定 reader 行範圍逐字回查時，才可標記 VERIFIED。即時報價區、搜尋結果摘要、FAQ 推算、過期快取或未顯示目標日期的資料均不得替代歷史列。
- 若 Web Reader 回傳內容標示為舊快取、抓取日期不在本次查核窗口、頁面表格沒有目標日期列，或無法取得足以回查的行號，必須標示 TOOL_READ_FAILURE 或 SOURCE_NO_DATA，依重讀上限處理；不得把頁面即時值、過期值或搜尋摘要標記 VERIFIED。工具能力無法提供足夠新鮮證據時，明確保留未核實狀態並繼續其餘可獨立完成的列。
- 不得以 Box 證據物件、Box SHA、Box session 或 Box reader ref 填入 Observation；不得為取得網頁資料要求使用者儲值、登入或啟用 Box。
- MOVE TradingView 備援中的 Investing.com `primary_attempt` 必須使用同一 ChatGPT Web Reader 直接頁面證據，記錄實際 `web_reader_ref` 與行號；僅因 TOOL_READ_FAILURE／SOURCE_NO_DATA 而豁免目標日期報價列，不得豁免主來源失敗證據。MOVE TradingView 備援仍須依 7a 記錄備援頁面來源及本輪實際可回查證據。


## Canonical enum（2026-12-16 修復）

- 一般歷史列：`market_session_status=CLOSED`、`observed_date_basis=HISTORICAL_TABLE_ROW_DATE`、`quote_basis=HISTORICAL_DAILY_CLOSE`。
- MOVE TradingView 盤後備援：`market_session_status=NON_SESSION`、`quote_basis=LATEST_NON_SESSION_QUOTE_AS_CLOSE`、`observed_date_basis=INFERRED_FROM_LATEST_NON_SESSION_QUOTE`；擷取時間戳必須在 target_date 美股 16:00 ET 收盤之後（Runner 事實驗證）。
- Observation 提交後先過 `production/input/market-history-web-observations.schema.json` 驗證；已知同義詞由 Runner 正規化並保留 `*_raw`，未知 enum 整批拒絕並列出全部錯誤。
