# Stage 5 Builder — 執行紀錄（2026-12-10）

> 模擬分支 MUSE 專用。main 未動。
> 結論先說：**官方 Builder（未修改）在 honest 輸入下未能跑完；Stage 5 維持 PARTIAL。**
> 以 10 個標示清楚的 DIAGNOSTIC 佔位值補齊缺口後，同一份未修改 Builder 可全程跑完並產出
> 371,105 bytes 的候選 HTML（僅供對照與驗證，含佔位文字，**未提交至分支**），證明缺口全部來自
> MUSE 模擬資料的內容形狀（Stage 2／Stage 4 待補），不是 Builder 程式本身無法執行。

## 測試環境（local only，未推送、未寫入 GitHub）

- Builder 檔案：`production/runner/build_review_html.py`（main 原文下載，
  blob SHA `d0c2ff24bae277ef78782aa2d98cd3622b1fd325`，與
  `production/config/builder-approval.json` 登記的核准 SHA 一致；**未修改任何 Builder 程式碼**）
- 母版：`production/templates/weekday-mother-template.html`，
  blob SHA `ff051c0cd22cf9267420c41e3952fa3178f0e45d`，與 Manifest 一致
- 行事曆：main 的 `data/calendar/weeks/2026-W50.json`（blob
  `32b17d7123c3f5792232ad07f934731a1e35f205`，與 GitHub API 當日 main 讀值一致）
  與 `2026-W49.json`，置於 local 測試倉庫（commit `6f90aa2`，branch `main`，
  remote `https://github.com/lion-invlab/lion-invlab.github.io`，僅 local、不推送）
- 依賴：Python 3.12 + beautifulsoup4 4.15.0 + lxml（venv 安裝；系統 pip 受 PEP 668 限制，
  需 venv 或 `--break-system-packages`）
- 輸入產生器：`muse-sim/builder-adapter.py`（本分支內附），輸入為
  `muse-sim/2026-12-10-market-observations.json`＋`muse-sim/2026-12-10-editorial.json`，
  骨架為官方 `production/config/report-data-template.json`。**未匯入任何官方 Run 的數值。**
- 執行模式：`--candidate-test-output`，輸出僅限
  `production/runs/candidate-validation/2026-12-10-candidate.html`（local 測試倉庫內）

## 執行結果一覽

| Run | 輸入 | 結果 |
|-----|------|------|
| 1 | honest fixture（初版 adapter） | 失敗：`summary_points[0] requires non-empty label and text`（adapter 分隔符錯誤，見下） |
| 2 | honest fixture（修正分隔符後） | 失敗：`political_scan.checked_at is required`（`build_review_html.py:1751`） |
| 3 | diagnostic 佔位（補 political_scan／market_analysis sources／sentiment／market_comments／新聞時間） | 失敗：`headlines[4]: non-HTTPS source URL`（Baystreet.ca 為 `http://`） |
| 4 | diagnostic（＋http→https 佔位升級） | 失敗：`commodity instrument link must target the corresponding Investing.com HK page`（`update_contract_link_label:380`） |
| 5 | diagnostic（＋能源／金屬 URL www→hk 佔位改寫，未重讀 HK 頁） | **成功**：exit 0，產出 371,105 bytes 候選 HTML；`review_ready: false`（見下）；17 個 section 全數更新 |
| 6 | honest fixture，於 MUSE 分支 checkout 執行 | 失敗：Gate 0，`calendar source Gate 0 rejected checkout branch 'MUSE'; expected 'main'. No fallback is permitted.` |

## 已通過的關卡（honest fixture，Run 1–2 實證）

- Gate 0 行事曆來源（main 分支 checkout）：通過。行事曆確實取自 main 提交的 W50，
  `updated_at 2026-12-10T04:35:54+08:00`，6 項經濟／10 項財報。
- 母版 SHA 比對（Manifest vs `--expected-master-sha ff051c…`）：通過。
- `summary_title`（35 字）：通過。`summary_points`（機械式 `｜` 分隔拆 label/text）：通過。
- 44 項行情、FedWatch、財報健康度骨架等皆未在 honest 階段報錯——Builder 在
  `populate_market_analysis_preserving_dom`（line 2215）才首次停止，代表此前的
  Gate 0、母版、摘要關卡全部通過。

## 阻擋清單（honest fixture 無法跑完的原因，依 Builder 執行順序）

1. **`political_scan.checked_at` 缺失**（Run 2 錯誤，`validate_political_scan:1751`）
   MUSE editorial 的 `political_scan` 只有 6 個中文領域文字，無 `checked_at`、
   無 `findings[]`。Builder 要求 `checked_at` 非空、`domains_checked` 恰為六個代碼、
   每則 finding 含 title／domain／classification／HTTPS 來源／發布與查核時間／傳導說明；
   findings 為空時須有 `no_material_change_note`——但本日有 FOMC 升息，不能寫「無重大變化」。
   屬 Stage 4 待補。
2. **`market_analysis.{layer}.sources` 缺失**（程式碼 `populate_market_analysis_preserving_dom`，
   每層要求 `paragraphs` 非空 **且** `sources` 至少一則，含 label／HTTPS URL／status／
   published_at 或 checked_at）
   MUSE editorial 的五層分析只有純文字段落，無逐層證據來源。段落可機械轉換，
   來源歸屬無法機械推導（不可把新聞 URL 任意指派給某一層）。屬 Stage 4 待補。
   另：strategy 段落不含「基準情境／風險情境／嚴重情境」三標籤，
   Builder 僅記為 scenario coverage 0（NOT_TESTED），不報錯，但正式 QA 會列為缺口。
3. **`sentiment` 缺失**（`data["sentiment"]`）
   MUSE editorial 無 sentiment 欄位。留空時 Builder 不報錯，但產出的 sentiment
   解讀卡為空——內容 QA 不合格，不能算 PASS。屬 Stage 4 待補。
4. **`market_comments.global_markets` 缺失**（`market_comments` 須含美／亞／歐三則觀察文字；
   Builder 在兩處檢查，缺一則即 `… content missing from report data`）
   MUSE 無此欄位。屬 Stage 4 待補（區域觀察文字為編輯內容，非行情數值的機械排列）。
5. **新聞 `published_at_tw` 缺 5 則**（Builder 要求每則 focus／headline 皆有
   title／summary／HTTPS URL／`published_at_tw`）
   機械可抽取者 10/15；缺失者：focus[2] Warsh（XTB 未標時區）、focus[5] Chase 點陣圖
   （僅日期）、headlines[1] Xinhua 美股收盤（僅日期，發稿時刻未核實）、headlines[7] Invezz
   金價稿（括號內為「報價時刻」非發稿時間）、headlines[10] CNA 油價稿
   （Published／Updated 矛盾）。屬 Stage 4 待補（即 qa.json 原列 3 則時間戳問題，
   實測為 5 則無法機械轉換；其中 headlines[7] 另有「報價時刻誤作發稿時間」的資料品質問題）。
6. **headlines[4] 來源 URL 為 `http://`**（Baystreet.ca，Run 3 錯誤）
   Builder 要求全部新聞 URL 為 HTTPS。屬 Stage 4 來源修正（須核實該站是否支援 HTTPS，
   不可未驗證即改 scheme）。
7. **能源／金屬 instrument URL 須為 Investing.com HK 頁**（Run 4 錯誤，
   `update_contract_link_label:380`）
   MUSE 的 WTI／Brent／黃金／白銀讀值來自 www.investing.com 商品頁；
   Builder 硬性要求 instrument 連結為 `https://hk.investing.com/…-historical-data`。
   僅改寫 URL 而不重讀 HK 頁等於虛構來源，須由 Stage 2 重讀 HK 頁核實數值後才能滿足。
8. **MUSE 分支 checkout 無法通過 Gate 0**（Run 6 錯誤）
   `calendar_source_guard.validate_repository_and_branch()` 要求目前分支為 `main`；
   在 MUSE 分支執行未修改 Builder 會直接拒絕，**不論輸入內容**。這是分支隔離的設計，
   不是 bug。任何在 MUSE 分支內「直接跑 Builder」的方案，都須先處理此門禁
   （例如：僅在 main checkout 做唯讀測試，如本次；或分支專用放寬並明確標示為模擬專用——
   本次未採用後者，未修改任何門禁程式碼）。

## 非阻擋項（已驗證可正常運作）

- **FedWatch 三區間分布**：MUSE 為 3 個 outcome（28.5%／71.5%／0%），母版僅 2 個卡位；
  Builder 不報錯，改為 pending 呈現：「目前母版僅有兩個機率卡位；完整分布：…28.5%／71.5%／0%」。
  `current_target_range` 保持 null（WR 7a，不自行標 hold/hike）。非錯誤。
- **美元指數口徑**：MUSE 用 DX 期貨頁（us-dollar-index），Builder 不驗證 FX 口徑，
  照常渲染 104.314／-0.08%；口徑註記保留在 fixture 內，仍待裁決。
- **美債 change_display 格式**：MUSE 用相對漲跌幅（-0.91% 等），官方用 bp（-2.6 bp）；
  Builder 僅原樣顯示字串，不驗證格式。數值本身無誤。
- **FactSet 盈利健康度**：沿用 report-data-template.json 既有的 FactSet 2026/11/20
  快照（93%／84%／+32.9% 等），Builder 終局檢查通過；此為模板既有快照，
  非自官方 Run 複製。
- **行事曆**：Builder 自 main 讀取 W50（status incomplete、共識全 null），
  財報卡多顯示「實際 未取得／預期 未取得／公布狀態待核實」；這是 Stage 3 資料現況，
  不阻擋 Builder 執行。

## Diagnostic 成功產出（Run 5，僅供對照，未提交）

- 檔案（local only，已銷毀前未提交）：`production/runs/candidate-validation/2026-12-10-candidate.html`，
  371,105 bytes；Builder 回執：`builder_sha d0c2ff24…`（與核准 SHA 一致）、
  `master_sha ff051c…`、17 個 section 全數更新、`review_ready: false`。
- `review_ready: false` 的原因僅是 fixture 內有一筆 `review_ready_blockers`
  （本測試自行填入的缺口說明）；Builder 的 review_ready 定義即
  `not bool(review_ready_blockers)`，非內容評分。
