# Main production runner

This README is an implementation map, not an instruction source. The only operative rules are in `production/WORK_RULE.md`. The traceability map is `production/WORK_RULE_RULE_MAP.md`; the short ChatGPT task card is `production/CHATGPT_TASK_CARD.md`. Legacy paths contain one-line compatibility stubs only. `production/archive/` is historical and must not be loaded as current instructions.

## Workflow entrypoint

The Main workflow entrypoint is `.github/workflows/tac-production.yml`:

1. `validate`: deterministic tests, mother-template SHA/DOM checks and production module validation.
2. `capture`: creates a Run, captures the market snapshot, performs the S&P 500 Chart 3 handoff and projects calendar/earnings data (Stages 1–3).
3. `build`: accepts editorial JSON bound to the exact Run and snapshot, then runs Stage 4–6 and creates the date-scoped review preview.

There is no `run_daily_report.py` orchestrator. The GitHub Actions workflow owns sequencing, permissions and commit boundaries. Capture stops at `AWAITING_EDITORIAL_INPUT`; a successful capture is not proof that editorial production or Stage 4–6 delivery has completed.

## Rule loading and provenance

- `production/runner/stage_wr_loader.py` maps all six Stage keys to `production/WORK_RULE.md`.
- New Stage 1 governance snapshots pin WORK_RULE, its traceability map and the task card. Legacy compatibility stubs remain in the inventory only where historical code/tests still refer to those paths.
- `production/config/governance-compatibility.json` and `production/runner/governance_compatibility.py` enforce exact-run compatibility. A historical Run without a WORK_RULE baseline fails closed; it is not silently upgraded.
- Archive documents and compatibility stubs are not executable rule sources.

## Builder implementation

- The single Main Builder is `production/runner/build_review_html.py`; approval is checked by `builder_approval.py` against `production/config/builder-approval.json`.
- This refactor changes Builder rule-provenance references only. It does not approve the new Builder blob or authorize Stage 5 production execution. Exact-blob approval remains fail-closed and must be handled separately.
- Monday and weekday mother templates remain separate. The actual visual regression matrix is to be finalized in the Builder phase after confirming which themes and layouts are implemented.

## Validation

The `validate-main-production` job compiles Main modules and runs Stage 2 deterministic tests, Stage 5 QA/Builder/earnings tests, isolated Builder fixtures and mother DOM checks. A passing deterministic validation does not establish real-data Stage 1–6 E2E, schedule cutover or formal homepage publication.
