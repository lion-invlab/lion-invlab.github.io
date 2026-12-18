# WORK_RULE 規則移轉對照表

本表是追溯索引，不是第二份工作規則；執行時只讀 `production/WORK_RULE.md`。舊檔已封存，標示作廢。

| 舊來源 | 仍有效內容 → 新位置 | 不再沿用／刪除的內容與理由 |
|---|---|---|
| `TAC_WORK_RULES.md` A1／行事曆更新政策 | 唯一 writer、04:35、週 JSON 唯一路徑、Stage 3 唯讀、從寬更新、EPS／Revenue 分開選源 → §2、§4 | 舊「單一 ChatGPT 手工早報」及禁止 Main Runner／Workflow 的條文，與 Main Pipeline 不符；PIT／raw archive／hash 作為一般共識更新 Gate，已由從寬政策取代。 |
| `TAC_WORK_RULES.md` D／D2／D3 | 44 項組成、商品身分與交易日、主來源／備援、CNN 順序、FedWatch、休市判定、連結 → §3 | 不沿用停用 collector 作為正式報價源；不以搜尋摘要代替原始頁；不因可選 metadata 缺漏阻擋。 |
| `TAC_WORK_RULES.md` E／新聞 | 原始發布時間、時區、原文連結、5 則焦點＋10 則熱門、避免重複 → §5 | 不以行情數字或儀表板冒充新聞；不為湊數杜撰。 |
| `TAC_WORK_RULES.md` F／財報 | 台北報告日、05:25 截點、今日公布／即將公布／已公布三分頁、EPS／Revenue、已公布卡及股價反應 → §4 | 不以來源網站日期或 UTC 日期直接決定台北分頁；不允許已公布卡空白。 |
| `TAC_WORK_RULES.md` G／總結 | 400 字內、昨日主因、先定性再給基調、避免重複行情 → §5 | 移除資料作業清單與逐項報價堆疊。 |
| `production/MASTER_WR.md` §2–§4 | Run 日期錨點、六階段責任、44 項行情及截圖優先 → §1、§3、§7 | 移除舊版相互衝突的啟動時間／多份規則引用；不再要求模型手填 SHA、receipt、enum。 |
| `production/MASTER_WR.md` §5–§6 | 行事曆財報、新聞、FedWatch、五層分析 → §2、§4、§5 | 移除重複的跨階段 SHA handoff Gate；必要識別及 hash 由程式生成。 |
| `production/MASTER_WR.md` §7–§8 | 唯一 Builder、審核版與正式發布分離、使用者核准 → §6、§7 | 不把 Builder approval、Stage PASS 或審核版交付誤當正式發布授權。 |
| `STAGE_1_CONTEXT.md` | Run 日期、母版與版本識別 → §1、§7 | 移除重複 WR SHA／跨 Stage attestation 要求。 |
| `STAGE_2_MARKET.md`、`SOURCE_POLICY.md` | 截圖優先、Investing.com Historical Data、MOVE TradingView 例外、CNN 與 FedWatch 順序、44 項完整性 → §3 | 移除 Box 作為當前正式擷取工具；不刪除 Box 舊程式／測試，待獨立證據審查。 |
| `STAGE_3_CALENDAR.md`、`DATA_SCHEMA.md` | 唯讀投影、EPS／Revenue 分開選源、已公布值呈現 → §2、§4 | 移除重複資料 schema 文字及可選欄位阻擋條件；機器欄位以實際 schema 為準。 |
| `STAGE_4_NEWS_ANALYSIS.md` | 5＋10 新聞、FedWatch 判讀、總結、五層解析、政治掃描、盤面觀察 → §5 | 移除與 §3 重複的資料／SHA 欄位要求；連結日期等由程式填入。 |
| `STAGE_5_RENDER_QA.md`、`MOTHER_TEMPLATE_QA.md` | 唯一 Builder、母版完整性、互動及視覺 QA、五句速讀、盈餘健康度隱藏槽位 → §6 | 詳細技術檢查保留於測試程式，不再以第二份長規則供模型引用；重複 Gate 刪除。 |
| `STAGE_6_DELIVERY.md`、`PUBLISH_CONTRACT.md` | Preview 交付與正式發布分離、正式發布需使用者核准 → §6、§7 | 移除將審核版交付或 Pages 成功等同正式發布的說法。 |
| `HANDOFF_CONTRACT.md`、`RUN_CONTRACT.md`、`STATUS_ENUM.json` | 同一 Run、錯誤保留、缺項可繼續、終態語意 → §7 | 舊 PARTIAL→SKIPPED 與「PARTIAL 不交付」衝突已刪；最終交付採 DELIVERED／DELIVERED_WITH_NOTES／FAILED。 |
| `HTML_BUILDER_CONTRACT.md`、`QA_CONTRACT.md` | Builder 只更新核准槽位、必要 QA 不得虛報 → §6、§7 | 移除重複或無助品質的額外 Gate；程式實際契約以程式與測試為準。 |
| `CHATGPT_AUTOMATION_PROMPT_MAIN_v1.3.md`、`CHATGPT_AUTOMATION_CUTOVER.md`、`STAGE2_README.md`、`STAGE4_README.md` | 只保留「讀唯一規則、讀當日任務卡、輸出最小 JSON、最多 3 輪自修」→ 新任務卡 | 舊 prompt 的規則重述、SHA 手填及衝突欄位要求作廢；其引用的 `production/input/report-content.schema.json` 在 Main 不存在，故移除該引用，不假造 schema。實際存在的 Stage 2 schemas 仍按用途使用。 |
| `PHASE0_INVENTORY.md`、重建稽核／計畫及 SIM baseline | 僅供歷史追溯，不作執行規則 | 歷史盤點、舊計畫與技術基準不再作為現行規則；未經引用掃描不得刪除。 |
| 舊 Prompt／Stage 文件中的手填 SHA、八組跨階段 SHA gate、PARTIAL→SKIPPED、缺失 schema 引用及過時排程／檔名 | 不再要求模型手填；必要 SHA／狀態由程式生成，缺項以 DELIVERED_WITH_NOTES 表示 → §1、§7 | 手填 SHA 與重複交接 Gate 增加模型負擔且與程式產生證據衝突；PARTIAL→SKIPPED 會錯誤跳過可交付審核版；不存在的 schema 不能作為驗收依據；過時排程／檔名改以現行 schedule.json 與實際路徑為準。 |