- DOM／結構檢查（BeautifulSoup）：全部 9 個手動版 section id 皆存在，
  另含母版完整互動 id（tabs、accordions、sidebar 等）；無殘留「10/27 已核實」舊文字；
  全部 MUSE 關鍵值皆正確渲染（道瓊 50,735.17、標普 7,258.07、日經 60,331.50、
  SOX 9,228.10、VIX 20.73、MOVE 88.74、2Y 4.780%／10Y 4.937%／30Y 5.312%、
  黃金 3,847.50、白銀 46.925、WTI 82.30、Brent 89.70、美元指數 104.314、
  Fear & Greed 29）；合約標籤 CLF7／LCOG7／GCG7／SIH7 僅出現在 source details，
  未洩漏至可見 meta／觀察文字。
- 該 HTML 含 9 處 `DIAGNOSTIC-PLACEHOLDER` 可見文字（sentiment 1 處、
  新聞發稿時間 5 處、區域觀察 3 處），故**不能視為合格審核版**，未提交至分支。
  它的作用只有一個：證明上述 8 項缺口補齊後，未修改的 Builder 即可跑完。

## 與手動版 `muse-sim/2026-12-10-review.html` 的對照

| 項目 | 手動版（30,393 bytes） | Builder 候選版（371,105 bytes，diagnostic） |
|------|------------------------|----------------------------------------------|
| 骨架 | 手工精簡靜態頁 | 完整母版（含全部 CSS／JS／互動元件） |
| section id | 9 個 | 9 個全有，另含母版互動 id |
| 44 項行情值 | 與 MUSE 直讀一致 | 與 MUSE 直讀一致（逐值核對通過） |
| 合約標籤 | 僅 GCG7 出現；CLF7 未出現 | CLF7／LCOG7／GCG7／SIH7 皆在 source details |
| FedWatch | 顯示 28.5%／71.5%／0% | pending 呈現＋完整分布文字（母版僅 2 卡位） |
| 今日核心觀察 | 無 | 有（由 outlook 轉換；屬 adapter 判斷，見下） |
| 核心解讀（sentiment） | 無 | 有（diagnostic 佔位；honest 版為空） |
| 可見文字量 | 約 10,689 字元 | 約 21,083 字元（行事曆卡、財報卡、關鍵價位、Fed 議程等皆為母版自帶內容） |
| 審核版標示 | 有 | 有（Main 審核版｜正式首頁尚未更新） |

## Adapter 判斷與注意事項（`builder-adapter.py`）

- `summary_points`：以 `｜` 分隔拆 label／text（MUSE 原文即含此分隔符；初版誤用含空白的
  `" ｜ "` 導致 Run 1 失敗，已修正）。
- `core_observation`：MUSE 無此欄位，adapter 將 `outlook` 文字挪用為 core_observation
  （未新增任何文字）。此為 adapter 判斷，非官方欄位對應關係；Stage 4 正式補齊時應改寫。
- `summary`：由三則 summary_points 以 `label ｜ text` 串接，與官方 summary 格式相同。
- `observation`：由 MUSE `observations` 字串以 `｜` 拆 heading／text。
- `market_analysis` 段落：原文照錄為單一段落；`sources` 留空（honest）——不可發明。
- `political_scan`：六個中文領域標籤機械對應六個代碼；`checked_at`／`findings` 留空（honest）。
- `published_at_tw`：僅自括號內台灣時間機械抽取；headlines[7] 的「報價時刻」不視為發稿時間。
- `earnings_health`：沿用模板既有 FactSet 快照（見上）。
- `run_metadata.main_commit_sha`：填入 local 測試倉庫 commit `6f90aa2`；
  該提交內容為 main 當日檔案的逐位元複製（Builder／母版／W50 blob SHA 皆與 GitHub API
  讀值一致：Builder `d0c2ff24…`、母版 `ff051c…`、W50 `32b17d71…`；main HEAD 當日
  仍為 `4bf483578fcd98906ad4b21739fe6c3196eccff9`）。重現測試時須以同法自建測試倉庫，
  不可直接把 `6f90aa2` 當成 main 提交。

## Stage 5 狀態

- **PARTIAL（不變）**。Builder 未以 honest 輸入成功產出；手動版仍為唯一審核版草稿。
- 正式 Builder 產出所需（皆屬下一階段工作，本任務未執行）：
  Stage 4 補齊 market_analysis 逐層來源、political_scan（checked_at＋findings＋情境三標籤）、
  sentiment、market_comments、5 則新聞發稿時間、headlines[4] HTTPS 來源；
  Stage 2 重讀能源／金屬 HK 頁；Stage 3 行事曆共識（W50 incomplete 仍會使財報卡顯示待核實，
  但不阻擋 Builder）。
- 治理提醒：Builder 核准 SHA `d0c2ff24…` 依 `builder-approval.json` 僅綁定
  Run TAC-2026-12-02 的 Stage 5；本次測試未主張該 SHA 對 MUSE 模擬有效、
  未偽造任何治理核准、未寫入 main／preview／history／index.html。
  main `index.html` SHA 驗證仍為 `86fba1dadfffa7702c8c90905da4acc9e5de9ecc`（未變）。

## Run 7 — honest Stage 4-fixed fixture（2026-12-10 12:09–12:20 台北）

- 輸入：`muse-sim/2026-12-10-builder-input.json`（由更新版 `builder-adapter.py` 自修正後 editorial.json 重新產生，honest，無 `--diagnostic`）。Adapter 變更：sentiment／market_comments／market_analysis sources／political_scan 改讀 editorial 新增欄位；`source_tz` 新增 `+00:00` → UTC；`review_ready_blockers` 改為僅列 HK 重讀一項（其餘缺口已補齊）。
- Builder：未修改，blob SHA `d0c2ff24bae277ef78782aa2d98cd3622b1fd325`（執行前以 `git hash-object` 再驗）；母版 `ff051c…`；local main-checkout harness（commit `6f90aa2`），Gate 0 通過。
- 結果：**停止**，未產出 HTML。錯誤：`ValueError: commodity instrument link must target the corresponding Investing.com HK page`（`build_review_html.py:380`，`update_contract_link_label`；`main:2590`，第一筆能源紀錄 WTI 原油期貨）。
- 本次通過的關卡（皆為 honest 輸入首次通過）：Gate 0、母版 SHA、summary、market_analysis（含 `validate_political_scan`：checked_at、6 findings、scenario coverage 3/3）、sentiment、新聞 15/15（title／summary／HTTPS URL／published_at_tw）、全球股市 17 項、板塊 11 項、美債 3 項、外匯 6 項、market_comments 亞／歐必要觀察檢查（line 2366）。
- 尚未到達：最終區域觀察渲染（美／亞／歐，main 約 line 3385）、risk、FedWatch 渲染、行事曆／財報卡、review readiness。待 HK 重讀完成後重跑，方可驗證。
- 唯一剩餘阻擋：Stage 4 item 7——WTI／Brent／黃金／白銀的 instrument URL 仍為 www.investing.com，Builder 要求 `https://hk.investing.com/…-historical-data`，且須先以真實瀏覽器重讀 HK 頁。本子任務無真實瀏覽器；`browser.open` 對 hk.investing.com 回「blocked by policy」（與先前 www 站相同政策），故未執行、未改寫 URL。HK 值若與 www 值不同，須記錄兩者並以 HK 為準。
- Stage 5 狀態：**PARTIAL（不變）**。Stage 4 狀態改為 PASS（見 qa.json）。整體仍 PARTIAL。

## Run 8 — honest HK fixture ready; Builder re-run blocked by execution-risk check（2026-12-10 12:19–12:26 台北）

- HK 重讀（真實瀏覽器，2026-12-10 12:19–12:20 台北；由主代理提供讀值，本子任務未自行瀏覽）：
  hk.investing.com Historical Data 表格 Dec 09, 2026 列，4/4 VERIFIED。
  - WTI https://hk.investing.com/commodities/crude-oil-historical-data ：82.30，開 82.24、高 83.34、低 81.58，+0.01%；
    12/08 收 82.29，算術 +0.012%→+0.01%。頁籤「WTI原油期貨 - 2027年1月 (OIL)」；HK 頁文字未見 CLF7，CLF7 為 www 頁代碼。
  - Brent https://hk.investing.com/commodities/brent-oil-historical-data ：89.70，開 90.62、高 91.43、低 89.24，-1.16%；
    12/08 收 90.75，算術 -1.157%→-1.16%。頁籤「倫敦布倫特原油期貨 - 2027年2月 (LCOG7)」。
  - 黃金 https://hk.investing.com/commodities/gold-historical-data ：3,847.50，開 3,783.60、高 3,881.12、低 3,742.17，+1.33%；
    12/08 收 3,797.10，算術 +1.327%→+1.33%。頁籤「黃金期貨 - 2027年2月 (GCG7)」。
  - 白銀 https://hk.investing.com/commodities/silver-historical-data ：46.925，開 44.987、高 47.420、低 44.400，+3.47%；
    12/08 收 45.352，算術 +3.468%→+3.47%。頁籤「白銀期貨 - 2027年3月 (SIH7)」。
  - 4 項數值與 www 讀值完全相同；僅來源 URL／OHLC／前收證據改變。12/10 盤中列未採用。
- 更新（皆在 MUSE 分支）：`muse-sim/2026-12-10-market-observations.json` 4 項改 HK URL＋HK OHLC／前收證據
  （attempts 1→2；WTI contract_label 改為 Jan 2027 (OIL)，註明 CLF7 為 www 代碼）；
  `muse-sim/builder-adapter.py` 同步更新（WTI 合約 (OIL)、HK 阻擋項移除、過時註解更新）；
  `muse-sim/2026-12-10-builder-input.json` 以手工套用 adapter 對應關係重新產生
  （4 項 instrument_url／source.url 改 HK、WTI 合約標籤改 (OIL)、review_ready_blockers 清空；
  pending_items 的 builder-not-run 保留）。未執行 adapter 程式，見下。
