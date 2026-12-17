> 已作廢；唯一權威規則見 `production/WORK_RULE.md`。本檔僅供歷史追溯，不得作為執行規則。

---

# Stage 6｜main/preview 審核版交付與驗證
版本：Main E2E v1.2（2026-11-28）

## 開工前讀取 Stage 6 WR
- 開始交付前完整讀取本文件。
- Stage 6 接收 Stage 5 REVIEW_READY 或 PARTIAL 的 HTML 與 QA sidecar；PARTIAL 審核版仍須交付，且必須保留 PARTIAL 標記。
- 本階段 WR 依同一 Run 的 Stage 1 governance snapshot 綁定；缺檔、空檔或版本不符時停止交付。
- 不要求 Stage 1–4 提交 WR SHA 或 worker attestation。
 
Stage 6 完整讀取本文件後，才可建立 worktree、寫入 preview 或啟動 Pages 驗證。

## 輸入
Stage 5 REVIEW_READY 或 PARTIAL HTML bytes、HTML SHA-256、Git blob SHA、QA sidecar、Builder／母版 provenance。PARTIAL 代表資料或內容仍有明確待修項目，但仍須建立 Main Preview 三檔、啟動 Pages 並驗證公開網址；不得將 PARTIAL 改標 REVIEW_READY。

## 執行
1. 從 main 最新 HEAD 建立獨立 worktree；Main 一般 Run 只寫 `preview/main/YYYY-MM-DD-review.html`、`.qa.json`、`.delivery.json`，與 Simulation 的 `preview/` 根層輸出完全隔離。若 Run context 含 `supersedes_run_id`（使用者明確核准的同日期 rerun），必須取該 Run ID 最後的數字 workflow_run_id 作唯一後綴，寫入 `preview/main/YYYY-MM-DD-rerun-WORKFLOW_RUN_ID-review.html`、`.qa.json`、`.delivery.json`；每個 rerun 都有獨立命名空間，不得覆蓋原已核准 Preview 或任何先前 rerun Preview，確保首頁發布鎖可核對原版。
2. HTML 原始 bytes 不得重組或改寫。QA sidecar 作交付副本，保留建置來源 branch／Run／attempt，新增 delivery_branch=main、main report path、delivery commit 等欄位。
3. Delivery receipt 記錄 report_date、來源分支／路徑、三個 main 目標路徑、HTML／QA SHA-256 與 Git blob SHA、workflow_run_id／attempt、trigger commit、Builder SHA，以及首頁／calendar／母版／Manifest 未修改聲明。
4. 寫入前後檢查 staged／committed path set 僅三檔；禁止 force-push。遇 main HEAD 競爭可安全 rebase 後重驗白名單與 SHA；衝突或權限拒絕停止。
5. 從遠端 main 重新讀取三檔，核對 bytes、blob SHA、HTML SHA-256、QA provenance、Run／attempt／trigger commit。
6. 明確 dispatch 既有 `.github/workflows/pages.yml`；等待該 main commit 對應 Pages Run success，再開啟公開 preview URL 核對報告日期與內容。未完成部署或 URL 驗證時標 MAIN_PREVIEW_DEPLOY_PENDING／UNVERIFIED，不得稱已交付。
7. Stage 6 審核版交付不更新 `index.html`、正式母版、Manifest、calendar JSON 或正式 history。只有使用者另行明確核准指定日期／版本後，才由正式發布子流程更新首頁及封存歷史。

## 輸出
main/preview 三檔、遠端回讀 SHA、Pages workflow run、公開 URL 驗證證據、delivery receipt。


## Main Run state contract v1.2
- Stage 6 必須確認同一 Run 的 Stage 5=PASS 或 PARTIAL，QA receipt 分別為 REVIEW_READY 或 PARTIAL，且 Stage 6=READY。Stage 5 PARTIAL 時仍須建立 Preview 三檔並啟動 Pages；不得把 QA／Run 的 PARTIAL 狀態升級。
- Stage 6 Runner 以 compare-and-swap 將 Stage 6 改為 RUNNING；只有在三檔 Preview bytes／Git blob SHA、Pages deployment 對應 commit 及公開 URL 全部核實後，才寫入 stage6-delivery-receipt.json 並將 Stage 6 改為 PASS。
- Stage 6 PASS 且 Stage 5／Stage 2 均 PASS 時，Run overall_status=AWAITING_APPROVAL；若 Stage 5 或 Stage 2 為 PARTIAL，Run overall_status 維持 PARTIAL。不得自動改為 PUBLISHED。Stage 6 完成後，必須把 Stage 4–6 receipts、delivery receipt 及最終 run-state.json 提交回同一 Run 目錄，確保遠端可讀。
- Retry／Resume 必須沿用原 run_id 並從最後有效 PASS stage 接續；不得覆寫已完成 Stage receipt 或既有 Preview。只有明確核准 rerun 才可建立新 Run 與獨立 rerun Preview 路徑。
