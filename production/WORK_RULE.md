# TAC 投資早報 R3｜唯一工作規則

版本：1.0｜2026-12-17
本檔是 Main 早報及 TAC 行事曆資料庫維護的唯一權威規則。使用者最新明確指示優先。舊 WR、Stage 文件、contracts、cutover 與舊 Prompt 均已作廢；只供 archive 追溯。規則衝突時依序採：使用者明確指示 → 本檔來源政策 → 編輯內容要求 → 格式要求。不得自行新增 Gate、檢核或資料來源。

## 1. 共通原則
- 先核實再呈現；不猜值、不捏造新聞、不以舊快照冒充當日資料。區分已核實、待核實、暫缺、工具讀取失敗及休市。
- 模型只負責讀取來源並回報事實、撰寫編輯文字；Run ID、日期綁定、時間戳、SHA、enum、receipt、狀態、連結及格式欄位由程式產生或正規化，不要求模型手填。
- 不得以單項缺漏阻止無依賴工作繼續。工具讀取失敗不等於來源無資料；沒有歷史列不等於休市。
- 上漲標紅、下跌標綠。繁體中文；專業術語首次出現須簡要解釋。固定欄位、母版元件及互動不得擅自刪除或重排。

## 2. 行事曆資料庫維護
- 唯一資料庫 `data/calendar/weeks/YYYY-Www.json`；週二至週六台灣時間 04:35 的既有更新任務是唯一 writer。Stage 3 唯讀，不得建立平行庫、改路徑或回寫週 JSON。
- 更新經濟、財報及當週聯準會官員公開行程（演講、聽證、公開活動、媒體訪談）。保留 event ID、日期／時區、國家／公司、狀態、來源與可得數值。
- 從寬認定：事件身分、日期／期間、數值可辨識即先保存。更新時間、analyst_count、basis、currency、unit、period_end、raw response、hash、archive、PIT 等非核心欄位缺漏，填 null／待核實並說明，不得阻擋其他可用事件。
- EPS、Revenue 分別依 Yahoo Finance Average Estimate → Investing.com → LSEG I/B/E/S → FactSet Estimates 取第一個可辨識公司、期間、指標、數值的平均預期。公告前截點未證實標「PIT 未核實」；Beat／Miss／Inline 僅在期間、幣別、單位、口徑相容時判定。
- 僅 JSON 無法解析、核心事件身分／日期錯誤、事件集合無法辨識或寫入會破壞資料時，才阻擋該週。coverage 不完整、選填欄位缺漏、actual 未公布、PIT 未核實、來源不可讀均逐項註記並繼續。寫入後只核對 JSON、ID 唯一性、週別日期及基本 schema。

## 3. Stage 2｜44 項行情與 FedWatch
- 固定 44 項：全球市場 17（含 SOX）、S&P 500 產業 ETF 11、公債殖利率 3、外匯 6、能源／貴金屬 4、風險 3（VIX、MOVE、CNN Fear & Greed）；FedWatch 獨立計算。不得增刪、重複。
- 可辨識商品、日期、數值的使用者截圖優先；已有欄位直接採用、不重抓不覆蓋，缺欄才補讀，截圖不得冒稱瀏覽器直讀。其餘直接讀核准 Investing.com Historical Data 實際日期列；不得以搜尋摘要、第三方 API、未核准來源取代或繞過 Cloudflare／登入。最多同讀 4 頁；合格值即鎖定，只重讀未解決項、每項最多 5 次；除原辨識錯或來源正式更正外不得覆寫。
- SOX：Investing.com HK（https://hk.investing.com/indices/phlx-semiconductor-historical-data）主來源，Yahoo ^SOX 僅備援／交叉核對。VIX：Investing.com HK（https://hk.investing.com/indices/volatility-s-p-500）主來源，Cboe 官方交叉核對、Yahoo ^VIX 備援。Nikkei 225 僅用固定頁（https://www.investing.com/indices/japan-ni225-historical-data）。11 大 ETF 僅列當日漲跌幅並排序；44 項 URL／selector 依核准母版及 Manifest。
- MOVE 截圖優先，其次 Investing.com MOVE Historical Data；主頁不可讀或無目標日期列時可直接用 TradingView ICE:MOVE（https://www.tradingview.com/symbols/ICE-MOVE/），不必五次重讀。須標實際來源、NON_SESSION；程式擷取時間須在 target_date 美股收盤後，不得以盤中值作收盤；SIFMA 全天休市不得用舊值。CNN Fear & Greed 順序：CNN Business 官方當前分數／Last updated → CNN graphdata → FGScore CNN Provider Index → Financial Context CNN Tracker；Previous close 不得冒充當前分數，不採第三方估算。
- FedWatch 主來源 Investing.com Fed Rate Monitor（https://www.investing.com/central-banks/fed-rate-monitor）；記錄台灣時間、會議、現行區間、各目標區間機率。現行區間以最近 FOMC 聲明核對；同區間 hold、高／低一碼 hike／cut，機率合計 100%。CME 僅作方法／交叉核對，不得把 Investing.com 數據稱為 CME 官方數據。
- FedWatch 獨立以 `fedwatch_min` 回報會議、區間、機率、來源更新時間及引用行；若來源無資料或無法讀取，只填 `reason` 說明原因，不得推估機率。status、來源綁定、Run 日期、擷取時間、SHA 由程式生成。
- 各項依自身市場日曆取最近完成時段，target_date 可異於 trading_date；核對標的、日期／時區、口徑、單位。CFD 僅在正常交易日且 Manifest 指定時作平台參考，不等於現貨；官方休市標休市。美股休市仍出刊，美股／美債分判；舊值及 repo collector／fragment／快照不得作正式報價。
- 既有 `stage2_market_fixture_bootstrap.py`／`run_stage2.py` 產生 `task-stage2.json`，含 report_date、target_trading_date、44 項 id／名稱／指定 URL／核准備援。模型 JSON 根層只輸出 `observations_min`、`fedwatch_min`；report_date、target_trading_date、Run 綁定由程式依 task/context 生成。每項模型只回報六欄：`id`、`close`、`change_pct`、`row_date`、`row_text`、`source_url`；程式生成 `captured_at`，最終每項七欄。模型不得填 group/name、enum、quote_basis、market_session_status、SHA、receipt、Run 綁定或其他時間戳。
- 日期錯誤、價格缺失／非數值、來源不在白名單只退該項；格式由程式正規化，一次列全退件。退件寫回 task-stage2；每次喚醒最多自修 3 輪。台灣時間 06:45 到期仍缺項標「待確認」照常交付，備援逐項註記，不用 PARTIAL 阻擋整份。MOVE 備援須保留盤後事實驗證；enum 差異由程式正規化，不得整批退件。
- 44 項名稱／代碼連結依核准母版既有 URL；CNN Fear & Greed 固定連結 CNN 官方頁並同頁開啟。其餘行情連結沿用母版，不得改網址或編造。