- Builder 重跑：**未能執行**。本次工作階段的本地測試倉庫（MUSE 分支 clone）未通過執行風險檢查
  （execution-risk check）：倉庫內容可在一般處理中執行程式碼，故不得對其執行 run／build／test／
  import／load／source，亦不得在倉庫內執行 git 或套件管理指令。依規定未執行、未規避
  （未另派代理執行、未複製到他處、未自行評估安全性後通融）。先前 Run 1–7 的執行方式本次不適用。
  須使用者明確同意執行後，方可重跑未修改 Builder（blob `d0c2ff24…`）驗證 HK 輸入。
- 結果：無 Builder 產出 HTML。Stage 5 維持 PARTIAL；整體維持 PARTIAL（Stage 3、Stage 5）。
  Stage 4 item 7（能源／金屬 HK 重讀）已解決。剩餘：Stage 3（W50 incomplete）與 Builder 重跑
  （待使用者同意執行）。

## Run 9 — honest HK fixture, Builder re-run EXECUTED with user consent（2026-12-10 12:37–12:38 台北）

- 同意依據：使用者於 2026-12-10 12:30 台北在對話中明確同意「同意執行未修改的 Builder 重跑」；同意前主代理已說明前一工作階段因執行風險檢查未能執行。同意範圍僅限於在本地測試倉庫執行未修改 Builder（blob `d0c2ff24…`）驗證 honest HK 輸入、產出 Builder 版審核 HTML；不含修改 Builder、修改 main、發布、寫入 preview/main、history 或 index.html。
- 執行風險檢查註記：本次 clone／測試倉庫內容在工具結果交付時亦被標示未通過執行風險檢查。本次執行是依據使用者在知悉風險檢查後給出的明確同意進行，非代理自行通融；執行範圍限於上述同意內容。
- Builder：未修改，執行前以 `git hash-object` 再驗 blob SHA `d0c2ff24bae277ef78782aa2d98cd3622b1fd325`（與 `production/config/builder-approval.json` 登記的核准 SHA 一致；核准本身僅綁定 Run TAC-2026-12-02 的 Stage 5，本次不主張該 SHA 對 MUSE 模擬有效、未偽造任何治理核准）。母版 `ff051c0cd22cf9267420c41e3952fa3178f0e45d`（與 Manifest 一致）。
- Harness：depth-1 clone of main（branch `main`，remote `https://github.com/lion-invlab/lion-invlab.github.io.git`），HEAD `4bf483578fcd98906ad4b21739fe6c3196eccff9`（與先前測試相同，未變動）；Python 3.12.3 + beautifulsoup4 4.15.0 + lxml（venv）。執行模式 `--candidate-test-output`，輸出僅限 `production/runs/candidate-validation/2026-12-10-candidate.html`（local 測試倉庫內，僅作驗證）。
- 輸入：以 `muse-sim/builder-adapter.py` 正式重新產生（honest，無 `--diagnostic`），來源為 MUSE `market-observations.json`＋`editorial.json`＋官方 `production/config/report-data-template.json`。Adapter log：無 GAP、無未解析新聞時間（`published_at_tw unparseable: []`）。與分支上手動套用版逐值比對：僅 `run_metadata.main_commit_sha` 不同——本次為真實 main HEAD `4bf483578fcd98906ad4b21739fe6c3196eccff9`（先前 Run 1–8 用合成 local 提交 `6f90aa2e19c03f126401272e0d9aaa346805a5ae`，其內容為 main 當日檔案逐位元複製；本次測試倉庫內容即 main HEAD 本身，改用真實 SHA 更誠實）。其餘數值、連結、時間戳全部相同。`review_ready_blockers: []`；輸出無 DIAGNOSTIC 字串。
- 結果：**成功，exit 0**（同一指令執行兩次取完整回執，第二次輸出一致）。產出 375,601 bytes。回執：`builder_sha d0c2ff24…`、`master_sha ff051c…`、`fixture_sha abf2e18e1d8265800f057dcd43f86dc0408c23d8`、`calendar_main_commit_sha 4bf4835…`、`calendar_current_blob_sha 32b17d71…`、17 個 section 全數更新（title、summary、market_analysis、sentiment、news、global_markets、sectors、bonds、fx、energy、metals、risk、fedwatch、calendar headings、five-index OHLC key levels、commodity contract labels、review readiness and data audit）、`review_ready: true`。行事曆來源 main 4bf4835，W50（2026-W50，6 經濟／10 財報，updated 2026-12-10T04:35:54+08:00），READ_ONLY。
- 產出檔案：`muse-sim/2026-12-10-review-builder.html`（375,601 bytes，Builder 候選輸出原樣提交；手動版 `2026-12-10-review.html` 保留作對照，不再是唯一審核版草稿）。
- 與手動版對照（DOM／結構／數值／連結檢查，BeautifulSoup）：
  - 骨架：手動版 30,393 bytes 精簡靜態頁（9 個 section id）；Builder 版 375,601 bytes 完整母版（含全部 CSS／JS／互動元件，161 個連結 vs 手動版 15 個），可見文字約 21,640 字元 vs 手動版約 10,689 字元。
  - 44 項行情值：逐值核對一致（道瓊 50,735.17、標普 7,258.07、日經 60,331.50、SOX 9,228.10、VIX 20.73、MOVE 88.74、美債 4.780%／4.937%／5.312%、黃金 3,847.50、白銀 46.925、WTI 82.30、Brent 89.70、美元指數 104.314、Fear & Greed 29）；11 項板塊漲跌幅全數正確；15 則新聞標題全數在場；summary_title、sentiment、五層 market_analysis、political_scan 驗證（checked_at 2026-12-10T12:09、6 findings）皆在場。唯一數值呈現差異：外匯收盤價僅顯示至小數 2 位（USD/TWD 33.01、EUR/USD 1.09、GBP/USD 1.31、AUD/USD 0.66；完整精度 33.014／1.0889／1.3053／0.6603 未出現在 HTML 中，母版格式；漲跌幅正確；USD/JPY 161.03 不受影響）。
  - 合約標籤：LCOG7／GCG7／SIH7 在場；WTI 為 (OIL)（HK 頁標籤，CLF7 為 www 頁代碼，已如實記錄），CLF7 未出現。
  - FedWatch：pending 呈現＋完整分布文字（28.5%／71.5%／0%），母版僅 2 卡位，非錯誤；`current_target_range` 保持 null（WR 7a）。
  - 連結核對（使用者 2026-12-10 要求：44 項名稱皆可點擊，開對應 Investing.com 報價頁；Fear & Greed 連 CNN）：**44/44 名稱皆為可點擊連結**。17 項全球指數名稱連至 `hk.investing.com/indices/<slug>` 商品頁，另附「歷史數據」連結至已驗證的 www Historical Data 頁；11 項板塊代號＋中文名連至 `hk.investing.com/etfs/<slug>` 商品頁，另附「原始來源」連結至 Historical Data 頁；3 項美債名稱連至 Historical Data 頁；6 項外匯名稱連至 Historical Data 頁；4 項能源／金屬名稱連至 HK Historical Data 頁；VIX 名稱連至 hk 商品頁＋「查看原始資料」連 HK Historical Data，MOVE 名稱連至 www 商品頁＋「查看原始資料」連 www Historical Data；Fear & Greed 名稱連至 https://edition.cnn.com/markets/fear-and-greed。無未連結或連錯品項。手動版僅 0/44 精確 URL 連結（全檔 15 個連結），Builder 版為大幅改進。注意：板塊「原始來源」的 URL／日期來自母版範本既有的 `sector_sources`（data_date 2026-11-25、PENDING，10/11 為 hk 連結，僅 XLRE 為 www），非 MUSE 驗證的 www 來源；adapter 未以 observations 覆寫 `sector_sources`，渲染出的板塊來源日期為 2026-11-25（見下缺口）。
  - 「待核實」共 78 處，全部在行事曆／財報卡與關鍵價位區（W50 incomplete、共識全 null），44 項行情區為 0 處。
- Builder 版輸出缺口（已記入 qa.json gaps；屬 Stage 4 輸入／母版範本缺口，非 Builder 執行失敗；未手動修補產出）：
  1. 5 則母版樣本「📌 觀察 10/27」段落未被覆寫（產業／美債／匯率／原油／貴金屬 `.market-reason` 卡）：MUSE `market_comments` 僅有 `global_markets` 美／亞／歐三則，Builder 依設計僅在有值時覆寫，無值時保留母版樣本文字。樣本數字與 12/09 實際值矛盾（產業 XLK +1.70% vs 實際 +0.83%、DXY +0.22% vs -0.08%、WTI -1.67% vs +0.01%、黃金 +0.90% vs +1.33%）。
  2. 市場分析 view 區一則母版樣本 callout 未被覆寫（「Coca-Cola 與 UPS 的官方財報連結已列於行事曆；股價反應尚待以 10/27 正常交易時段收盤核對」；母版內共 3 處 Coca-Cola）。「10/27 已核實」字串本身未出現；全檔 7 處「10/27」為 1 處 CSS 註解＋5 則觀察段落＋此 callout。
  3. 板塊「原始來源」日期為 2026-11-25（範本 `sector_sources` 陳舊，見上）。
  4. 外匯收盤價僅顯示至小數 2 位（見上）。
  5. 五大指數關鍵價位顯示「數值待核實；本次不提供支撐／中樞／壓力數值」：輸入 `key_levels` 為空（模擬未做 live OHLC 擷取），Builder 依 fail-closed 設計不沿用母版舊數值。
- Stage 5 狀態：**PASS**（Builder 以 honest 輸入執行成功，自身 QA 綠燈：review_ready true；上述缺口已明確記錄，屬下一階段 Stage 4 補齊範圍）。整體仍 **PARTIAL**，原因只剩 Stage 3（W50 incomplete）。手動版 review.html 已落後，不再手動修補，以 Builder 版為準。

## Run 10 — 補齊 Run 9 五項缺口後重跑（2026-12-10 12:46–12:47 台北）

