#!/usr/bin/env python3
"""Explicit, owner-approved Stage 5/6 scoped governance compatibility for immutable Runs."""
from __future__ import annotations
import json
import subprocess
from pathlib import Path

REGISTRY_PATH = "production/config/governance-compatibility.json"
ALLOWED_STAGE2_PATHS = {
    "production/runner/validate_chatgpt_web_observations.py",
}
ALLOWED_STAGE5_PATHS = {
    "production/stages/STAGE_5_RENDER_QA.md",
    "production/runner/stage_wr_loader.py",
    "production/runner/builder_approval.py",
    "production/runner/run_stage5.py",
    "production/runner/interaction_smoke.mjs",
    "production/runner/build_review_html.py",
    "production/runner/validate_review_artifact.py",
    "production/runner/validate_mother_dom_contract.py",
    "production/runner/visual_regression.mjs",
    "production/config/builder-approval.json",
    ".github/workflows/tac-production.yml",
    "production/contracts/HANDOFF_CONTRACT.md",
    "production/contracts/RUN_CONTRACT.md",
    "production/input/market-history-web-observations.schema.json",
    "production/input/market-screenshot-observations.schema.json",
    "production/runner/accept_stage_submission.py",
    "production/runner/build_market_source_verification_manifest.py",
    "production/runner/build_stage2_receipt.py",
    "production/runner/run_state.py",
    "production/runner/test_run_state.py",
    "production/contracts/RUN_CONTRACT.md",
    "production/runner/stage2_market_fixture_bootstrap.py",
    "production/runner/stage2_screenshot_inputs.py",
    "production/runner/test_accept_stage_submission.py",
    "production/runner/test_production_workflow_structure.py",
    "production/runner/test_stage2_field_provenance.py",
    "production/runner/validate_chatgpt_web_observations.py",
    "production/stages/STAGE_2_MARKET.md",
    # Exact-run Stage5 continuation may accept the owner-approved Stage2 worker control/runner updates only through a registry entry.
    "production/CHATGPT_AUTOMATION_PROMPT_MAIN_v1.3.md",
    "production/runner/run_stage2.py",
}
ALLOWED_STAGE6_PATHS = {
    "production/runner/run_stage6.py",
    "production/stages/STAGE_6_DELIVERY.md",
}
ALLOWED_SHARED_PATHS = {
    "production/MASTER_WR.md",
    "production/WORK_RULE.md",
    "production/WORK_RULE_RULE_MAP.md",
    "production/CHATGPT_TASK_CARD.md",
}
ALLOWED_SHARED_CONTROL_PATHS = {
    "production/MASTER_WR.md",
    "production/WORK_RULE.md",
    "production/WORK_RULE_RULE_MAP.md",
    "production/CHATGPT_TASK_CARD.md",
    ".github/workflows/tac-production.yml",
    "production/runner/test_production_workflow_structure.py",
}
GOVERNANCE_PATHS = (
 "production/WORK_RULE.md",
 "production/WORK_RULE_RULE_MAP.md",
 "production/CHATGPT_TASK_CARD.md",
 "production/MASTER_WR.md",
 "production/CHATGPT_AUTOMATION_PROMPT_MAIN_v1.3.md",
 "production/stages/STAGE_1_CONTEXT.md",
 "production/stages/STAGE_2_MARKET.md",
 "production/stages/STAGE_3_CALENDAR.md",
 "production/stages/STAGE_4_NEWS_ANALYSIS.md",
 "production/stages/STAGE_5_RENDER_QA.md",
 "production/stages/STAGE_6_DELIVERY.md",
 "production/contracts/DATA_SCHEMA.md",
 "production/contracts/HANDOFF_CONTRACT.md",
 "production/contracts/HTML_BUILDER_CONTRACT.md",
 "production/contracts/MOTHER_TEMPLATE_QA.md",
 "production/contracts/PUBLISH_CONTRACT.md",
 "production/contracts/QA_CONTRACT.md",
 "production/contracts/RUN_CONTRACT.md",
 "production/contracts/SOURCE_POLICY.md",
 "production/contracts/STATUS_ENUM.json",
 "production/config/mother-template-manifest.json",
 "production/config/report-data-template.json",
 "production/input/market-screenshot-observations.schema.json",
 "production/config/builder-approval.json",
 "production/runner/PORT_MANIFEST.json",
 "production/runner/stage_wr_loader.py",
 "production/runner/run_state.py",
 "production/runner/accept_stage_submission.py",
 "production/runner/test_accept_stage_submission.py",
 "production/runner/test_production_workflow_structure.py",
 "production/runner/test_run_state.py",
 "production/runner/test_stage2_fedwatch.py",
 "production/runner/test_stage2_field_provenance.py",
 ".github/workflows/archive_index.yml",
 "production/input/market-history-web-observations.schema.json",
 "production/runner/create_run_fixture.py",
 "production/runner/run_stage2.py",
 "production/runner/browser_verify_market_history.py",
 "production/runner/stage2_screenshot_inputs.py",
 "production/runner/stage2_market_fixture_bootstrap.py",
 "production/runner/validate_chatgpt_web_observations.py",
 "production/runner/build_stage2_receipt.py",
 "production/runner/test_create_run_fixture.py",
 "production/runner/build_market_source_verification_manifest.py",
 "production/runner/validate_market_snapshot.py",
 "production/runner/stage2_move_retry.py",
 "production/runner/handoff_sp500_to_chart3.py",
 "production/runner/run_stage3.py",
 "production/runner/calendar_source_guard.py",
 "production/runner/earnings_judgment.py",
 "production/runner/audit_earnings_schema.py",
 "production/runner/validate_earnings_v2.py",
 "production/runner/collect_earnings_price_reactions.py",
 "production/runner/consensus_snapshot_store.py",
 "production/runner/run_stage4.py",
 "production/runner/prepare_stage4_research_bundle.py",
 "production/runner/run_stage5.py",
 "production/runner/run_stage6.py",
 "production/runner/validate_mother_dom_contract.py",
 "production/runner/validate_review_artifact.py",
 "production/runner/visual_regression.mjs",
 "production/runner/interaction_smoke.mjs",
 "production/runner/build_review_html.py",
 "production/runner/builder_approval.py",
 ".github/workflows/tac-production.yml",
 ".github/workflows/tac-chart3-sp500-increment-merge.yml",
 ".github/workflows/tac-chart3-incremental.yml",
 ".github/workflows/pages.yml",
)

