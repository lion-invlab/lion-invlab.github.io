# TAC 投資早報 R3｜唯一工作規則

版本：1.0｜2026-12-17
本檔是 Main 早報及 TAC 行事曆資料庫維護的唯一權威規則。使用者最新明確指示優先。舊 WR、Stage 文件、contracts、cutover 與舊 Prompt 均已作廢；只供 archive 追溯。規則衝突時依序採：使用者明確指示 → 本檔來源政策 → 編輯內容要求 → 格式要求。不得自行新增 Gate、檢核或資料來源。

## 1. 共通原則
- 先核實再呈現；不猜值、不捏造新聞、不以舊快照冒充當日資料。區分已核實、待核實、暫缺、工具讀取失敗及休市。
- 模型只負責讀取來源並回報事實、撰寫編輯文字；Run ID、日期綁定、時間戳、SHA、enum、receipt、狀態、連結及格式欄位由程式產生或正規化，不要求模型手填。
- 不得以單項缺漏阻止無依賴工作繼續。工具讀取失敗不等於來源無資料；沒有歷史列不等於休市。
- 上漲標紅、下跌標綠。繁體中文；專業術語首次出現須簡要解釋。固定欄位、母版元件及互動不得擅自刪除或重排。

## 2. 行事曆資料庫維護
- 唯一資料庫為 `data/calendar/weeks/YYYY-Www.json`。台灣時間每個早報製作日週二至週六 04:35 的既有行事曆更新任務是唯一 writer；早報 Stage 3 永遠唯讀。不得建立平行資料庫、改路徑或讓早報回寫週 JSON。
- 更新涵蓋經濟事件、財報事件及當週聯準會官員公開行程，包含演講、聽證、公開活動與媒體訪談／訪問。保留 event ID、日期、時區、國家／公司、狀態、來源及可取得數值。
- 採從寬認定：只要事件身分、日期／期間及實際數值可合理辨識，先保存可用資料。來源更新時間、analyst_count、basis、currency、unit、period_end、raw response、hash、archive 或 PIT 欄位缺漏，填 null／待核實並說明，不得阻擋可用資料或同週其他事件更新。
- EPS、Revenue 分開選源：Yahoo Finance Average Estimate → Investing.com → LSEG I/B/E/S → FactSet Estimates。每個指標取得第一個可用且可辨識公司、期間、指標、數值的平均預期即停止。無法證明公告前截點只標「PIT 未核實」，不得稱為公告前快照。Beat／Miss/Inline 僅在期間、幣別、單位及口徑相容時判定。
- 只有 JSON 無法解析、核心事件身分／日期錯誤、核心事件集合無法辨識，或寫入會破壞既有資料，才阻擋該週寫入。coverage 不完整、可選欄位缺漏、actual 尚未公布、PIT 未核實或部分來源不可讀，均逐項標示並繼續其他事件。寫入後只做必要 JSON parse、ID 唯一性、週別日期及基本 schema 核對。

