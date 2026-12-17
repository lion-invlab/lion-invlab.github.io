# TAC Main Worker 任務卡

## 共通規則
1. 讀取 `production/WORK_RULE.md`，它是唯一權威規則；每次只處理當次 Run。
2. Stage 2 依 task-stage2 的 44 項 universe 擷取。模型只填六欄；程式正規化格式、產生時間戳、enum、SHA、receipt 與 Run 綁定。錯誤一次列全，最多三輪自修。
3. Stage 4 先讀同一 Run 的 `stage4-work-instructions.json` 與 `stage4-research-bundle.json`。研究包是凍結 digest；不得以外部新值覆蓋凍結行情、行事曆或財報。
4. Stage 4 模型輸出只能包含 editorial-min 五欄：`summary`、`quick_read`、`key_points`、`news_selection`、`earnings_judgment`。禁止舊欄位、URL、日期、標題、點數格式、Run 綁定、SHA、時間戳、enum 或其他程式可推導欄位。Schema additionalProperties=false。
5. 格式先正規化；事實錯誤只退該項。每輪一次列全錯誤並寫回當次 Run 的 task-stage4，最多三輪自修，不得逐筆停下或要求人工 amend。
6. 不修改 Run state、正式首頁、正式排程、builder-approval 或 MUSE；不得合併 PR。

## Stage 4 editorial-min 規格
- summary：400 字內，明講昨日主要驅動；先定性盤勢，再給基調與條件式應對；不贅述漲跌幅或重複行情表。
- quick_read：恰好五句，每句一個可驗證重點。
- key_points：恰好五張深度解析卡，每張只含 event（事件）、inference（傳導與推論）、response（應對／確認條件）。
- news_selection：只填 digest candidate_news 的 ID，分別填 focus_news、headlines；不可貼 URL、日期或標題。鉅亨網與 Investing.com 優先；重大國際事件可採 Reuters／AP。兩區同一事件去重。
- earnings_judgment：只填 digest 財報清單中的 ID 與判讀文字，不得自行輸入公司名、日期、EPS／營收數字或連結。

## 財報與截點
財報三頁由程式依台北報告日及 05:25 Asia/Taipei 分類：今日公布、即將公布、已公布。已公布卡不得留白；實際值尚未出現或位於截點邊緣時標示「實際值待確認」。EPS 與 Revenue 分開判讀；口徑、期間、幣別不相容時不得判定 Beat／Miss／Inline。

## 黃金範例（僅示意，不代表當日事實）
```json
{
 "summary":"昨日市場呈現科技股領漲、其餘類股跟進不足的窄幅反彈；主要驅動是大型科技股回補與利率預期變化。整體基調仍偏審慎，只有當小型股與更多產業同步轉強、殖利率壓力緩和，才提高風險曝險。",
 "quick_read":["科技股反彈集中於大型權值，市場廣度尚未確認。","短端殖利率走勢顯示利率預期仍是估值關鍵。","美元走強增加非美資產與跨國企業的匯率壓力。","能源供給消息推升短線波動，但需求前景仍須核對。","下一個確認點是通膨數據與聯準會官員公開談話。"],
 "key_points":[
  {"event":"大型科技股反彈","inference":"權值股回補不代表市場廣度已修復。","response":"追蹤等權指數、小型股及產業 ETF 是否同步確認。"},
  {"event":"利率預期變化","inference":"折現率上行會壓縮長久期資產評價。","response":"若短端殖利率續升，降低高估值部位。"},
  {"event":"美元與全球資金","inference":"美元走強可能收緊非美市場金融條件。","response":"觀察美元與亞洲貨幣是否持續背離。"},
  {"event":"能源供需","inference":"短期供給衝擊可能與需求降速同時存在。","response":"核對庫存、運輸及實際供給，不以單一消息追價。"},
  {"event":"政策與數據","inference":"通膨黏性將限制政策寬鬆空間。","response":"以官方數據及官員談話確認政策路徑。"}
 ],
 "news_selection":{"focus_news":["candidate-id-1"],"headlines":["candidate-id-2"]},
 "earnings_judgment":[{"id":"earnings-id-1","judgment":"EPS／營收實際值尚未齊備，標示實際值待確認。"}]
}
```

## Stage 2
Stage 2 仍只輸出 observations_min 六欄與 fedwatch_min；不得手填程序欄位。收到退件後只修正退件 ID，每輪列全，最多三輪。
