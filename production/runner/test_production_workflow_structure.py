"""Regression test for the Stage 1 exit / Stage 2-3 / Stage 4-6 job boundaries."""
from pathlib import Path
import json

workflow = Path(".github/workflows/tac-production.yml").read_text(encoding="utf-8")
assert "  stage1-create-run:" in workflow
assert "  stage2-and-stage3:" in workflow
assert "  build-and-deliver:" in workflow
assert "production/WORK_RULE.md" in workflow
assert "options: [new, validate, recover, rerun, amend, continue]" in workflow
assert "run_id:" in workflow
assert "options: [STAGE_2, STAGE_4]" in workflow
assert "reason:" in workflow
assert "Prepare audited same-Run amendment" in workflow
assert 'inputs.mode == \'amend\'' in workflow
assert 'inputs.mode != \'amend\' && inputs.mode != \'continue\'' in workflow
assert "prepare_stage_amendment.py --run-dir \"$RUN_DIR\" --stage \"$AMEND_STAGE\" --reason \"$AMEND_REASON\"" in workflow
assert "(inputs.mode == 'new' || inputs.mode == 'recover' || inputs.mode == 'rerun' || inputs.mode == 'amend' || inputs.mode == 'continue')" in workflow
assert 'if mode not in ("new","recover","rerun"):' in workflow
assert 'if [ "$DISPATCH_MODE" = "amend" ] || [ "$DISPATCH_MODE" = "continue" ]; then' in workflow
assert "AMEND_STAGE: ${{ inputs.amend_stage || github.event.inputs.amend_stage || 'STAGE_2' }}" in workflow
assert 'Stage 5-6 continuation requires Stage 1, 3, 4 PASS' in workflow
assert "Stage 5 continuation requires Stage 2 PASS or DELIVERED_WITH_NOTES" in workflow
assert "Stage 5 is DELIVERED_WITH_NOTES; resolve its QA blockers before delivery." not in workflow
assert "steps.stage5.outputs.status == 'DELIVERED_WITH_NOTES'" in workflow
assert "Stage 5 continuation requires Stage 2 PASS or DELIVERED_WITH_NOTES" in workflow
assert 'Stage 4 PASS and editorial SHA match; preserving its accepted receipt.' in workflow
assert 'STAGE4_STATUS' in workflow
assert 'Cannot continue while a stage is RUNNING.' in workflow
assert 'Run already delivered; no continuation required.' in workflow
assert 'RESUME_EXISTING=true' in workflow
assert 'if mode == "new":' in workflow
stage1_start = workflow.index("  stage1-create-run:")
stage2_start = workflow.index("  stage2-and-stage3:")
build_start = workflow.index("  build-and-deliver:")
assert stage1_start < stage2_start < build_start

stage1 = workflow[stage1_start:stage2_start]
stage2 = workflow[stage2_start:build_start]
build = workflow[build_start:]

# Stage 1 must create, publish, and exit before any Stage 2 dependency is installed.
assert "timeout-minutes: 10" in stage1
assert "Stage 1 — create or resume the exact Run" in stage1
assert "Publish Stage 1 handoff before Stage 2 starts" in stage1
assert stage1.index("Read complete Stage 1 WR before report-date or Run resolution") < stage1.index("Resolve report date and unique Run ID")
assert "run_dir: ${{ steps.resolve.outputs.run_dir }}" in stage1
assert "python -m pip install" not in stage1
assert "playwright" not in stage1
assert "actions: write" not in stage1

# Stage 2/3 must use always() because schedule-window is intentionally skipped on manual dispatch.
assert "if: ${{ always() && needs['stage1-create-run'].result == 'success' }}" in stage2
assert "needs: [stage1-create-run]" in stage2
assert "needs['stage1-create-run'].outputs.run_id" in stage2 or "needs.stage1-create-run.outputs.run_id" in stage2
assert "needs['stage1-create-run'].outputs.run_dir" in stage2 or "needs.stage1-create-run.outputs.run_dir" in stage2
assert "timeout-minutes: 120" in stage2  # 2026-12-16 repair: 75-min Stage 2 wait window
assert "Wait for exact Run-scoped Stage 2 worker handoff" in stage2
# 2026-12-15 regression: if Stage 1 arrives after the Stage 2 job is queued,
# the dependent checkpoint must refresh main and inspect the exact Run state
# before deciding whether to wait or take over the handoff.
assert stage2.index("Refresh main after Stage 1 handoff") < stage2.index("Inspect authoritative Run state before resuming")
assert "if: ${{ always() && needs['stage1-create-run'].result == 'success' }}" in stage2
assert 'git merge --ff-only origin/main' in stage2
assert 'validate_state(state,expected_run_id=context["run_id"])' in stage2
assert 'state[\'stages\'][\'STAGE_2\'][\'status\']' in stage2
assert "task-stage2.json" in stage1

