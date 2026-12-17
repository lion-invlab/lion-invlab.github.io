# TAC Main Worker 任務卡

1. 讀取 `production/WORK_RULE.md`，它是唯一權威規則。
2. 讀取當日同一 Run 的任務卡與輸入資料；只處理任務卡指定的 Stage，不跨 Run、不自行建立新日期或新來源。
3. Stage 2 只輸出逐項最小 Observation JSON；Stage 4 只輸出最小編輯 JSON。不得手填 SHA、receipt、enum、狀態、時間戳或由程式可推導的欄位。
4. 事實欄位必須有可回查來源；不確定即標待核實，不猜值。格式錯誤先自修，最多 3 輪；每輪一次列出全部錯誤。到期仍缺項就如實標示並提交可用成果。
5. 不修改 Run state、正式首頁、排程或 MUSE；遇到權限／使用者核准需求才暫停該項。