def _git_blob(root: Path, ref: str, path: str) -> str:
    return subprocess.check_output(
        ["git", "rev-parse", f"{ref}:{path}"], cwd=root, text=True,
        stderr=subprocess.STDOUT
    ).strip()

def evaluate_compatibility(context: dict, actual_blobs: dict, registry: dict) -> dict:
    governance = context.get("governance") or {}
    pinned = governance.get("blob_shas")
    run_id = context.get("run_id")
    baseline_commit = context.get("main_commit_sha")
    if governance.get("commit_sha") != baseline_commit or not isinstance(pinned, dict):
        raise ValueError("Run is missing its immutable Stage 1 governance baseline")
    missing = sorted(set(GOVERNANCE_PATHS) - set(pinned))
    if missing:
        raise ValueError("Stage 1 governance baseline is incomplete: " + ", ".join(missing))
    mismatches = {
        path: {"from": pinned[path], "to": actual_blobs.get(path)}
        for path in GOVERNANCE_PATHS if pinned[path] != actual_blobs.get(path)
    }
    if not mismatches:
        return {"status": "BASELINE_MATCH", "approved_paths": [], "mismatches": {}}
    if registry.get("schema_version") != "1.0" or registry.get("status") != "APPROVED":
        raise ValueError("Governance changed after Stage 1 and no approved compatibility registry is active")
    entries = registry.get("entries")
    if not isinstance(entries, list):
        raise ValueError("Governance compatibility registry entries are invalid")
    matches = [e for e in entries if e.get("run_id") == run_id]
    if len(matches) != 1:
        raise ValueError("No unique compatibility entry exists for this exact Run")
    entry = matches[0]
    entry_scope = entry.get("scope")
    if (entry.get("baseline_commit_sha") != baseline_commit
            or entry.get("report_date") != context.get("report_date")
            or entry_scope not in {"STAGE_2_ONLY", "STAGE_5_ONLY", "STAGE_5_AND_STAGE_6", "STAGE_5_AFTER_SHARED_CONTROL_UPDATE"}):
        raise ValueError("Compatibility entry does not match this Run baseline/date or approved Stage 5/6 scope")
    approval = entry.get("approval") or {}
    if approval.get("status") != "APPROVED" or approval.get("approved_by_owner") is not True:
        raise ValueError("Stage 5/6 compatibility entry lacks explicit owner approval")
    if not str(approval.get("evidence") or "").strip():
        raise ValueError("Stage 5 compatibility approval evidence is missing")
    changes = entry.get("changes")
    if not isinstance(changes, list):
        raise ValueError("Compatibility change list is invalid")
    approved = {}
    for item in changes:
        path = item.get("path")
        scope = item.get("scope")
        allowed = (
            (scope == "STAGE_2_ONLY" and path in ALLOWED_STAGE2_PATHS)
            or (scope == "STAGE_5_ONLY" and path in ALLOWED_STAGE5_PATHS)
            or (scope == "STAGE_6_ONLY" and path in ALLOWED_STAGE6_PATHS)
            or (scope == "STAGE_5_AND_STAGE_6" and path in ALLOWED_SHARED_PATHS)
            or (scope == "SHARED_CONTROL" and path in ALLOWED_SHARED_CONTROL_PATHS)
        )
        if not allowed or path in approved:
            raise ValueError("Compatibility entry contains a duplicate or out-of-scope path")
        if not str(item.get("reason") or "").strip():
            raise ValueError(f"Compatibility reason is missing for {path}")
        approved[path] = {"from": item.get("from_blob_sha"), "to": item.get("to_blob_sha"), "scope": scope}
    if set(approved) != set(mismatches):
        raise ValueError("Governance compatibility list does not exactly match changed governance files")
    for path, pair in mismatches.items():
        registered = approved[path]
        if {"from": registered["from"], "to": registered["to"]} != pair:
            raise ValueError(f"Governance compatibility SHA mismatch for {path}")
    scopes = {value["scope"] for value in approved.values()}
    if entry_scope == "STAGE_2_ONLY" and scopes != {"STAGE_2_ONLY"}:
        raise ValueError("Stage 2-only compatibility entry contains another stage scope")
    if entry_scope == "STAGE_5_ONLY" and scopes != {"STAGE_5_ONLY"}:
        raise ValueError("Stage 5-only compatibility entry contains another stage scope")
    if entry_scope == "STAGE_5_AND_STAGE_6":
        if not {"STAGE_5_ONLY", "STAGE_6_ONLY", "STAGE_5_AND_STAGE_6"}.issubset(scopes):
            raise ValueError("Combined compatibility entry must contain explicit Stage 5, Stage 6 and shared-policy scopes")
    if entry_scope == "STAGE_5_AFTER_SHARED_CONTROL_UPDATE":
        if scopes != {"SHARED_CONTROL", "STAGE_5_ONLY"}:
            raise ValueError("Stage 5 control-update compatibility must contain exact shared-control and Stage 5-only scopes; Stage 6 changes are not authorized")
        stage5_paths = {
            path for path, value in approved.items()
            if value["scope"] == "STAGE_5_ONLY"
        }
        if stage5_paths != {"production/runner/run_stage5.py"}:
            raise ValueError("This exact compatibility scope permits only the Stage 5 runner path")
    return {
        "status": "APPROVED_COMPATIBLE_SUCCESSOR",
        "run_id": run_id,
        "baseline_commit_sha": baseline_commit,
        "approved_paths": sorted(approved),
        "mismatches": mismatches,
        "approval": approval,
    }

def verify_governance_compatibility(context: dict, root: Path, actual_blobs: dict | None = None) -> dict:
    actual = actual_blobs if actual_blobs is not None else {
        path: _git_blob(root, "HEAD", path) for path in GOVERNANCE_PATHS
    }
    registry_file = root / REGISTRY_PATH
    if not registry_file.is_file() or registry_file.is_symlink():
        registry = {}
    else:
        registry = json.loads(registry_file.read_text(encoding="utf-8"))
    module_sha = _git_blob(root, "HEAD", "production/runner/governance_compatibility.py")
    if registry.get("compatibility_module_blob_sha") != module_sha:
        raise ValueError("Governance compatibility module SHA is not pinned by its registry")
    return evaluate_compatibility(context, actual, registry)