# Stage 2 minimization: bounded same-wake repair, complete item list, deadline delivery.
assert "for round in 1 2 3" in stage2
assert 'status" != "REPAIR_REQUIRED"' in stage2
assert 'task-stage2.json' in stage2
assert 'DEADLINE_DELIVER_WITH_NOTES' in Path("production/runner/run_stage2.py").read_text(encoding="utf-8")
assert 'retry_open=bool(item_errors) and repair_round < 3 and now_utc < deadline' in Path("production/runner/run_stage2.py").read_text(encoding="utf-8")
assert 'retry_open,task["retry_status"]=stage2_retry_decision' in Path("production/runner/run_stage2.py").read_text(encoding="utf-8")
assert "DELIVERED_WITH_NOTES" in stage2
assert "timeout-minutes: 100" in stage2

assert "task-stage2.json" in stage1
assert 'git add -- "$RUN_DIR/run-context.json" "$RUN_DIR/stage1-fixture.json" "$RUN_DIR/report-data.json" "$RUN_DIR/stage1-receipt.json" "$RUN_DIR/run-state.json" "$RUN_DIR/task-stage2.json"' in stage1
assert 'test "${#STAGED[@]}" -eq 6' in stage1
assert "build_task_stage2" in Path("production/runner/create_run_fixture.py").read_text(encoding="utf-8")
assert "stage2_status != 'DELIVERED_WITH_NOTES'" in stage2
assert "DELIVERED_WITH_NOTES" in Path("production/runner/run_stage3.py").read_text(encoding="utf-8")
assert "DELIVERED_WITH_NOTES" in Path("production/runner/run_stage4.py").read_text(encoding="utf-8")
assert "DELIVERED_WITH_NOTES" in Path("production/runner/run_stage5.py").read_text(encoding="utf-8")
assert "market-history-web-observations.json" in stage2
assert "accept_stage_submission.py --run-dir \"$RUN_DIR\" --stage STAGE_2" in stage2

# Stage 4-6 must also clear the skipped schedule-window ancestor after successful Stage 2/3.
assert "if: ${{ always() && needs['stage2-and-stage3'].result == 'success' }}" in build
assert "needs: [stage2-and-stage3]" in build
assert "needs['stage2-and-stage3'].outputs.run_id" in build or "needs.stage2-and-stage3.outputs.run_id" in build
assert 'wr_text=wr_bytes.decode("utf-8")' in stage2
assert "stage4-editorial-content.json" in build
assert "accept_stage_submission.py --run-dir \"$RUN_DIR\" --stage STAGE_4" in build

# No stale job identity or date-global worker handoff may remain.
assert "capture-and-calendar" not in workflow
assert "production/input/market-history-web-observations-" not in workflow
assert "production/input/report-content-" not in workflow
print("PASS: Stage 1 exits after Run handoff; Stage 2/3 and Stage 4/6 are downstream jobs.")

# Stage 2 close waiting must be bound to this Run's trading_date, not the
# current New York time-of-day (which made late recoveries wait another day).
assert 'wait_for_trading_date_close.py "$RUN_DIR/run-context.json"' in stage2
assert "TZ=Asia/Taipei date +%H%M" in stage2
assert "Wait for this Run's trading_date close" in stage2

# Recovery must exclude any Run superseded by a later Run for the same report date.
assert "if not context_path.is_file():" in stage1
assert 'context=json.loads((run_dir/"run-context.json").read_text(encoding="utf-8"))' in stage1
assert "superseded_ids=set()" in stage1
assert 'superseded=context.get("supersedes_run_id")' in stage1
assert 'p.name not in superseded_ids' in stage1


# Schedule startup must be seasonal, bounded to Taiwan's intended window, and retryable.
assert '45,50,55 19 * * 1-5' in workflow
assert '45,50,55 20 * * 1-5' in workflow
assert 'schedule_window_guard.py --cron "$SCHEDULE_CRON" --repo-root .' in workflow
assert 'Select the single post-close Taiwan trigger using New York DST' not in workflow
assert 'steps.guard.outputs.should_run' in workflow

