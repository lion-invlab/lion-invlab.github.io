> 已作廢；唯一權威規則見 `production/WORK_RULE.md`。本檔僅供歷史追溯，不得作為執行規則。

---

# HANDOFF CONTRACT v1.2

Every handoff is scoped to one run_id and report_date and includes schema_version, stage, created_at with timezone, input_refs and SHA-256, output_refs and SHA-256, status_summary, unresolved_items and consumer_notes. ChatGPT workers publish only their own Run-scoped artifacts; the Main GitHub production workflow is the sole run-state writer and claims/advances stages after validating the exact producer artifact, upstream receipt and SHA.

## Canonical Run-scoped paths

- Stage 2 Observation: production/runs/<run_id>/market-history-web-observations.json
- Stage 2 screenshot sidecar: production/runs/<run_id>/market-screenshot-observations.json
- Stage 2 CNN observation: production/runs/<run_id>/cnn-fear-greed-observation.json
- Stage 4 editorial input: production/runs/<run_id>/stage4-editorial-content.json
- Stage receipts and other intermediate outputs remain under production/runs/<run_id>/.

Date-global files in production/input/ are not valid production handoff sources. A same-date file from another Run must never be attached, merged, or used as fallback.

## Stage handoffs

1. Stage 1 passes report_date, production_date, trading_date, selected mother template and exact SHA, Manifest SHA, pinned Main commit, calendar commit/weekly JSON SHAs, complete governance blob SHA map, blank-first fixture, run-state initialized with Stage 1 PASS / Stage 2 READY, and Stage 1 receipt SHA. Stage 1 is a dedicated lightweight GitHub job and exits immediately after remote readback; Stage 2/3 run only in a separate downstream job.
2. Stage 2 ChatGPT worker reads the exact Stage 1 Run handoff and full Stage 2 WR. It submits the 44-row Observation, independent FedWatch, per-field screenshot/browser provenance, source manifest inputs and WR attestation under the Run-scoped paths, then reads back and verifies the artifact SHA. The worker never writes run-state.json. The single GitHub production workflow runs accept_stage_submission.py, validates the complete handoff and changes Stage 2 READY → RUNNING → SUBMITTED with output_sha256 equal to the exact Observation bytes SHA.
3. GitHub Stage 2 validator checks the exact Run ID, dates, Stage 1 receipt/context/fixture SHA, Stage 2 WR SHA, schema, all 44 unique rows, FedWatch, screenshot sidecars, per-field evidence and freshness. It writes the frozen market snapshot and Stage 2 receipt, then changes Stage 2 to PASS or PARTIAL. Only this validator may promote SUBMITTED to PASS/PARTIAL.
4. Stage 3 GitHub job requires Stage 2 PASS/PARTIAL, reads only the Stage 1-pinned Main calendar JSON, projects calendar/earnings, writes the Stage 3 receipt and Stage 4 Research Bundle, then marks Stage 3 PASS. Calendar source JSON remains read-only.
5. Stage 4 ChatGPT worker reads the same Run's Stage 3 Research Bundle, its receipt and the full Stage 4 WR. It submits five/ten news items, three summary points, five ordered analysis layers, six-domain political scan, evidence and concrete strategy as Run-scoped editorial content, including the exact Stage 3 receipt SHA, then reads back and verifies the artifact SHA. The worker never writes run-state.json. The same GitHub workflow runs accept_stage_submission.py, validates the complete Run/Stage 3/Research Bundle/WR binding and changes Stage 4 READY → RUNNING → SUBMITTED.
6. GitHub Stage 4 validator verifies exact Run/date, frozen market snapshot SHA, Research Bundle SHA, Stage 4 WR attestation, schema and editorial content requirements. It writes Stage 4 receipt and promotes Stage 4 to PASS. Only then may Stage 5 start.
7. Stage 5 passes exact mother/Builder provenance, Stage 2–4 receipts, four QA categories and review HTML/QA sidecar/render manifest. It records PASS or PARTIAL. PARTIAL must skip Stage 6.
8. Stage 6 accepts only Stage 5 PASS, writes exactly the three dated Preview files, verifies remote bytes and Git blob SHAs, correlates Pages deployment to the exact payload commit, opens the public URL and writes delivery receipt. It never changes index.html or formal history.

## Submission events and worker behavior

- Stage 2 Observation uses the already-running capture job polling the Run-scoped bundle. Once the artifact is present, the same job validates it and writes Stage 2 SUBMITTED state; it does not depend on a push-triggered workflow.
- Stage 4 submission marker: [tac-stage4-submit:<run_id>] is an optional audit label in the editorial JSON commit message, not a trigger. The already-running build-and-deliver job polls for the Run-scoped file, validates it, and writes Stage 4 SUBMITTED state plus matching output SHA.
- A marker is an audit label only; it does not wake a workflow. The authoritative condition is the exact Run state and submitted artifact SHA; the already-running job polls that state.
- No Stage handoff depends on a GitHub connector push triggering another workflow; that behavior is not established and must not be assumed. ChatGPT workers write only their own Run-scoped artifacts; the GitHub production workflow is the sole writer of run-state.json and serializes Stage 2/4 acceptance and Stage 3/5/6 transitions. Stage 4–6 is the second job in the same scheduled / recover workflow run. Stage 6 uses explicit Pages workflow_dispatch; Chart 3 uses workflow_run after the production workflow completes.
- A worker that finds its prerequisite absent records or returns DEFERRED and exits without creating a Run, changing another Run, disabling itself, or treating the absence as a market-data failure.
- On receive, validate run_id, report_date, schema, state_version, receipt SHA and required fields. Never use a same-named artifact from a different Run.
- A corrected Stage 4 editorial artifact may be submitted to the same Run after Stage 4 PASS if Stage 5 has not started. The Main workflow archives the previous Stage 4 receipt and accepted artifact SHA under the Run's `stage4-revisions/`, records the revision in run-state, re-accepts the new SHA, reruns Stage 4, then continues Stage 5–6. Do not rerun Stage 1–3, recapture market data, or recreate the Run for an editorial-only correction.
- This amendment path does not permit edits to frozen Stage 2 market snapshots, Stage 3 calendar inputs, governance pins, or published homepage content. If Stage 5/6 has already advanced beyond READY, stop and use a separately authorized downstream recovery that preserves prior receipts.
- Downstream consumers cannot promote PENDING/MISSING/TOOL_READ_FAILURE/SOURCE_NO_DATA to VERIFIED. Preserve uncertainty.
- No stage may mutate or re-fetch locked market quotes. Stage 3 reads calendar DB only. Stage 4 does not rebuild calendar/earnings or re-fetch 44 quotes. Chart 3 remains a non-blocking downstream consumer of the Stage 2 S&P 500 increment.