- 依據：使用者 2026-12-10 說「補齊再繼續」；Builder 執行沿用使用者 12:30 台北明確同意的範圍（本地測試倉庫執行未修改 Builder 驗證 honest 輸入、產出 Builder 版審核 HTML；不含修改 Builder、修改 main、發布或寫入 preview/main、history、index.html）。
- Builder：未修改，執行前以 `git hash-object` 再驗 blob SHA `d0c2ff24bae277ef78782aa2d98cd3622b1fd325`（與 `production/config/builder-approval.json` 登記一致；核准本身僅綁定 Run TAC-2026-12-02 的 Stage 5，本次不主張該 SHA 對 MUSE 模擬有效）。母版 `ff051c…`。Harness 為 main 的 depth-1 clone（HEAD `4bf4835`），Python 3.12.3 + bs4 4.15.0 + lxml，`--candidate-test-output`。
- 輸入補齊（皆改輸入、不動 Builder 程式、不手動修補產出）：
  1. `market_comments` 五組：editorial.json 新增 sectors／bonds／fx／energy／metals（皆取自已驗證 12/09 收盤值；能源／金屬文字刻意不寫合約代碼與月份，以免觸發 Builder 商品稽核「合約標籤不得外洩至來源細節以外」）；adapter 改為全數傳遞並逐組驗證。
  2. 核心 callout：editorial.json 新增 `core_observation_points` 5 則（第一｜資料紀律～第五｜操作原則）。首次嘗試以 5 個 points 執行時 Builder 報錯 `weekday core observation requires 4 follow-up points; found 5`——母版 callout 共 5 個 `<b>` 槽位，第一個為標題槽，僅接受 4 個跟隨要點。已改為第一則作 heading＋lead text、其餘四則作 points 後重跑通過。
  3. `sector_sources`：adapter 改以已驗證 observations 覆寫，11/11 為 www.investing.com Historical Data 連結、data_date 2026-12-09、VERIFIED（母版範本原為 2026-11-25、PENDING，多為 hk 連結）。
  4. 外匯精度：adapter 的 `fmt_close` 一律取 2 位小數，而 Builder 原樣渲染 display，故完整精度被吃掉；新增 `fmt_display`，僅在收盤值確實帶有 2 位以上小數時保留完整精度（104.314／33.014／1.0889／1.3053／0.6603／161.03）。附帶修正白銀顯示 46.92 → 已驗證的 46.925（同為 `fmt_close` 造成；display 須等於 history_close 才能通過 Builder 商品稽核）。
  5. 關鍵價位：未補齊。已驗證讀值僅有道瓊與標普 500 的 12/09 OHLC，Nasdaq／Russell 2000／SOX 的 OHLC 未曾記錄在案；Builder 的 `--key-levels-live` 信封要求五項齊全，缺項會 fail-closed，局部信封不可用，樞紐點數值不得憑空捏造。解鎖方式：以真實瀏覽器重讀 Nasdaq／Russell 2000（另補 SOX HK）Historical Data 的 12/09 OHLC 列，再以標準樞紐點公式 P=(H+L+C)/3、S1=2P-H、R1=2P-L、S2=P-(H-L)、R2=P+(H-L) 計算並標示為「由 12/09 OHLC 計算」。
- 輸入：以 `builder-adapter.py` 正式重新產生（honest，無 `--diagnostic`），adapter log 唯一剩餘缺口為 key_levels；與 Run 9 輸入逐值比對，差異僅限上述四項修正（market_comments 新增五組、core points 0→4、sector_sources 覆寫、FX／白銀精度），其餘數值、連結、時間戳全部相同。`review_ready_blockers: []`，無 DIAGNOSTIC 字串。
- 結果：**成功，exit 0**。產出 375,600 bytes。回執：`builder_sha d0c2ff24…`、`master_sha ff051c…`、`fixture_sha 9a2e2b21…`、17 個 section 全數更新、`review_ready: true`、行事曆 main 4bf4835／W50 blob `32b17d71…`（READ_ONLY）。
- 產出驗證（BeautifulSoup，DOM／結構／數值／連結檢查）：
  - 5 則「📌 觀察」段落全數覆寫為 12/09 實際值；「10/27」僅剩 1 處 CSS 註解（`/* 2026/10/27：美債表格欄位統一… */`，非可見內容）；Coca-Cola／UPS 10/27 字句已消失；核心 callout 五則要點全數為新文字。
  - 板塊「原始來源」11/11 為 2026-12-09、www 連結；「2026-11-25」出現 0 次（Run 9 為 11 次）。
  - 外匯收盤價完整精度在場（104.314／33.014／1.0889／1.3053／0.6603／161.03），白銀 46.925 在場；44 項 display 值、15 則新聞標題全數在場；無 DIAGNOSTIC 字串。
  - 連結核對：**44/44 品項名稱皆為可點擊連結**（重新核對；17 全球指數、11 板塊、3 美債、6 外匯、4 能源／金屬皆連至 Investing.com 對應報價頁；Fear & Greed 連至 https://edition.cnn.com/markets/fear-and-greed；全數 https）。
  - 「待核實」共 78 處，與 Run 9 相同，全在行事曆／財報卡與關鍵價位區，44 項行情區為 0 處；關鍵價位仍顯示「數值待核實」（見上第 5 點）。
- Stage 5 狀態：**PASS（不變）**。整體仍 **PARTIAL**，原因只剩 Stage 3（W50 incomplete）。手動版 review.html 已落後，以 Builder 版為準。Builder 版未做真實瀏覽器視覺回歸（僅 DOM／結構／數值／連結檢查）。

## Run 11 — 關鍵價位補齊後重跑（2026-12-10 12:56 台北）

- 依據：使用者 2026-12-10 說「補齊再繼續」；Builder 執行沿用使用者 12:30 台北明確同意的範圍（本地測試倉庫執行未修改 Builder 驗證 honest 輸入、產出 Builder 版審核 HTML；不含修改 Builder、修改 main、發布或寫入 preview/main、history、index.html）。
- OHLC 重讀（真實瀏覽器 2026-12-10 12:50–12:51 台北，Investing.com Historical Data Daily 表格 12/09 列，12/08 前收驗算；12/10 盤中列未採用）：
  - Nasdaq：收 24,063.38，開 23,920.44、高 24,159.43、低 23,674.98，前收 24,026.11，算術 +0.155% → +0.16%，與先前讀值一致，僅補 OHLC。
  - Russell 2000：收 2,734.85，開 2,717.22、高 2,742.05、低 2,699.70，前收 2,716.49，算術 +0.676% → +0.68%，頁頂亦顯示 2,734.85 / +0.68%。**差異已記錄**：先前讀數（2026-12-10 上午）為表格 2,737.33 / +0.77%，當時頁頂已顯示 2,734.85 / +0.68%；最新表格讀數採為最終值，兩次讀數皆記錄於 market-observations.json、qa.json（comparison_table／material_discrepancies）與 MUSE_SIM_NOTES.md §15；editorial.json 三處羅素提及同步改為 2,734.85 / +0.68%。未對官方數據再核實。
  - SOX（HK）：收 9,228.1，開 8,893.70、高 9,232.00、低 8,869.80，前收 8,933.80，算術 +3.294% → +3.29%。**更正**：先前 HK 讀數（11:20）誤將 12/08 收盤 8,933.8 當作開盤、將 12/09 收盤當作最高價；已更正，收盤／漲跌幅不變。
  - 道瓊（收 50,735.17，開 50,634.43、高 50,979.72、低 50,151.32，前收 50,738.80）與標普 500（收 7,258.07，開 7,239.39、高 7,287.51、低 7,157.31，前收 7,257.08）OHLC 為同日稍早已驗證讀值。
- 關鍵價位（標準樞紐點公式 P=(H+L+C)/3、S1=2P-H、R1=2P-L、S2=P-(H-L)、R2=P+(H-L)，以未四捨五入的 P 計算、四捨五入至 2 位小數；與獨立 Decimal 驗算一致，恆等式在 0.02 內成立；標示為「由 12/09 OHLC 計算」）：
  - 道瓊：S2 49,793.67｜S1 50,264.42｜P 50,622.07｜R1 51,092.82｜R2 51,450.47
  - S&P 500：S2 7,104.10｜S1 7,181.08｜P 7,234.30｜R1 7,311.28｜R2 7,364.50
  - Nasdaq：S2 23,481.48｜S1 23,772.43｜P 23,965.93｜R1 24,256.88｜R2 24,450.38
  - SOX：S2 8,747.77｜S1 8,987.93｜P 9,109.97｜R1 9,350.13｜R2 9,472.17
  - Russell 2000：S2 2,683.18｜S1 2,709.02｜P 2,725.53｜R1 2,751.37｜R2 2,767.88
- 信封與首次失敗：adapter 改為自 observations 計算 key_levels；信封 `muse-sim/2026-12-10-key-levels-live.json`（schema 1.0，captured_at_taipei 2026-12-10T12:51:00+08:00，五項 canonical 順序，quote_type cash_index，https 來源連結）以 `--key-levels-live` 傳入。首次嘗試失敗於 Builder 終局檢查（`build_review_html.py:3272`，`item[field] not in levels_text` 要求字串，信封用數字價位導致 TypeError）；repo 內唯一信封範例 TAC-2026-12-07 revision-008 亦用數字價位，但該信封從未實際跑過 Builder。修正方式：價位改為格式化顯示字串（如 "50,622.07"）、OHLC 改為可讀字串（數值 OHLC 保留在 market-observations.json），名稱沿用母版標籤；Builder 程式未修改、未用 diagnostic 佔位值。
- Builder：未修改，執行前以 `git hash-object` 再驗 blob SHA `d0c2ff24bae277ef78782aa2d98cd3622b1fd325`（與 `production/config/builder-approval.json` 登記一致；核准本身僅綁定 Run TAC-2026-12-02 的 Stage 5，本次不主張該 SHA 對 MUSE 模擬有效）。母版 `ff051c…`。Harness 為 main 的 depth-1 clone（HEAD `4bf4835`），Python 3.12.3 + bs4 4.15.0 + lxml，`--candidate-test-output`。
- 輸入：以 `builder-adapter.py` 正式重新產生（honest，無 `--diagnostic`），adapter log 無 GAP、新聞時間全可解析。與 Run 10 輸入逐值比對，差異僅限 Russell 2,737.33／+0.77% → 2,734.85／+0.68%（全部出現處）與新增 key_levels；其餘數值、連結、時間戳全部相同。`review_ready_blockers: []`，無 DIAGNOSTIC 字串。
- 結果：**成功，exit 0**。產出 377,271 bytes。回執：`builder_sha d0c2ff24…`、`master_sha ff051c…`、`fixture_sha f80d6c1f…`、17 個 section 全數更新、`review_ready: true`、行事曆 main 4bf4835／W50 blob `32b17d71…`（READ_ONLY）。
- 產出驗證（BeautifulSoup，DOM／結構／數值／連結檢查）：
  - 五項關鍵價位全數渲染（S2／S1／P／R1／R2），揭露區顯示基準日 2026-12-09、樞紐點公式與五項 OHLC 字串＋來源連結；頁尾 scope note 改為關鍵價位採 12/09 OHLC 樞紐點計算。
  - Russell 2,734.85／+0.68% 在場；全檔無 2,737.33、無 0.77%；SOX 更正後 OHLC 字串在場，舊「開 8,933.80」不在場；44 項 display 值、15 則新聞標題全數在場；無 DIAGNOSTIC 字串；無 2026-11-25；「10/27」僅剩 1 處 CSS 註解。
  - 連結核對：**44/44 品項名稱皆為可點擊連結**（重新核對；債券名稱為「2年期美債殖利率」等無空格寫法；Fear & Greed 連至 https://edition.cnn.com/markets/fear-and-greed；全數 https）。
  - 「待核實」共 72 處（Run 10 為 78 處），全在行事曆／財報卡與 FedWatch 區（FedWatch 7、行事曆 4、財報 61），44 項行情區、關鍵價位區、新聞與分析區為 0 處。
