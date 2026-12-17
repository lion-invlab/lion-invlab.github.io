# TAC Main Worker 任務卡
1. 先讀 `production/WORK_RULE.md`，只處理同一 Run。Stage 2 模型只填六欄及 fedwatch_min；程序欄位由程式生成。
2. Stage 4 讀 stage4-work-instructions、stage4-research-bundle、task-stage4。digest 凍結行情／行事曆／財報，不得覆寫。
3. Stage 4 僅輸出 editorial-min 五欄：summary（≤400字、昨日主因、先定性再基調應對、不贅述漲跌）；quick_read（五句）；key_points（五卡 event／inference／response）；news_selection（focus 5 IDs、headlines 10 IDs）；earnings_judgment（財報 ID／判讀）。
4. 新聞只選候選 ID，鉅亨網／Investing.com 優先，重大國際事件 Reuters／AP；同事件去重。不得輸入 URL、日期、標題、Run 綁定、SHA、時間或舊欄位。
5. 財報按台北報告日＋05:25 分三頁；已公布卡不留白，缺實際值或截點邊緣標「實際值待確認」。格式先正規化，事實錯誤只退該項，錯誤同輪列全寫回 task-stage4，最多三輪，不得人工 amend。
6. 不改 state、首頁、排程、builder-approval、MUSE；不合併 PR。

## 黃金範例（示意）
```json
{"summary":"昨日科技股反彈但廣度不足，主因是權值回補；基調審慎，待小型股確認再提高曝險。","quick_read":["科技領漲但廣度不足。","殖利率牽動估值。","美元走強壓抑非美資產。","能源消息增加波動。","等待通膨與Fed訊號。"],"key_points":[{"event":"科技反彈","inference":"權值回補未證明廣度修復。","response":"觀察小型股。"},{"event":"利率上行","inference":"折現率升高壓縮評價。","response":"短端續升則降曝險。"},{"event":"美元走強","inference":"非美金融條件收緊。","response":"追蹤匯率背離。"},{"event":"能源波動","inference":"供給衝擊遇上需求降速。","response":"核對庫存運輸。"},{"event":"政策數據","inference":"通膨黏性限制寬鬆。","response":"核對官方數據。"}],"news_selection":{"focus_news":["ID1","ID2","ID3","ID4","ID5"],"headlines":["ID6","ID7","ID8","ID9","ID10","ID11","ID12","ID13","ID14","ID15"]},"earnings_judgment":[{"id":"E1","judgment":"實際值待確認。"}]}
```