## 3. Stage 2｜44 項行情與 FedWatch
- 固定 44 項依核准母版欄位：全球市場 17（含 SOX）、S&P 500 十一大產業 ETF 11、公債殖利率 3、外匯 6、能源與貴金屬 4、風險指標 3（VIX、MOVE、CNN Fear & Greed）。FedWatch 獨立，不計入 44。不得增刪或重複計數。
- 使用者提供且能辨識商品、日期及數值的截圖優先於全部 44 項網頁讀取；已提供欄位直接採用、不重抓、不覆蓋，缺欄才補讀。截圖證據不得冒稱瀏覽器直讀。
- 其餘欄位直接讀取核准 Investing.com Historical Data 頁的實際日期列；不得以搜尋摘要、第三方 API 或未核准來源取代，也不得繞過 Cloudflare／登入限制。最多同時讀 4 頁；首次合格值即鎖定，只重讀未解決項，每項最多 5 次，後輪差異不得覆寫鎖定值，除非證明原辨識錯或來源正式更正。
- 特殊標的與顯示：SOX 主來源 Investing.com HK（https://hk.investing.com/indices/phlx-semiconductor-historical-data），Yahoo ^SOX 僅備援／交叉核對；VIX 主來源 Investing.com HK（https://hk.investing.com/indices/volatility-s-p-500），Cboe 作官方交叉核對、Yahoo ^VIX 作備援；Nikkei 225 僅用 Investing.com 固定歷史頁（https://www.investing.com/indices/japan-ni225-historical-data），不得改用其他頁面或 API。11 大產業 ETF 只呈現各 ETF 當日漲跌幅並依幅度排序。44 項標的、URL、selector 以核准母版及 Manifest 為準，不得自行增刪或猜測。
- MOVE 專屬例外：截圖優先；否則 Investing.com MOVE Historical Data。主頁不可讀或無目標日期列時，可直接改用 TradingView ICE:MOVE（https://www.tradingview.com/symbols/ICE-MOVE/），不必完成五次重讀；必須標明實際來源、NON_SESSION 與擷取時間，不得用盤中值當收盤；SIFMA 確認全天休市不得用舊值冒充。CNN Fear & Greed 順序：CNN Business 官方儀表板當前分數及 Last updated → CNN graphdata endpoint → FGScore CNN Provider Index → Financial Context CNN Tracker。Previous close 不得冒充當前分數，不採第三方估算。
- FedWatch 主來源為 Investing.com Fed Rate Monitor（https://www.investing.com/central-banks/fed-rate-monitor）；記錄台灣時間、會議、現行區間及各目標區間機率。現行區間先以最近 FOMC 官方聲明核對；同區間為 hold、高／低一碼為 hike／cut，機率合計須為 100%。CME 僅作方法／交叉核對，不得將 Investing.com 數據稱為 CME 官方數據。
- 每項依自身市場日曆採最近完成時段，target_date 可不同，不得強制共用 trading_date。核對標的、日期／時區、報價口徑及單位。CFD 僅在正常交易日且 Manifest 指定時作平台參考，不等於現貨成交；官方休市即標休市。美股休市仍出刊並標示，美股與美債分開判定；不得用舊值或 repo collector／fragment／快照作正式報價。
- Stage 2 任務卡由既有 `stage2_market_fixture_bootstrap.py`／`run_stage2.py` 產生 `task-stage2.json`，列出 report_date、target_trading_date 及 44 項 id／名稱／指定 URL／核准備援。模型僅輸出 `observations_min`：每項 `id`、`close`、`change_pct`、`row_date`、`row_text`、`source_url`、`captured_at`；captured_at 由程式覆寫生成。模型不得填 group/name、enum、quote_basis、market_session_status、SHA、receipt、Run 綁定或其他時間戳。程式推導所有狀態及證據欄位。
- 事實錯誤（日期不符、價格缺失／非數值、來源不在白名單）只退該項；格式正規化由程式處理；一次列出全部退件。退件寫回 task-stage2，自修每次喚醒最多 3 輪。時限到仍缺項以「待確認」交付，核准備援逐項註記，不以 PARTIAL 阻擋整份。MOVE TradingView 備援仍須證明程式擷取時間在 target_trading_date 美股收盤後；enum 差異由程式正規化，不得整批退件。
- 所有 44 項及 FedWatch 均須有值或明確狀態。44 項名稱／代碼連結依核准母版既有 URL；CNN Fear & Greed 固定連結 CNN 官方頁並同頁開啟。其他行情連結依母版既有開啟方式，不得自行改網址或編造連結。