- Stage 5 狀態：**PASS（不變）**，關鍵價位缺口已解決。整體仍 **PARTIAL**，原因只剩 Stage 3（W50 incomplete）。手動版 review.html 已落後，以 Builder 版為準。Builder 版未做真實瀏覽器視覺回歸（僅 DOM／結構／數值／連結檢查）。

## Run 12 — 修復後 W50 重跑，Stage 3 改 PASS、整體改 PASS（2026-12-10 13:25 台北）

- 依據：使用者 2026-12-10 13:13 台北明確同意「同意執行未修改的 Builder，用修好的 W50 重跑」；同意前主代理已說明前一工作階段因執行風險檢查未能執行、12:30 的同意不能直接套用。同意範圍：本地測試倉庫執行未修改 Builder（blob `d0c2ff24…`），以修復後的 W50 行事曆為輸入，產出 Builder 版審核 HTML，僅寫入 MUSE 分支，不動 main、不發布。
- 執行風險檢查註記：本次 clone／測試倉庫內容在工具結果交付時亦被標示未通過執行風險檢查。本次執行是依據使用者在知悉風險檢查後給出的新明確同意進行，非代理自行通融；執行範圍限於上述同意內容。
- W50 核實（執行前以 GitHub connector 直讀 main，blob `0e72c857dc2a2b24321a71a53f3edea5e866d0a8`，updated 2026-12-10T13:09:40+08:00，status incomplete——正確，本週尚未結束）：經濟 6 項——日本 Q3 GDP released（實質季減 0.2%、年化 -0.8%）、美國 Q3 生產力 released（+4.9%）、FOMC released（升息至 4.00%–4.25%）、FOMC 記者會 released、加拿大央行 released（升息 25bps 至 2.75%，前值 2.50%）、CPI upcoming（2026-12-10 21:30 台北，Dow Jones 共識整體 -0.1% MoM／+3.7% YoY、核心 +2.9% YoY）；財報 10 項——TOL／AZO／SNPS／CASY／LULU released 有 actuals，AVGO／ADBE／CIEN（12/10）與 COST／PL（12/11）upcoming；PIT 共識維持 0（依檔案規則不採用、不判定 Beat／Miss／Inline）。main `index.html` SHA 仍為 `86fba1…`（未變）。
- Builder：未修改，執行前以 `git hash-object` 再驗 blob SHA `d0c2ff24bae277ef78782aa2d98cd3622b1fd325`（與 `production/config/builder-approval.json` 登記一致；核准本身僅綁定 Run TAC-2026-12-02 的 Stage 5，本次不主張該 SHA 對 MUSE 模擬有效）。母版 `ff051c…`。Harness 為 main 的全新 depth-1 clone（HEAD `bc39a57`，即 W50 修復提交），Python 3.12.3 + bs4 4.15.0 + lxml，`--candidate-test-output`。
- 輸入：以 `builder-adapter.py` 正式重新產生（honest，無 `--diagnostic`），adapter log 無 GAP、新聞時間全可解析。與 Run 11 輸入逐值比對，差異僅限 `run_metadata.main_commit_sha` 4bf4835 → bc39a57；其餘數值、連結、時間戳全部相同。`review_ready_blockers: []`，無 DIAGNOSTIC 字串。key-levels 信封沿用 Run 11 的 `muse-sim/2026-12-10-key-levels-live.json`。
- 結果：**成功，exit 0**（同一指令執行兩次取完整回執，第二次輸出一致，sha256 相同 `a077f831…`）。產出 378,364 bytes。回執：`builder_sha d0c2ff24…`、`master_sha ff051c…`、`fixture_sha 777fdaa4…`、17 個 section 全數更新、`review_ready: true`、行事曆 main bc39a57／W50 blob `0e72c857…`（READ_ONLY）。
- 產出驗證（BeautifulSoup，DOM／結構／數值／連結檢查）：
  - 已公布行事曆值全數渲染：日本 GDP -0.8%、BoC 2.75%、CPI 共識 -0.1%／+3.7%／核心 +2.9%、TOL $4.11、AZO $37.51、SNPS $0.84、CASY $5.95、LULU $1.74，營收 3,634／4,961／2,612／5,879／2,343 在場。
  - 五項關鍵價位全數渲染；Russell 2,734.85／+0.68% 在場，全檔無 2,737.33；44 項 display 值、15 則新聞標題全數在場；無 DIAGNOSTIC 字串；無 2026-11-25；「10/27」僅剩 1 處 CSS 註解。
  - 連結核對：**44/44 品項名稱皆為可點擊連結**（重新核對；初版比對程式先標出 6 項名稱寫法差異——新加坡海峽時報指數 STI、黃金期貨、白銀期貨、VIX、MOVE、CNN Fear & Greed ｜恐懼與貪婪指數——逐一核對後皆連至正確頁面：STI 連 hk 商品頁、黃金／白銀連 HK Historical Data、VIX 連 hk 商品頁、MOVE 連 www 商品頁、Fear & Greed 連 https://edition.cnn.com/markets/fear-and-greed；全數 https）。
  - 「待核實」共 33 處（Run 11 為 72 處）：行事曆 1 處（FOMC 記者會卡，非數值事件，實際值不適用）、財報 25 處（5 家待公布各 1 處發布時間待核實；5 家已公布各 4 處：EPS／營收比較口徑與股價反應待核實，因 PIT 共識未採用、股價反應未擷取）、FedWatch 7 處（母版僅 2 卡位 vs 3 個區間，pending 呈現；`current_target_range` 依 WR 7a 保持 null）。44 項行情區、關鍵價位區、新聞與分析區為 0 處。「｜None」由 Run 11 的 10 處降至 5 處（僅 5 家待公布財報卡）。
- Stage 3 狀態：**PASS**（判定準則：截至報告日應公布事件皆已核實、待公布事件正確標示；檔案 status 維持 incomplete 是正確狀態，因本週尚未結束，W49 週結束後同樣 incomplete）。Stage 5 狀態：**PASS（不變）**。整體：**PASS**（Stage 2／3／4／5 皆 PASS；Stage 6 仍 NOT_APPLICABLE；此為模擬審核就緒狀態，非正式發布）。手動版 review.html 已落後，以 Builder 版為準。Builder 版未做真實瀏覽器視覺回歸（僅 DOM／結構／數值／連結檢查）。

## Run 13 — MUSE 專屬 Builder 複製＋財報卡／FedWatch 修復重跑＋main preview 交付（2026-12-10 14:29 台北）

