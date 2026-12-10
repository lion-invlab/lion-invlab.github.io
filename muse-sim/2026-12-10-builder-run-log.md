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