# Exact governance compatibility regression tests: Stage 5 may continue after
# explicitly approved shared schedule/control drift, without inventing Stage 6 scope.
import unittest
from governance_compatibility import ALLOWED_STAGE5_PATHS, GOVERNANCE_PATHS, evaluate_compatibility, verify_governance_compatibility


class GovernanceCompatibilityScopeTests(unittest.TestCase):
    def _fixture(self, extra_change=None, include_stage5=False):
        run_id = "TAC-2026-12-07-47468916593"
        baseline = {path: f"baseline-{index}" for index, path in enumerate(GOVERNANCE_PATHS)}
        actual = dict(baseline)
        changes = [
            ("production/MASTER_WR.md", "SHARED_CONTROL"),
            (".github/workflows/tac-production.yml", "SHARED_CONTROL"),
            ("production/runner/test_production_workflow_structure.py", "SHARED_CONTROL"),
        ]
        if include_stage5:
            changes.append(("production/runner/run_stage5.py", "STAGE_5_ONLY"))
        if extra_change:
            changes.append(extra_change)
        registry_changes = []
        for index, (path, scope) in enumerate(changes):
            actual[path] = f"successor-{index}"
            registry_changes.append({
                "path": path,
                "from_blob_sha": baseline[path],
                "to_blob_sha": actual[path],
                "scope": scope,
                "reason": "Exact, run-bound control/Stage 5 compatibility regression fixture.",
            })
        context = {
            "run_id": run_id,
            "report_date": "2026-12-07",
            "main_commit_sha": "baseline-commit",
            "governance": {"commit_sha": "baseline-commit", "blob_shas": baseline},
        }
        registry = {
            "schema_version": "1.0",
            "status": "APPROVED",
            "entries": [{
                "run_id": run_id,
                "report_date": "2026-12-07",
                "baseline_commit_sha": "baseline-commit",
                "scope": "STAGE_5_AFTER_SHARED_CONTROL_UPDATE",
                "changes": registry_changes,
                "approval": {
                    "status": "APPROVED",
                    "approved_by_owner": True,
                    "evidence": "Explicit owner authorization for this exact Run only.",
                },
            }],
        }
        return context, actual, registry

    def test_stage5_rejects_shared_control_drift_without_stage5_runner_scope(self):
        context, actual, registry = self._fixture()
        with self.assertRaisesRegex(ValueError, "exact shared-control and Stage 5-only scopes"):
            evaluate_compatibility(context, actual, registry)

    def test_stage5_control_scope_rejects_unlisted_governance_path(self):
        context, actual, registry = self._fixture(
            ("production/stages/STAGE_1_CONTEXT.md", "SHARED_CONTROL")
        )
        with self.assertRaisesRegex(ValueError, "out-of-scope"):
            evaluate_compatibility(context, actual, registry)

    def test_stage5_control_scope_accepts_exact_stage5_runner_adapter(self):
        context, actual, registry = self._fixture(include_stage5=True)
        result = evaluate_compatibility(context, actual, registry)
        self.assertEqual(result["status"], "APPROVED_COMPATIBLE_SUCCESSOR")
        self.assertEqual(len(result["approved_paths"]), 4)

    def test_stage5_control_scope_rejects_other_stage5_paths(self):
        context, actual, registry = self._fixture(
            extra_change=("production/runner/run_stage6.py", "STAGE_6_ONLY"),
            include_stage5=True,
        )
        with self.assertRaisesRegex(ValueError, "Stage 6 changes are not authorized"):
            evaluate_compatibility(context, actual, registry)

    def test_stage5_control_scope_rejects_stage6_changes(self):
        context, actual, registry = self._fixture(
            ("production/runner/run_stage6.py", "STAGE_6_ONLY")
        )
        with self.assertRaisesRegex(ValueError, "Stage 6 changes are not authorized"):
            evaluate_compatibility(context, actual, registry)



    def test_20261216_legacy_run_without_work_rule_baseline_fails_closed(self):
        run_id = "TAC-2026-12-16-49647276645"
        context_path = Path("production/runs") / run_id / "run-context.json"
        context = json.loads(context_path.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "Stage 1 governance baseline is incomplete"):
            verify_governance_compatibility(context, Path("."))

if __name__ == "__main__":
    unittest.main()

