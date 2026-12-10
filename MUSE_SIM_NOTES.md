# MUSE 模擬筆記 — 重做 2026-12-10 TAC 投資早報（交易日 2026-12-09）

- 模擬 Run：MUSE-SIM-2026-12-10；分支：MUSE（從 main HEAD 4bf483578fcd98906ad4b21739fe6c3196eccff9 建立）
- main 完全未動：沒有修改、刪除或合併到 main，沒有動 index.html、preview/main、history、data/calendar。
- 模擬產出只在 MUSE 分支的 muse-sim/ 下，不發布、不部署 Pages。

## 1. Work Rule：分支裡已有的內容與本模擬的修改

MUSE 分支是從 main 建立的，因此以下 Work Rule 原本就已在分支內（與 main HEAD 相同），不是另外複製：
- production/MASTER_WR.md v1.12、production/stages/STAGE_1–6、production/contracts/（RUN/HANDOFF/SOURCE_POLICY/DATA_SCHEMA/MOTHER_TEMPLATE_QA/HTML_BUILDER/PUBLISH/QA/STATUS_ENUM）、production/config/mother-template-manifest.json、production/templates/weekday-mother-template.html、production/config/report-data-template.json、data/calendar/weeks/2026-W50.json（唯讀使用，未寫回）。

本模擬在分支內對規則做的修改（僅適用本模擬，不動 main）：
1. **Stage 2 來源驗證降級（模擬限定）**：WR 要求 44 項以 Investing.com Historical Data 直讀為唯一主來源。但 Muse 環境的 browser.open 對 investing.com 全站回「Opening this URL is not allowed by domain policy」，44 頁全部無法直讀。本模擬改以「至少 2 個獨立來源交叉核實」作為 BACKUP_VERIFIED 的驗證標準，每項保留來源 URL 與原文證據，並在 observations 與 QA 中逐項揭露。理由：否則模擬無法進行；代價是 0 項 VERIFIED，見 QA。
2. **Builder 不執行（模擬限定）**：官方 Builder build_review_html.py 的核准 blob SHA d0c2ff24… 僅核准用於特定 Run TAC-2026-12-02 的 Stage 5，且 Stage 5 執行前須比對 Stage 1 治理 SHA 快照與 main 全清單，任何差異即 fail-closed。模擬 Run 不是正式 Run，無法滿足該治理鏈，因此未執行 Builder，改用母版結構手動組裝（見 §3）。理由：避免偽造治理核准；代價是未經 Builder 的 DOM 驗證、視覺回歸與互動測試。
3. **Stage 1/Stage 6 不執行**：模擬不建立正式 Run、不寫 run-state.json、不交付 preview/main、不發布。Stage 3 行事曆直接讀 main 的 W50.json（唯讀），未自建資料庫——因為 W50 檔本身就是當週資料庫，另建一套只會增加分歧；但 W50 檔的日本 GDP 與 BoC 狀態已過時，本模擬以新聞獨立查證補正，並在 editorial 與 QA 中註明（未回寫 W50 檔）。

## 2. 重新抓取的方法
- 44 項行情：分 3 組平行重抓（美股指數＋11 ETF、亞洲／歐洲 12 項、債券／匯率／能源／貴金屬／風險 16 項＋FedWatch）。每項先試 browser.open 開 Investing.com 歷史頁，全部被網域政策拒絕（attempt 計為 TOOL_READ_FAILURE），再以 browser.search 交叉核實（新華社/AP、Morningstar、Nasdaq OMX、Finnhub 16:00 EST、美國財政部、Reuters 結算價、TradingView、FGScore 等），至少 2 個獨立來源一致才採用；衝突值採多數共識並在 evidence 註明。
- FedWatch：現行區間以 Fed 12/09 官方聲明核實為 4.00%–4.25%；機率因 Investing.com 直讀被擋，改用 CME 期貨法鏡像交叉核對，明確標示不得稱為 Investing.com 或 CME 官方數據。
- 新聞：時間窗台灣時間 2026-12-09 12:00 至 2026-12-10 05:25；焦點 5 則、頭條 10 則，先以 browser.search 查證、關鍵原文以 browser.open 讀過；原始發布時間以原文為準。Nvidia 10-Q 延遲（美東 12/9 17:17，台灣 12/10 06:17）在截點之後，依時間窗排除；日本 Q3 GDP（12/8）與紐西蘭央行升息（12/9 09:00 台灣）在窗前，排除。
- 行事曆／財報：讀 main data/calendar/weeks/2026-W50.json（status incomplete；經濟 6 筆、財報 10 筆；共識全 null）。已公布財報實際值（TOL/AZO/SNPS/CASY/LULU）以新聞獨立查證，W50 檔內全為 null，共識口徑各來源不一致，故不作 Beat／Miss 判讀。

## 3. 審核版 HTML 的做法
- 母版：production/templates/weekday-mother-template.html（週二至週五，345,312 bytes）。該母版是 2026-10-28 樣本填寫版，分析區塊為空 div、由 Builder 從 report-data.json 填入；本模擬未執行 Builder，因此改以「合乎母版結構的手動組裝」：沿用母版的章節順序與 section id（overview、sentiment、global-markets、industry-bonds-fx-commodities、fed、calendar、earnings、global-focus、headlines、market-analysis），以簡化 CSS 重現版面，填入本模擬的行情、新聞與分析，並在檔案開頭以深色橫幅明確標示「MUSE 模擬版｜非正式審核版」。
- Stage 4 分析為本模擬自己寫作（三段式總結、五層市場分析、六領域政治掃描、盤面觀察），未抄官方 stage4-editorial-content.json；總結標題與官方不同（官方：Fed偏鷹壓抑大盤，半導體強彈但輪動未全面擴散）。