## 明確保留的專案要求
- 44 項來源政策與截圖優先、SOX／VIX／Nikkei 固定頁、11 ETF 僅顯示漲跌幅、逐列交易日、首輪鎖定及最多 5 次讀取、MOVE TradingView 備援、CNN 優先序、FedWatch 主來源：§3。
- 新聞來源、原始發布時間及去重：§5。
- 400 字總結、昨日主因、先定性後基調、五句速讀及五層解析：§5。
- 財報三分頁、台北報告日及 05:25 截點、已公布卡不留白：§4。
- Fed 官員行程含媒體訪談：§2。
- 美股休市照常出刊並標示休市；CFD 不推翻官方休市；Monday 版型與休市分開判斷：§3、§6。
- 44 項及 CNN 官方連結：§3。
- 「多空分水嶺」、盈餘健康度隱藏但保留 DOM 槽位、正式發布須使用者核准：§6。

## Builder 階段待定的視覺矩陣前置查證

已檢查 Main 的 `production/templates/monday-mother-template.html` 與 `weekday-mother-template.html`：兩份母版均有手機版 media queries，但未找到 `data-theme`、`theme-dark`、`dark-mode`、`prefers-color-scheme` 或 `data-bs-theme` 深色主題選擇器。故目前不能宣稱手機深色主題存在；Builder 階段定版矩陣時，只有在確認實際深色主題實作後才納入該維度。Monday 週一版型與美股休市仍是兩個獨立條件。

## Box 停用證據與刪除決策

本次掃描仍在 `production/runner/validate_chatgpt_web_observations.py`、`production/runner/tests/test_box_44_integration.py`、`production/runner/tests/test_box_browser_evidence.py` 找到 Box 實作／測試引用。因此目前沒有「Box 已停用且無程式／workflow 引用」的充分證據；兩個 Box 測試與相關程式全部保留，未刪除。待另行證明正式 workflow 無呼叫且程式無依賴後再評估刪除。

- 過時排程、舊 prompt 檔名及已不存在的 schema 引用均移除；正式排程仍以既有 `production/config/schedule.json` 為準，本階段未修改排程：§1、§2。