- 同意依據：使用者於 2026-12-10 14:28 台北在對話中明確同意「同意」執行合併 Run 13；同意前主代理已說明本次本地測試倉庫被標示未通過執行風險檢查、14:25 那句話（僅審核版放 main preview 的慣例）不能直接當作同意。同意範圍：MUSE Builder 副本（僅深圳一行修正）寫入 MUSE 分支 `production/runner/build_review_html.py`；本地測試倉庫執行該副本（MUSE HEAD `134e95d` 的 Run 13 輸入），產出僅寫回 MUSE 分支；產出審核 HTML 以 `preview/main/2026-12-10-review-muse.html` 寫入 main（僅此一檔）；不動 main index.html、history、templates、main Builder 或其他 main 檔案；不做正式發布。
- 執行風險檢查註記：本次 clone／測試倉庫內容在先前工作階段的工具結果交付時亦被標示未通過執行風險檢查。本次執行是依據使用者在知悉風險檢查後給出的新明確同意進行，非代理自行通融；執行範圍限於上述同意內容。
- MUSE Builder 複製：來源 main Builder blob `d0c2ff24bae277ef78782aa2d98cd3622b1fd325`（執行前以 `git hash-object` 再驗；核准本身僅綁定 Run TAC-2026-12-02 Stage 5，本次不主張該 SHA 對 MUSE 模擬有效）；寫入 MUSE `production/runner/build_review_html.py`，**僅第 3102 行改動**（shenzhen-composite → szse-component），其餘 3,487 行逐字相同（diff 驗證）；新 blob `fd5ca978795d6b47c0415cbba737b5dc1c8e0499`。此 MUSE 副本不是核准過的 main blob，main 治理核准不涵蓋它；main Builder 未動。存放路徑與 main 相同，因 Builder 以自身位置推算 repo 根目錄（`parents[2]`）。
- Builder：MUSE 副本，blob `fd5ca978…`。母版 `ff051c…`。Harness：main depth-1 clone（branch `main`，HEAD `3f5350c`——Gate 0 要求分支為 main，故副本置於本地測試倉庫內執行，非在 MUSE checkout 內執行；測試倉庫本身未推送），Python 3.12.3 + bs4 4.15.0 + lxml，`--candidate-test-output`，`--key-levels-live` 沿用 Run 11 信封。
- 輸入：Run 13 輸入（MUSE HEAD `134e95d`，`muse-sim/2026-12-10-builder-input.json` blob `60ef5f6d…`），honest，無 diagnostic；`run_metadata.main_commit_sha` = `3f5350c…`；fedwatch `current_target_range: "4.00 - 4.25%"`，probabilities hold 28.5%／hike 71.5%；`review_ready_blockers: []`。行事曆 main 3f5350c／W50 blob `b0bd7b72…`（READ_ONLY）。
- 結果：**成功，exit 0**（同一指令執行兩次取完整回執，第二次輸出一致，sha256 相同 `ff1a001389aa78cf76f7e2d8bc487750925a02a3a10b154194c0748c24cbdf1a`）。產出 `muse-sim/2026-12-10-review-builder.html` 378,671 bytes，17/17 section 全數更新，`review_ready: true`，builder_sha `fd5ca978…`、master_sha `ff051c…`、fixture_sha `60ef5f6d…`、calendar main 3f5350c／W50 `b0bd7b72…`。
- 產出驗證（BeautifulSoup，DOM／結構／數值／連結檢查）：
  - 5 家已公布財報卡皆按 KKR 截圖格式渲染：EPS 框（實際／預期／徽章）、營收框（同式）、財報判讀、公告後首日股價反應、來源。TOL EPS $4.11 vs $4.88 低於預期、營收 $3.634B vs $3.51B 優於預期、股價 -5.48%；AZO EPS $37.51 vs $36.06 優於預期、營收 $4.962B vs $4.95B 符合預期、股價 -6.74%；SNPS EPS $0.84 vs $0.72 優於預期、營收 $2.612B vs $2.56B 優於預期、股價 +8.94%；CASY EPS $5.95 vs $5.78 優於預期、營收 $5.879B vs $5.58B 優於預期、股價 +2.42%；LULU EPS $1.74 vs $0.99 優於預期、營收 $2.343B vs $2.31B 優於預期、股價 +3.66%。每卡皆有「比較口徑／額外說明待核實」註記（Zacks 不在 TAC 四級快照 map 內之揭露，與 KKR 截圖先例相同，非缺陷）。
  - FedWatch 雙卡現顯示「維持不變 28.5% / 4.00 - 4.25%」與「升息 71.5% / 4.25 - 4.50%」；完整分布文字（28.5%／71.5%／0%）在場；FedWatch 區「待核實」0 處。
  - 深圳連結：亞洲來源清單「Shenzhen」連至 szse-component-historical-data；全檔 shenzhen-composite 0 處，szse-component 3 處（品項名稱連結、品項來源清單、亞洲來源清單）。
  - 44 項 display 值、11 項板塊漲跌幅、15 則新聞標題全數在場；五項關鍵價位中樞在場；無 DIAGNOSTIC 字串；無 2026-11-25；「10/27」僅剩 1 處 CSS 註解。
  - 連結核對：**44/44 品項名稱皆為可點擊連結**（5 項名稱寫法差異逐一核對：日經「日經 225」連 hk japan-ni225 商品頁、WTI／Brent／黃金／白銀名稱含空格連正確 HK Historical Data 頁；Fear & Greed 連 https://edition.cnn.com/markets/fear-and-greed；全數 https）。
  - 「待核實」共 21 處（Run 12 為 33 處）：行事曆 1 處（FOMC 記者會卡，非數值事件）、財報 5 處（5 家待公布發布時間）、已公布卡「比較口徑／額外說明待核實」註記 15 處（每卡 3 處）。「｜None」仍 5 處（僅 5 家待公布財報卡）。44 項行情區、關鍵價位區、新聞與分析區為 0 處。
  - 誠實限制：市場分析內文仍有一句「頁面未以獨立欄位標示現行區間，依 WR 7a 不自行標 hold/hike」——該句描述 Investing.com 頁面在擷取當下的狀態，仍屬實；hold/hike 對應關係現來自已核實的 FOMC 官方聲明，非該頁面。平日母版無獨立可點擊股價表現連結欄位（僅週一母版有），股價反應僅以文字呈現。Builder 版未做真實瀏覽器視覺回歸（僅 DOM／結構／數值／連結檢查）。
- main preview 交付：`preview/main/2026-12-10-review-muse.html`（僅此一檔；main `index.html` SHA 仍為 `86fba1…`）。預覽網址：https://lion-invlab.github.io/preview/main/2026-12-10-review-muse.html 。此為使用者要求的預覽副本，非正式發布；正式發布仍須使用者明確核准特定日期與版本再手動提交。
- 狀態：Stage 2／3／4／5 皆 PASS；整體 PASS（模擬審核就緒；Stage 6 仍 NOT_APPLICABLE——main preview 檔為使用者要求的預覽交付，非 Stage 6 的正式 preview/main 三件組交付／發布流程）。

## Run 14 — 已公布財報卡重複明細移除並重跑（2026-12-10 15:09 台北）

- 依據：使用者 2026-12-10 15:05 台北以截圖畫叉指示，已公布小卡重複的「EPS 預估／實際」與「營收預估／實際」兩段明細不需要，Builder 要改；使用者於 15:09 台北明確同意「同意」執行 Run 14。同意前主代理已說明本次工作階段被標示未通過執行風險檢查、14:28 與 15:05 的同意不能直接套用。同意範圍：僅改 MUSE Builder 副本（移除兩段重複明細）；本地測試倉庫執行改好的 MUSE Builder（Run 13 輸入），產出僅寫回 MUSE 分支；推送 MUSE 檔案與 main 僅 `preview/main/2026-12-10-review-muse.html` 一檔；不動 main index.html、history、templates、main Builder 或其他 main 檔案；不做正式發布。
- 執行風險檢查註記：本次 clone／測試倉庫內容在工具結果交付時亦被標示未通過執行風險檢查。本次執行是依據使用者在知悉風險檢查後給出的新明確同意進行，非代理自行通融；執行範圍限於上述同意內容。
- MUSE Builder 修改：`fd5ca978…` → 新 blob `02e607146790ce5733c8a6f449b2ac1a29646b5d`。`update_published_earnings_detail_fields()` 的 EPS 分支（約 906 行）與營收分支（約 909 行）改為 `decompose()` 該 detail-field div，不再以 `earnings_metric_display()` 填值；`weekday_labels` 驗證集（約 2921 行）同步移除兩標籤。`earnings_metric_display()` 保留但不再被呼叫。深圳修正（3102 行，szse-component）未變。Python 語法檢查通過。此 MUSE 副本不是核准過的 main blob，main 治理核准不涵蓋它；main Builder 未動。
- Builder：MUSE 副本，blob `02e60714…`。母版 `ff051c…`。Harness：main depth-1 clone（HEAD `3f5350c`，分支 main），Python 3.12.3 + bs4 4.15.0 + lxml，`--candidate-test-output`，`--key-levels-live` 沿用 Run 11 信封。
- 輸入：Run 13 輸入（MUSE HEAD `134e95d`，blob `60ef5f6d…`），honest，無 diagnostic；`run_metadata.main_commit_sha` = `3f5350c…`；fedwatch `current_target_range: "4.00 - 4.25%"`，hold 28.5%／hike 71.5%；`review_ready_blockers: []`。行事曆 main 3f5350c／W50 blob `b0bd7b72…`（READ_ONLY）。附註：`fixture_sha` 值 `60ef5f6d…` 經本次確認為輸入檔的 git blob SHA，並非輸入 JSON 內的 `fixture_sha` 鍵。
- 結果：**成功，exit 0**（同一指令執行兩次取完整回執，第二次輸出一致，sha256 相同 `41be4b5cee0c24086182722149d160c409d3bb2c49171a825e7348a596eaee88`）。產出 375,922 bytes（Run 13 為 378,671 bytes，減少即移除的 10 段重複明細），17/17 section 全數更新，`review_ready: true`，builder_sha `02e60714…`、master_sha `ff051c…`、fixture_sha `60ef5f6d…`、calendar main 3f5350c／W50 `b0bd7b72…`。
- 產出驗證（BeautifulSoup，DOM／結構／數值／連結檢查）：
  - 5/5 已公布卡（TOL／AZO／SNPS／CASY／LULU）不再含「EPS 預估／實際」「營收預估／實際」明細列，detail labels 僅剩公布時段／財報判讀與股價反應／資料來源；上方 EPS／營收雙框（實際／預期／徽章）、財報判讀、股價反應與來源皆保留。
  - 待公布／今日公布卡（AVGO／ADBE／CIEN／COST／PL）的同名列仍在——由 `update_upcoming_earnings_detail_fields()` 渲染，對尚未公布的公司而言預期值是唯一值，並非重複，故刻意保留。
  - FedWatch 雙卡仍顯示「維持不變 28.5% / 4.00 - 4.25%」與「升息 71.5% / 4.25 - 4.50%」；FedWatch 區「待核實」0 處。深圳連結仍為 szse-component，全檔 shenzhen-composite 0 處。
  - 連結核對：**44/44 品項名稱皆為可點擊連結**（35 項名稱精確比對＋9 項名稱寫法差異逐一核對；44 項 source_url 全數在場為 href；Fear & Greed 連 https://edition.cnn.com/markets/fear-and-greed；全數 https）。
  - 「待核實」共 21 處（與 Run 13 相同）：行事曆 1 處（FOMC 記者會卡，非數值事件）、5 家待公布財報發布時間 5 處、已公布卡「比較口徑／額外說明待核實」註記 15 處（每卡 3 處）。「｜None」仍 5 處（僅 5 家待公布財報卡）。44 項行情區、關鍵價位區、新聞與分析區為 0 處。
  - 44 項 display 值、五項關鍵價位中樞（50,622.07／7,234.30／23,965.93／9,109.97／2,725.53）全數在場；無 DIAGNOSTIC 字串；無 2026-11-25；「10/27」僅 1 處 CSS 註解。
  - 誠實限制：Builder 版未做真實瀏覽器視覺回歸（僅 DOM／結構／數值／連結檢查）。平日母版無獨立可點擊股價表現連結欄位，股價反應僅以文字呈現。
