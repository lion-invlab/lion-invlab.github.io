# TAC Main Worker 任務卡

1. 先讀 `production/WORK_RULE.md`；每次只處理同一 Run。Stage 2 依 task-stage2 擷取 44 項，模型只填六欄與 fedwatch_min；程式處理綁定、時間戳、enum、SHA、receipt。
2. Stage 4 讀同一 Run 的 stage4-work-instructions.json、stage4-research-bundle.json、task-stage4.json。digest 已凍結；不得覆寫行情、行事曆、財報。
3. Stage 4 僅輸出五欄 editorial-min JSON：summary（≤400字，昨日主因、先定性再基調與條件應對、不贅述漲跌幅）；quick_read（恰五句）；key_points（恰五卡，各 event／inference／response）；news_selection（focus_news 5 IDs、headlines 10 IDs）；earnings_judgment（財報 ID／判讀）。
4. 新聞只選 digest candidate_news ID；鉅亨網、Investing.com 優先，重大國際事件 Reuters／AP；兩區同事件去重。不可輸入 URL、日期、標題或任何舊欄位。
5. 財報三頁由程式按台北報告日＋05:25 截點分類；已公布卡不留空白，實際值未核實或截點邊緣寫「實際值待確認」。EPS／Revenue 分開判讀。
6. 格式先正規化；事實錯誤只退該項；錯誤同輪列全寫回 task-stage4，最多三輪自修，不得人工 amend。程式組裝 Run 綁定、SHA、時間戳、標題、日期、連結、點數格式。
7. 不修改 run-state、首頁、正式排程、builder-approval、MUSE；不合併 PR。

## 黃金範例（僅示意）
```json
{"summary":"昨日科技股反彈但廣度不足，主因是權值回補；基調審慎，待小型股與殖利率同步確認再提高曝險。",
"quick_read":["科技領漲但廣度不足。","短端殖利率牽動估值。","美元走強壓抑非美資產。","能源供給消息增加波動。","等待通膨與Fed官員訊號。"],
"key_points":[
{"event":"科技反彈","inference":"權值回補未證明廣度修復。","response":"觀察小型股及等權指數。"},
{"event":"利率上行","inference":"折現率升高壓縮長久期評價。","response":"短端續升則降高估值曝險。"},
{"event":"美元走強","inference":"金融條件對非美市場收緊。","response":"追蹤美元與亞洲貨幣背離。"},
{"event":"能源波動","inference":"供給衝擊可能遇上需求降速。","response":"核對庫存與實際運輸。"},
{"event":"政策數據","inference":"通膨黏性限制寬鬆空間。","response":"以官方數據及談話確認。"}],
"news_selection":{"focus_news":["候選ID1","候選ID2","候選ID3","候選ID4","候選ID5"],"headlines":["候選ID6","候選ID7","候選ID8","候選ID9","候選ID10","候選ID11","候選ID12","候選ID13","候選ID14","候選ID15"]},
"earnings_judgment":[{"id":"財報ID","judgment":"實際值待確認；EPS與營收分開判讀。"}]}
```