# 2026-12-16 pipeline recovery repair structure checks
assert "seq 1 150" in workflow, "Stage 2 Observation wait must be 75 minutes"
assert "for round in 1 2 3" in stage2
assert "REPAIR_REQUIRED" in stage2
assert "deadline_at_utc" in Path("production/runner/run_stage2.py").read_text(encoding="utf-8")
assert "AUTO_RETRY_REQUIRED" in Path("production/runner/run_stage2.py").read_text(encoding="utf-8")
assert "task-stage2.json" in stage2
assert "seq 1 120" in workflow, "Stage 4 editorial wait must be 60 minutes"
assert workflow.count("Persist job failure into run-state") == 2
assert "record_stage_failure.py" in workflow
_watchdog = Path(".github/workflows/tac-watchdog.yml").read_text(encoding="utf-8")
assert "production/runner/watchdog.py" in _watchdog
_dispatcher = Path(".github/workflows/tac-chatgpt-launch-dispatcher.yml").read_text(encoding="utf-8")
assert "Ignored: comment is not an exact supported command." in _dispatcher
assert 'f.write(f"mode={mode}\\n")' in _dispatcher
assert 'f.write(f"run_id={run_id}\\n")' in _dispatcher
# Guard against literal backslash-n values being written as a single output.
assert 'mode="recover"' in _dispatcher or "mode=recover" in _dispatcher or '"recover"' in _dispatcher

# Phase 4 recovery/idempotency contracts.
assert "UNFINISHED_RUN_MUST_BE_RECOVERED" in workflow
assert "__RESUME_EXISTING__" in workflow
assert "if requested != expected:" in Path(".github/workflows/tac-chatgpt-launch-dispatcher.yml").read_text(encoding="utf-8")
assert "NOOP_ALREADY_COMPLETE" in Path("production/runner/run_stage2.py").read_text(encoding="utf-8")
assert "NOOP_ALREADY_COMPLETE" in Path("production/runner/run_stage3.py").read_text(encoding="utf-8")
assert "test_20261217_multiple_attempts_reuse_same_run_and_keep_both_failures" in Path("production/runner/test_pipeline_recovery.py").read_text(encoding="utf-8")

assert "UNFINISHED_RUN_MUST_BE_RECOVERED" in workflow
assert "__RESUME_EXISTING__" in workflow
assert "NOOP_ALREADY_COMPLETE" in Path("production/runner/run_stage5.py").read_text(encoding="utf-8")
assert "NOOP_ALREADY_COMPLETE" in Path("production/runner/run_stage6.py").read_text(encoding="utf-8")

# Deadline and failure handling contracts.
watchdog_source = Path("production/runner/watchdog.py").read_text(encoding="utf-8")
assert "DELIVERY_DEADLINE = time(6, 45)" in watchdog_source
assert "DELIVERY_DEADLINE_EXCEEDED" in watchdog_source
assert "FAILED persisted in run-state" in watchdog_source

assert "DELIVERY_DEADLINE_EXCEEDED: Stage 2 worker handoff missing at 06:45" in workflow
assert "prepare_stage4_absence.py --run-dir" in workflow
assert "stage4_status=SKIPPED" in workflow
assert "DELIVERY_DEADLINE_EXCEEDED_" in workflow
assert workflow.count("UNFINISHED_RUN_MUST_BE_RECOVERED") == 2

assert workflow.count("DELIVERY_DEADLINE_EXCEEDED_${{ github.job }}_${{ github.run_id }}") == 2

# Stage 1 shell/Python handoff must have exactly one complete supersedes resolver.
assert workflow.count("print(supersedes)") == 1
assert "supersedes=prior.name" in workflow
assert workflow.count('RUN_ID="TAC-$REPORT_DATE-$GITHUB_RUN_ID"') == 1

assert '"action": "deadline_fail"' in Path("production/runner/watchdog.py").read_text(encoding="utf-8")

assert "deadline_fail|dispatch_new|dispatch_recover|dispatch_continue)" in Path(".github/workflows/tac-watchdog.yml").read_text(encoding="utf-8")
assert "contents: write" in Path(".github/workflows/tac-watchdog.yml").read_text(encoding="utf-8")
assert "DELIVERY_DEADLINE_EXCEEDED_WATCHDOG" in Path(".github/workflows/tac-watchdog.yml").read_text(encoding="utf-8")

assert "prepare_stage4_absence.py --run-dir" in Path(".github/workflows/tac-production.yml").read_text(encoding="utf-8")
assert "stage4_status != 'SKIPPED'" in Path(".github/workflows/tac-production.yml").read_text(encoding="utf-8")