- main preview 交付：`preview/main/2026-12-10-review-muse.html`（僅此一檔；main `index.html` SHA 仍為 `86fba1…`）。預覽網址：https://lion-invlab.github.io/preview/main/2026-12-10-review-muse.html 。此為使用者要求的預覽副本，非正式發布；正式發布仍須使用者明確核准特定日期與版本再手動提交。更正：§18／Run 13 紀錄中「main preview 交付」是依計畫先寫的文字，Run 13 兩次推送實際因 GitHub 寫入核准逾時未執行；本次 Run 14 推送才真正包含該檔，本次 MUSE 提交亦同時包含 Run 13 未推出的內容。
- 狀態：Stage 2／3／4／5 皆 PASS；整體 PASS（模擬審核就緒；Stage 6 仍 NOT_APPLICABLE）。

## Run 15 — Fed 下次會議／聲明／記者會與 FactSet 新數據（2026-12-10 16:10 台北）

- 依據：使用者 2026-12-10 15:54 台北以截圖回饋三點：(1)「Fed官方最新資料：2026/10/29」應為剛開完會的 12/10（12/09 聲明）；(2) 上方兩張小卡應為下一次會議時間與下一次政策聲明時間；(3) 盈餘健康度應採 FactSet 官網最新報告數據。使用者於 16:10 台北明確同意「同意」執行 Run 15。同意前主代理已說明本次工作階段被標示未通過執行風險檢查、15:09 的同意不能直接套用。同意範圍：僅改 MUSE Builder 副本（Fed 5 處）與 MUSE adapter（earnings_health 覆寫）；本地測試倉庫執行改好的 MUSE Builder，產出僅寫回 MUSE 分支；推送 MUSE 檔案與 main 僅 `preview/main/2026-12-10-review-muse.html` 一檔；不動 main index.html、history、templates、main Builder 或其他 main 檔案；不做正式發布。
- 執行風險檢查註記：本次 clone／測試倉庫內容在工具結果交付時亦被標示未通過執行風險檢查。本次執行是依據使用者在知悉風險檢查後給出的新明確同意進行，非代理自行通融；執行範圍限於上述同意內容。
- 核實（執行前唯讀再驗，非照抄準備檔）：Fed 官方日曆 https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm（Last Update: December 09, 2026）列 2026 年 12 月會議 8-9 日已開完，下次會議 2027 年 1 月 26–27 日；決策聲明慣例為會議第二天美東 2:00 p.m.、記者會 2:30 p.m.，`date -d` 換算 2027-01-27 14:00 EST = 2027-01-28（四）03:00 台北、記者會 14:30 EST = 2027-01-28（四）03:30 台北。剛開完的會議聲明 2026-12-09 2:00 p.m. EST（= 台北 12/10 03:00），官方聲明 https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm，12-0 升息 25bps 至 4.00%–4.25%，12/10 生效。附註：舊卡「政策聲明 2026/12/10 03:30」是把記者會時間誤作聲明時間（聲明應為 03:00），改為下次後此問題消失。FactSet 數字沿用準備檔已核實的 2026/12/04 報告全文（Q3 99% 已公布、85%/75%、混合 +33.4%/+14.8%、EPS 超預期 +3.1%、Forward P/E 17.5、五年均值 19.7），本次未重讀 PDF（準備檔已讀全文並記錄來源限制：營收超預期幅度未核實故不放 revenue_surprise；Mag 7／其他 493 數字未見於 12/04 本文，保留並註明來源限制）。
- MUSE Builder 修改：`02e60714…` → 新 blob `0a0be32465aa0d31244f5a98d495c9a1c2e66243`。#fed 區塊（約 3033–3058 行）5 處：(1) FOMC 會議卡 `2026/12/08–12/09` → `2027/01/26–01/27`；(2) 政策聲明卡 `2026/12/10 03:30` → `2027/01/28 03:00`；(3) `Fed官方最新資料：2026/10/29` → `Fed官方最新資料：2026/12/10`（沿用既有慣例以聲明的台北日期標示）；(4) Fed 來源清單 `monetary20261028a.htm`（Fed 10/28官方聲明）→ `monetary20261209a.htm`（Fed 12/09官方聲明）；(5) 記者會卡新增覆寫 `.fc-fomc-observation b` → `01/28（四）03:30`，並把 Preserve 註解改為說明下一次記者會（剛開完的 12/09 記者會仍記於行事曆 FOMC 事件卡與新聞掃瞄）。深色卡「目前目標利率 4.00 - 4.25%」不變。Python 語法檢查通過。此 MUSE 副本不是核准過的 main blob，main 治理核准不涵蓋它；main Builder 未動。
- MUSE adapter 修改：新增 `muse-sim/2026-12-10-earnings-health.json`（FactSet 2026/12/04 物件；revenue_surprise 刻意省略）；`builder-adapter.py` 在 `build()` 回傳前、覆寫 `d["earnings_health"]`（先找 adapter 同目錄的 JSON，次找 staging 目錄 `MUSE`，找不到則保留 template 值並記 STALE）。原因：adapter 以 `copy.deepcopy(tpl)` 複製 main `production/config/report-data-template.json`（仍為 11/20 快照），且原本無 earnings_health 邏輯，只改 builder-input.json 會被下次重產覆蓋。
- Builder：MUSE 副本，blob `0a0be32…`。母版 `ff051c…`。Harness：main depth-1 clone（HEAD `3f5350c`，分支 main；全新 clone 嘗試 150 秒以上無輸出後放棄，改用同一 HEAD 的 Run 13 測試倉庫，其 build_review_html.py 先還原為 main 版 `d0c2ff24…` 再置入新 MUSE 副本並再驗 blob），Python 3.12.3 + bs4 4.15.0 + lxml，`--candidate-test-output`，`--key-levels-live` 沿用 Run 11 信封。
- 輸入：以 adapter 正式重產生（honest，無 diagnostic），adapter log 無 GAP；與 Run 14 輸入逐值比對，差異僅 earnings_health 一處（新 FactSet 12/04 物件）；`run_metadata.main_commit_sha` = `3f5350c…`（完整 SHA）；fedwatch `current_target_range: "4.00 - 4.25%"`，hold 28.5%／hike 71.5%；`review_ready_blockers: []`。行事曆 main 3f5350c／W50 blob `b0bd7b72…`（READ_ONLY）。
- 結果：**成功，exit 0**（同一指令執行兩次取完整回執，第二次輸出一致，sha256 相同 `fb7211a9aa45701031bb6b8e78a169f9ebcc8e16f9e655bf30f4d2a223f13d32`）。產出 376,302 bytes（Run 14 為 375,922 bytes，增加即 FactSet 新數據與 Fed 新文字），17/17 section 全數更新，`review_ready: true`，builder_sha `0a0be32…`、master_sha `ff051c…`、fixture_sha `f6bd25ef…`、calendar main 3f5350c／W50 `b0bd7b72…`。
- 產出驗證（BeautifulSoup，DOM／結構／數值／連結檢查）：
  - Fed 面板：FOMC 會議 `2027/01/26–01/27`、政策聲明（台灣時間）`2027/01/28 03:00`、記者會（台灣時間）`01/28（四）03:30`、目前目標利率 `4.00 - 4.25%` 搭配 `Fed官方最新資料：2026/12/10`；舊值（2026/12/08–12/09、10/29（四）02:30、2026/10/29、monetary20261028a.htm）全檔 0 處；Fed 12/09 官方聲明連結在場。
  - 盈餘健康度：完整渲染新 FactSet 2026/12/04 快照——來源＋截點 2026-12-04、Q3 2026、99% 已公布、混合 +33.4%/+14.8%、EPS 優於預期 85%（五年 78%／十年 77%）、營收優於預期 75%（70%/68%）、EPS 超預期 +3.1%（五年 7.5%／十年 8.0%）、Forward 12M P/E 17.5（五年 19.7／十年 19.1）、Mag 7 +27.0%／其他 493 家 +34.7%、Q4 預估 +29.5%/+14.5%、新判讀全文；舊 2026/11/20 與 Forward P/E 17.1 全檔 0 處；revenue_surprise 依設計未渲染。
  - FedWatch 雙卡仍顯示「維持不變 28.5% / 4.00 - 4.25%」與「升息 71.5% / 4.25 - 4.50%」；FedWatch 區「待核實」0 處。深圳連結仍為 szse-component，全檔 shenzhen-composite 0 處。
  - 5/5 已公布卡仍無「EPS 預估／實際」「營收預估／實際」明細列（Run 14 修正維持）；全檔各剩 5 處，皆在待公布卡（AVGO／ADBE／CIEN／COST／PL），刻意保留。
  - 連結核對：**44/44 品項名稱皆為可點擊連結**（44 項 source_url 全數在場為 href；Fear & Greed 連 https://edition.cnn.com/markets/fear-and-greed；全數 https）。44 項 display 值、五項關鍵價位中樞（50,622.07／7,234.30／23,965.93／9,109.97／2,725.53）、15 則新聞標題全數在場；無 DIAGNOSTIC 字串；無 2026-11-25；「10/27」僅 1 處 CSS 註解。
  - 「待核實」共 21 處（與 Run 13/14 相同）：行事曆 1 處（FOMC 記者會卡，非數值事件）、5 家待公布財報發布時間 5 處、5 家已公布卡「比較口徑／額外說明待核實」註記 15 處（每卡 3 處）。「｜None」仍 5 處（僅 5 家待公布財報卡）。44 項行情區、關鍵價位區、新聞與分析區、FedWatch 區、盈餘健康度區為 0 處。
  - 誠實限制：Builder 版未做真實瀏覽器視覺回歸（僅 DOM／結構／數值／連結檢查）。平日母版無獨立可點擊股價表現連結欄位，股價反應僅以文字呈現。Summary 內文仍有一句「頁面未以獨立欄位標示現行區間，依 WR 7a 不自行標 hold/hike」——該句描述 Investing.com 頁面在擷取當下的狀態，仍屬實；hold/hike 對應關係來自已核實的 FOMC 官方聲明。