## 4. Stage 3｜行事曆與財報
- 唯讀 report_date 所屬週 JSON；週一另讀前週回顧。財報三分頁固定「今日公布、即將公布、已公布」，依台北報告日及 05:25 截點分類，不直接採 UTC／網站日期。
- 已公布經濟事件列 actual、consensus、previous 及解讀；財報列實際 EPS／Revenue、各自共識、口徑、Beat／Miss／Inline 與公布後股價反應。卡片不得空白；缺值標待核實，不捏造；EPS／Revenue 分別選源。
- 05:25 後發現的修正只記當次 Run／審核版，交下一次 04:35 writer 更新週 JSON；Stage 3 不回寫。

## 5. Stage 4｜新聞與市場分析
- 研究包為 ≤50 KB digest，只含凍結行情摘要、行事曆、財報清單、Fed 官員公開行程（含媒體訪談）、候選新聞（id／標題／來源／日期／連結）；不得封裝原始觀察、完整 Manifest、稽核或收據。
- 模型只輸出 editorial-min：summary、quick_read 五句、key_points 五卡（event／inference／response）、news_selection（focus_news 5 IDs、headlines 10 IDs）、earnings_judgment（財報 ID／判讀）。Schema 根層與巢狀物件均 additionalProperties=false；舊欄位一律退件。Run 綁定、SHA、時間戳、標題、日期、URL、點數標籤與版面欄位由程式組裝。
- summary ≤400 字，明講昨日主因，先定性盤勢再給基調與條件式應對，不贅述漲跌幅；quick_read 恰五句；五大點分卡說明事件、推論、應對。
- 新聞優先鉅亨網、Investing.com；重大國際事件可採 Reuters／AP。焦點 5 則、頭條 10 則，同事件跨區去重；只可選 digest 候選 ID，不得自填連結。
- 財報依台北報告日及 05:25 截點分「今日公布／即將公布／已公布」；已公布卡不得空白，實際值未核實或截點邊緣標「實際值待確認」。EPS／Revenue 分開判讀，不相容口徑不得判 Beat／Miss／Inline。
- 政治掃描涵蓋美國、美中、中東／俄烏／台海／朝鮮半島、關稅制裁、主要經濟體及能源；區分已生效、宣布未實施、表態、預期與未核實。FedWatch 先核對最近 FOMC 聲明現行區間，再判定 hold／hike／cut；總結與策略須一致。
- 格式先正規化；事實錯誤只退該項；所有 schema／事實錯誤同輪列全寫回 task-stage4，最多三輪自修，不要求人工 amend。

## 6. Stage 5–6｜Builder、審核版與發布
- 只使用 Main 唯一 Builder 與核准雙母版；保留 sparkline、漲跌邊框、桌面／手機版、Light／Dark（若母版實際支援）、五句速讀、互動、週一上週區塊及原有版面。週一版型與美股休市是不同條件，不得混為一談。
- 「盈餘健康度」維持隱藏，但保留原 DOM 槽位，不得刪除。用詞統一為「多空分水嶺」，不得使用舊詞「樞紐」。
- 審核版與正式發布分離。Stage 6 只交付審核版，不得自動更新正式首頁。正式發布必須取得使用者對明確 report_date／Preview 版本的獨立核准；未核准不得部署正式首頁或封存正式版。
- 所有必要驗收如實標示；未實際測試不得宣稱通過。不得為了驗收新增重複 Gate。

## 7. 交付與保護
- Run／任務資料須保持同一報告日與 Run 身分；每項嘗試 append-only 保留錯誤碼與原因。模型格式錯誤先正規化，事實錯誤只退該項並列出全部錯誤；最多 3 輪自我修復。到期缺項標待核實，仍交付可用成果。
- 最終交付結果只用 DELIVERED、DELIVERED_WITH_NOTES、FAILED；PARTIAL 缺項以 notes 說明，不得把可交付審核版跳過。
- 任何正式首頁、排程、正式流程切換或移除 MUSE 備援，均須使用者另行明確核准。MUSE 分支唯讀；不得推送、合併、刪除或改寫。Box 不作為當前正式行情擷取工具；既有程式與測試未經證據確認不得刪除。


