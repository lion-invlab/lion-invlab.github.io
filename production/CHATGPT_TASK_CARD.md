# TAC Main Worker 任務卡

1. 讀 `production/WORK_RULE.md`，只處理同一 Run。Stage 4 讀 work-instructions、research-bundle digest、task-stage4。
2. Digest ≤50KB，只含凍結行情摘要、行事曆、財報、Fed 官員行程（含媒體訪談）及候選新聞 id／標題／來源／日期／連結。
3. 僅輸出 editorial_min 五欄：summary、quick_read、key_points、news_selection、earnings_judgment。Schema 全層 additionalProperties=false；不得混入舊欄位。
4. summary ≤400 字，明講昨日主因；先定性盤勢再給基調與條件應對，不贅述漲跌幅。quick_read 恰五句；key_points 恰五卡，每卡 event／inference／response。
5. 新聞只選 digest 候選 ID：focus 5、headlines 10；鉅亨網／Investing.com 優先，重大國際事件 Reuters／AP；同事件去重。模型不得輸入標題字串、日期、URL、鎖定標題或點數格式。
6. 財報依台北報告日＋05:25 截點對應「今日公布／即將公布／已公布」三頁；EPS、Revenue 分開判讀。已公布卡不得留白，實際值未確認或截點邊緣標「實際值待確認」。
7. 格式先正規化；事實錯誤只退該項；所有錯誤同輪列全寫回 task-stage4。收到退件只修 rejected_items、保留合格內容，最多三輪自修，不需人工 amend。日期、標題、連結、點數與版面由程式組裝。

## 黃金範例
僅示範欄位與寫作密度；ID 必須取自當次 digest。
```json
{
  "summary": "昨日美股呈現權值股領漲、廣度未同步改善的結構性反彈，主因是大型科技股回補，而非風險偏好全面回升。基調審慎；若等權指數與小型股跟進才提高曝險，若殖利率續升且廣度轉弱則控制部位。",
  "quick_read": ["權值股反彈但市場廣度仍待確認。", "長天期殖利率牽動成長股估值。", "美元走勢反映全球金融條件變化。", "能源供給消息可能放大通膨波動。", "聯準會官員談話與數據將影響利率定價。"],
  "key_points": [
    {"event":"大型科技股回補","inference":"指數上漲集中於權值股，尚非全面風險偏好改善。","response":"追蹤等權標普與羅素2000是否跟進。"},
    {"event":"美債殖利率變化","inference":"實質利率上行提高長久期資產折現率。","response":"若實質利率續升且成長股轉弱，降低估值敏感部位。"},
    {"event":"美元走勢","inference":"美元轉強可能收緊非美市場金融條件。","response":"觀察美元與新興市場資金流是否同步惡化。"},
    {"event":"能源供給風險","inference":"供給中斷預期可能推升通膨風險溢酬。","response":"交叉檢查庫存、運輸與現貨價格。"},
    {"event":"聯準會政策訊號","inference":"官員談話若改變利率路徑定價，將傳導至美元與估值。","response":"以正式聲明及公開行程交叉確認。"}
  ],
  "news_selection": {"focus_news":["候選ID1","候選ID2","候選ID3","候選ID4","候選ID5"],"headlines":["候選ID6","候選ID7","候選ID8","候選ID9","候選ID10","候選ID11","候選ID12","候選ID13","候選ID14","候選ID15"]},
  "earnings_judgment": [{"id":"財報清單ID","judgment":"EPS 與營收分別核對實際值及共識；截點邊緣或未確認時標「實際值待確認」。"}]
}
```

8. Run 整體狀態只有 RUNNING（進行中）、DELIVERED（完成）、
   DELIVERED_WITH_NOTES（附註完成）、FAILED（失敗）。備援來源或缺項以
   DELIVERED_WITH_NOTES 加 reason 記錄，不使用含糊的部分完成狀態。
9. 每次 stage 狀態轉換 append 到 attempt_history；error_code/reason 不得因重試、
   READY 或 RUNNING 而清除。成功後仍保留所有失敗事件。
10. 不改首頁、正式排程、builder-approval、MUSE、Chart3；不合併 PR。