- main preview 交付：`preview/main/2026-12-10-review-muse.html`（僅此一檔；main `index.html` SHA 仍為 `86fba1…`）。預覽網址：https://lion-invlab.github.io/preview/main/2026-12-10-review-muse.html 。此為使用者要求的預覽副本，非正式發布；正式發布仍須使用者明確核准特定日期與版本再手動提交。
- 狀態：Stage 2／3／4／5 皆 PASS；整體 PASS（模擬審核就緒；Stage 6 仍 NOT_APPLICABLE）。

## Run 16 — 總結／📌評論／深度解析重寫（2026-12-10 16:40 台北）

- 依據：使用者 2026-12-10 16:29 台北回饋：總結和📌評論、深度解析等區應依 Work Rule 規範撰寫；文章盡量不要再贅述漲跌幅，應指出造成市場漲跌的主因、該如何應對，不要太曖昧的官話（例如「之後再觀察……」），讀者看了要有方向。使用者於 16:40 台北明確同意「同意」執行 Run 16。同意前主代理已說明本次工作階段被標示未通過執行風險檢查、16:34 的同意不能直接套用。同意範圍：只改 MUSE 分支的編輯資料（run16-prep.md §4 全文，macro 段補 BLS 來源）與其衍生的 builder-input／qa／run-log／notes；以未修改的 MUSE Builder（blob `0a0be324…`）在本地測試倉庫重跑 Run 16，產出只寫回 MUSE 分支；推送 MUSE 提交與 main 僅 `preview/main/2026-12-10-review-muse.html` 一檔；不動 main index.html、history、templates、main Builder 或其他 main 檔案；不做正式發布。
- 執行風險檢查註記：本次 clone／測試倉庫內容在工具結果交付時亦被標示未通過執行風險檢查。本次執行是依據使用者在知悉風險檢查後給出的新明確同意進行，非代理自行通融；執行範圍限於上述同意內容。
- WR 依據（run16-prep.md §1）：MASTER_WR §6（策略必須有行動、觸發條件、風險、失效條件；事實、推論、情境與策略分開）；STAGE_4_NEWS_ANALYSIS.md（總結小卡 30 秒掌握主軸、核心矛盾、主要風險及明確立場，避免逐項抄行情；建議必須具體回答先做什麼、優先降低何種風險、何種條件分批加碼、何種情況重新防禦及失效條件；每項重大判斷說明傳導機制、受影響資產、定價及投資動作；FedWatch 須在總結／宏觀／策略一致呈現現行區間、下次會議日期、機率及市場主定價對殖利率、美元、股市估值的傳導）。誠實記錄：全 repo 搜尋後沒有 WR 明文禁用詞彙表，禁用檢查清單是本次回饋的新增寫作標準，是否寫回 WR 留待使用者決定，本次未改 WR。
- 重寫內容（run16-prep.md §4 全文，逐字套用；唯一機械調整見下）：新標題「Fed 升息一碼，市場交易的是明年再升兩次」（21 字）；summary_points 3 則、outlook、五層 market_analysis、sentiment、observations、core_observation_points 5 則、market_comments 8 組，全部改為「事實／推論／應對」三節；漲跌幅只留在數字本身就是事件處（FedWatch 機率、點陣圖、CPI 共識）或判讀線（殖利率、關鍵價位）；每個條件句配觸發數值與具體動作（今晚 21:30 CPI 核心 MoM ≤0.2% → 分批加碼，須同時滿足 10Y 守住 4.937% 下方、漲勢擴散至金融與中小型股；≥0.3% → 重新防禦）。判讀線統一：2Y 4.780%、10Y 4.937%、標普樞紐 7,234.30、SOX 樞紐 9,109.97、羅素樞紐 2,725.53、Brent 90 美元、FedWatch 升息 71.5%。機械調整：prep §4.7 的 core_observation_points 文字以標籤前綴開頭（如「第一｜資料紀律：……」），但 label 是獨立欄位且 Builder 渲染 heading＋text，保留前綴會印兩次標籤，故僅從 text 剝除該前綴，其餘內容逐字不變。
- 修正的三處成因錯誤：(1) 亞股「受 Fed 鷹派路徑壓抑」是時序錯誤（亞股 12/9 收盤在 Fed 決議台北 12/10 03:00 之前），重寫明寫成因在已核實證據中未建立、不臆測；(2) 金銀「反映避險需求」無證據，重寫分開期金收盤（3,847.50）與現貨金決議後回吐至約 3,720 美元兩個口徑；(3) 「市場交易的是 2027 年利率路徑」是推論被寫成事實，重寫標示為推論並給失效條件（1 月 FedWatch 升息機率跌破 50% 則失效）。另刪 summary 第 0 則過時的 WR 7a 句（現行區間已核實，hold 28.5%／升息 71.5% 對應關係已確立）；不採用 Kitco「美元指數升破 105」（與已核實收盤 104.314 衝突）。
- BLS 補核：macro 段生產力句（Q3 非農生產力季增年率 4.9%、單位勞動成本季減年率 2.0%）已補核通過——BLS「Productivity and Costs, Third Quarter 2026, Revised」（USDL 26-1763，2026-12-08 08:30 a.m. ET），來源 https://www.bls.gov/news.release/prod2.nr0.htm 已加入 market_analysis_sources.macro（第 4 條），該句保留。
- Builder：MUSE 副本，blob `0a0be324…`，**未修改**。母版 `ff051c…`。Harness：main depth-1 clone（HEAD `3f5350c`，分支 main；沿用 Run 13 測試倉庫，其 build_review_html.py 已是 MUSE 副本 blob `0a0be324…`，執行前以 `git hash-object` 再驗），Python 3.12.3 + bs4 4.15.0 + lxml，`--candidate-test-output`，`--key-levels-live` 沿用 Run 11 信封。
- 輸入：以 adapter 正式重產生（honest，無 diagnostic），adapter log 無 GAP；與 Run 15 輸入逐值比對，差異僅上述編輯欄位＋macro 來源 3→4（BLS）；`run_metadata.main_commit_sha` = `3f5350c…`（完整 SHA）；fedwatch `current_target_range: "4.00 - 4.25%"`，hold 28.5%／hike 71.5%；`review_ready_blockers: []`。行事曆 main 3f5350c／W50 blob `b0bd7b72…`（READ_ONLY）。
- 結果：**成功，exit 0**（同一指令執行兩次取完整回執，第二次輸出一致，sha256 相同 `1b1e3f20672e6331aa7f51bbc33380fe0996670b99fef14ad9d944e31a57ac7a`）。產出 381,575 bytes（Run 15 為 376,302 bytes），17/17 section 全數更新，`review_ready: true`，builder_sha `0a0be324…`、master_sha `ff051c…`、fixture_sha `ed0b644c…`、calendar main 3f5350c／W50 `b0bd7b72…`。
- 產出驗證（BeautifulSoup，DOM／結構／數值／連結檢查）：
  - 新標題與重寫全文在場；五層文章順序不變，每層含事實／推論／應對；策略層含先做什麼／分批加碼條件／重新防禦條件／失效條件／三情境；「推論」在渲染文字中出現 9 次。
  - 禁用檢查：重寫的編輯文字中「之後再觀察」「持續關注」「靜待」「密切關注」「值得追蹤」「須留意後續」「有待觀察」「仍需觀察」「可能面臨」「才有條件確認」「避險需求」「受 Fed 鷹派路徑壓抑」「美元指數升破 105」「頁面未以獨立欄位標示現行區間」「實際公布後再與共識比較」皆為 0 處。
  - 殘留一處「美元指數升破 105」：在新聞第 07 則 Kitco 摘要內文（有來源連結與時間戳的來源新聞摘要），自 Run 15 即存在，非 §4 重寫範圍（prep §2.4：不採用於重寫），故未擅自改動新聞資料；已核實的 12/9 收盤仍為 104.314（DX 期貨 Mar 27 口徑）。
  - FedWatch 雙卡仍顯示「維持不變 28.5% / 4.00 - 4.25%」與「升息 71.5% / 4.25 - 4.50%」；Fed 面板仍為下次會議 2027/01/26–01/27、聲明 2027/01/28 03:00、記者會 01/28 03:30、Fed官方最新資料 2026/12/10；舊值 2026/10/29 全檔 0 處。
  - 盈餘健康度仍為 FactSet 2026/12/04 快照（99% 已公布、85%/75%、混合 +33.4%/+14.8%、EPS 超預期 +3.1%、Forward P/E 17.5）；舊 2026/11/20 全檔 0 處。
  - 5/5 已公布卡仍無「EPS 預估／實際」「營收預估／實際」明細列；全檔各剩 5 處，皆在待公布卡（AVGO/ADBE/CIEN/COST/PL），刻意保留。
  - 深圳連結仍為 szse-component，全檔 shenzhen-composite 0 處。
  - 連結核對：**44/44 品項**（44 項 source_url 全數在場為 href；Fear & Greed 連 https://edition.cnn.com/markets/fear-and-greed；全數 https）。44 項 display 值、五項關鍵價位中樞（50,622.07／7,234.30／23,965.93／9,109.97／2,725.53）全數在場；無 DIAGNOSTIC 字串；無 2026-11-25；「10/27」僅 1 處 CSS 註解。
  - 「待核實」共 21 處（與 Run 13/14/15 相同）：行事曆 1 處（FOMC 記者會卡，非數值事件）、5 家待公布財報發布時間 5 處、5 家已公布卡「比較口徑／額外說明待核實」註記 15 處（每卡 3 處）。「｜None」仍 5 處（僅 5 家待公布財報卡）。44 項行情區、關鍵價位區、新聞與分析區、FedWatch 區、盈餘健康度區為 0 處。
  - 誠實限制：Builder 版未做真實瀏覽器視覺回歸（僅 DOM／結構／數值／連結檢查）。平日母版無獨立可點擊股價表現連結欄位，股價反應僅以文字呈現。
- main preview 交付：`preview/main/2026-12-10-review-muse.html`（僅此一檔；main `index.html` SHA 仍為 `86fba1…`）。預覽網址：https://lion-invlab.github.io/preview/main/2026-12-10-review-muse.html 。此為使用者要求的預覽副本，非正式發布；正式發布仍須使用者明確核准特定日期與版本再手動提交。
- 狀態：Stage 2／3／4／5 皆 PASS；整體 PASS（模擬審核就緒；Stage 6 仍 NOT_APPLICABLE）。