## 4. 與官方版的對照（摘要，完整表見 muse-sim/2026-12-10-qa.json）
- 44 項行情：23 項一致、9 項接近（口徑／時點差異）、11 項不一致（待核）、1 項官方無資料（MOVE）。
- 一致的包括：Nasdaq +0.16%、SOX +3.29%、日經 -1.10%、KOSPI -1.27%、台股 -0.88%、STI -0.69%、上證 -0.12%、深證 -0.94%、恆生 -0.49%、DAX +0.84%、CAC +0.79%、STOXX +0.43%、11 檔 ETF 中 10 檔（XLB +1.27%、XLI +1.09%、XLK +0.83% 等）。
- 實質不一致（須裁決）：道瓊（官方 50,582.04 / -0.31% vs 本模擬 50,735.17 / -0.01%）、標普500（官方 7,241.98 / -0.21% vs 本模擬 7,258.07 / +0.01%）——Investing.com 直讀值與通訊社收盤報導直接衝突，須以 live browser 直讀 Investing.com 原頁裁決，本模擬無法裁決。
- 口徑差異：黃金／白銀（官方 2027-01 合約 vs 本模擬活躍合約）、美債（官方 Investing.com 殖利率 vs 本模擬財政部 Par Yield）、匯率（報價時點差異，EUR/USD 1.0890 vs 1.08755 等）、WTI/Brent（官方 -0.13%/-0.93% vs 本模擬 -0.34%/-1.16%）、VIX（官方 20.53 / -5.96% vs 本模擬 20.73 / -5.04%）、Fear & Greed（官方 28 vs 本模擬 29）、FedWatch（官方維持 26.1%／升息 73.9% vs 本模擬 28.9%／66.2%／50bp以上 4.9%，方向一致、機率水準不一致）。
- MOVE：官方 SOURCE_NO_DATA；本模擬以 TradingView 備援 88.74 / -0.78% 填補，但 Yahoo ^MOVE 另報 93.51，衝突已揭露。
- 新聞：焦點 5 則主題與官方完全重合（Fed 升息、點陣圖、BoC、原油庫存、Warsh 記者會）；EIA 庫存官方 236 萬桶 vs 本模擬 240 萬桶（四捨五入／來源口徑）。頭條部分重合，官方的 Nvidia 10-Q 延遲與 Blackwell 出口限制因在截點之後被本模擬排除，改以 Megaspeed 起訴案覆蓋晶片出口主題。
- 官方 Run 整體狀態 PARTIAL（Stage 2 PARTIAL、Stage 5 PARTIAL）；本模擬整體狀態亦為 PARTIAL，原因不同（見 QA）。

## 5. 自我品質評估
- 內容品質：總結、五層分析與新聞摘要為獨立寫作，邏輯自洽、與本模擬的數據一致；焦點新聞主題覆蓋完整。行情數字 23/44 與官方完全一致，顯示備援交叉核實在多數項目上是可靠的。
- 最大弱點：(1) 0 項 Investing.com 直讀，方法上不及官方的 Box 瀏覽器直讀；(2) 道瓊／標普 500 兩項核心指數與官方直接衝突且未解決；(3) 金銀合約月份口徑錯誤，未按 WR 擷取 contract_label；(4) FedWatch 機率非官方直讀；(5) 手動組裝 HTML 未經 Builder 驗證、視覺回歸與互動測試，版面精緻度不及正式審核版。
- 結論：本模擬達到「可比較的審核草稿」水準，但未達到可直接發布的正式版水準；若要達到正式版，必須解決 Investing.com 直讀（live browser）與道瓊／標普衝突裁決，並以 Builder 重新組裝。

## 6. 過程中最花時間／最容易卡住的環節
1. Investing.com 全站無法直讀：44 頁全部被 browser.open 網域政策拒絕，是全程最大的方法卡點；改用備援交叉核實後，每項仍需 2 個以上來源比對，耗時最長。
2. 來源衝突裁決：道瓊／標普、XLU/XLRE、金銀合約月份、MOVE 兩系數值、財報共識（SNPS $4.12 vs $3.74 等）皆有衝突，需逐項記錄而非默默取捨。
3. 母版結構：weekday 母版是樣本填寫版而非空白模板，Builder 又因 SHA 治理無法在模擬 Run 執行，手動組裝需自行對齊章節與 id，且無法做視覺回歸。
4. 新聞時間窗：多則新聞的原始發布時刻在頁面上不完整（僅日期、或 Published/Updated 矛盾），須逐則標註待核；Nvidia 10-Q 等熱門題材因在截點之後而必須排除，容易被誤認為遺漏。

## 7. 檔案清單（MUSE 分支）
- muse-sim/2026-12-10-review.html（模擬審核版，29.7 KB）
- muse-sim/2026-12-10-market-observations.json（44 項＋FedWatch，含來源與證據）
- muse-sim/2026-12-10-editorial.json（Stage 4：總結、五層分析、政治掃描、新聞、行事曆註記）
- muse-sim/2026-12-10-qa.json（自評＋完整官方對照表）
- MUSE_SIM_NOTES.md（本檔案）