## 4. Stage 3｜行事曆與財報
- 只讀取 report_date 所屬週 JSON；週一版另讀前一週作上週回顧。財報三分頁固定為「今日公布、即將公布、已公布」；以台北報告日及 05:25 台北時間截點判斷分類，不以 UTC 日期或來源網站日期直接替代台北日期。
- 已公布經濟事件顯示實際值、預期值、前值及影響解讀；已公布財報顯示實際 EPS／Revenue、各自共識、口徑、Beat/Miss/Inline 判讀及公布後股價反應。已公布卡片不得留空白；未取得欄位明確標待核實，不得捏造。EPS 與 Revenue 各自選源。
- 05:25 後才發現的行事曆修正記錄於當次 Run／審核版，交由下一次 04:35 唯一 writer 更新週 JSON，不得由 Stage 3 回寫。

## 5. Stage 4｜新聞與市場分析
- 全球焦點新聞目標 5 則，以總體、政策及全球宏觀事件為主；市場熱門頭條目標 10 則，涵蓋市場、企業、產業及財報。主要來源為 Investing.com 與鉅亨網；重大國際事件可採 Reuters、AP 等可靠原始報導。每則先讀原文，保留原始發布時間、時區、查核時間及可直接開啟的 HTTPS 原文連結。
- 同一報告窗口按原始發布時間判斷；不得以頁面更新時間代替。兩個新聞區功能不同，同一事件不得重複收錄或改寫標題充數；不以行情報價、機率或儀表板充當新聞。合格新聞不足就減少則數並註明。
- 總結不超過 400 個中文字，必須明講昨日市場主要驅動因素；先定性盤勢，再給市場基調與條件式應對。不得只羅列漲跌幅、重複行情卡或寫資料作業語句。週二至週五回顧上一實際交易日；週一回顧上週並展望本週。
- 保留五句速讀，接續深度解析固定五層：政治與地緣政治；政策傳導與企業／產業鏈；宏觀經濟；金融市場定價／情緒／風險；機構資金動向與投資策略。各層說明證據、傳導及市場影響；事實、推論、情境與策略分開。盤面觀察重點列可驗證訊號、確認條件與失效條件，不重複總結或深度解析。
- FedWatch 判讀須先以最近一次 FOMC 官方聲明核對現行利率區間，再依目標區間差異判定維持／升息／降息；總結、宏觀分析及策略一致呈現主定價及可能傳導。
- 政治掃描涵蓋美國政策、美中、中東／俄烏／台海／朝鮮半島、貿易關稅制裁、主要經濟體政治及能源戰略資源；區分正式生效、已宣布未實施、政治表態、市場預期與未核實消息。

## 6. Stage 5–6｜Builder、審核版與發布
- 只使用 Main 唯一 Builder 與核准雙母版；保留 sparkline、漲跌邊框、桌面／手機版、Light／Dark（若母版實際支援）、五句速讀、互動、週一上週區塊及原有版面。週一版型與美股休市是不同條件，不得混為一談。
- 「盈餘健康度」維持隱藏，但保留原 DOM 槽位，不得刪除。用詞統一為「多空分水嶺」，不得使用舊詞「樞紐」。
- 審核版與正式發布分離。Stage 6 只交付審核版，不得自動更新正式首頁。正式發布必須取得使用者對明確 report_date／Preview 版本的獨立核准；未核准不得部署正式首頁或封存正式版。
- 所有必要驗收如實標示；未實際測試不得宣稱通過。不得為了驗收新增重複 Gate。

## 7. 交付與保護
- Run／任務資料須保持同一報告日與 Run 身分；每項嘗試 append-only 保留錯誤碼與原因。模型格式錯誤先正規化，事實錯誤只退該項並列出全部錯誤；最多 3 輪自我修復。到期缺項標待核實，仍交付可用成果。
- 最終交付結果只用 DELIVERED、DELIVERED_WITH_NOTES、FAILED；PARTIAL 缺項以 notes 說明，不得把可交付審核版跳過。
- 任何正式首頁、排程、正式流程切換或移除 MUSE 備援，均須使用者另行明確核准。MUSE 分支唯讀；不得推送、合併、刪除或改寫。Box 不作為當前正式行情擷取工具；既有程式與測試未經證據確認不得刪除。
