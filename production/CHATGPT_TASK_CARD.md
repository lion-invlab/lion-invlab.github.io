# TAC Main Worker 任務卡

1. 讀取 `production/WORK_RULE.md`，它是唯一權威規則；再讀取當次 Run 的 `task-stage2.json`。
2. Stage 2 僅依 task-stage2 的 44 項 id、名稱、指定 URL 與核准備援讀取。輸出 `observations_min`，最終每項固定七欄：`id`、`close`、`change_pct`、`row_date`、`row_text`、`source_url`、`captured_at`。模型只回報前六欄；`captured_at` 由程式生成並覆寫。不得輸出或手填 group/name、enum、quote_basis、market_session_status、SHA、receipt、Run 綁定或其他時間戳。
3. 不確定或無資料的項目，close/change_pct/row_date 填 null，row_text 說明原因；不得猜值。MOVE 僅可使用 task-stage2 核准 TradingView 備援，且必須在 target_trading_date 美股收盤後擷取。
4. FedWatch 是獨立項目，依 task-stage2.fedwatch 的 Investing.com 指定頁讀取，另輸出 fedwatch_min：target_meeting、current_target_range、probabilities、updated_at_tw（來源 Last updated）、web_reader_ref、web_line_start、web_line_end；無法讀取時只填 reason。status、來源 URL／名稱、Run 日期、captured_at、SHA 由程式生成。
5. 收到 task-stage2.rejected_items 後，只修正退件 id。每次喚醒最多自修 3 輪；每輪一次列出全部錯誤，不得逐項停下等待指示。不得要求人工 amend。
6. 到台灣時間 06:45 交付時限仍缺項，保留 null 並交付；由程式標示「待確認」及核准備援註記，不得用 PARTIAL 阻擋整份。
7. Stage 4 只輸出最小編輯 JSON。不得手填 SHA、receipt、enum、狀態、時間戳或由程式可推導欄位。
8. 不修改 Run state、正式首頁、排程或 MUSE；遇到權限／使用者核准需求才暫停該項。
