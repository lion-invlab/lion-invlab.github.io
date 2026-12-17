#!/usr/bin/env python3
"""Prepare an audited same-Run amendment and reopen only the affected stage/downstream.

This command is intentionally separate from worker acceptance. Run it from the
serialized Main production workflow before accepting the replacement artifact.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from run_state import _derive, validate_state

ROOT = Path(__file__).resolve().parents[2]
STAGE_ORDER = ("STAGE_1", "STAGE_2", "STAGE_3", "STAGE_4", "STAGE_5", "STAGE_6")
RESET_FROM = {
    "STAGE_2": ("STAGE_2", "STAGE_3", "STAGE_4", "STAGE_5", "STAGE_6"),
    "STAGE_4": ("STAGE_4", "STAGE_5", "STAGE_6"),
}
ARTIFACT_PATTERNS = {
    "STAGE_2": (
        "market-history-web-observations.json",
        "stage2-market-snapshot.json",
        "stage2-market-snapshot-receipt.json",
        "stage2-run-summary.json",
        "stage2-*.json",
        "stage3-*.json",
        "stage4-research-bundle*.json",
        "stage4-work-instructions.json",
        "stage4-editorial-content.json",
        "stage4-analysis-receipt.json",
        "stage5-*",
        "stage6-*",
    ),
    "STAGE_4": (
        "stage4-editorial-content.json",
        "stage4-analysis-receipt.json",
        "stage5-*",
        "stage6-*",
    ),
}
PROTECTED = {
    "run-context.json", "run-state.json", "stage1-fixture.json",
    "report-data.json", "stage1-receipt.json",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temp = path.with_name("." + path.name + ".tmp")
    if temp.exists() or temp.is_symlink():
        raise ValueError(f"Refusing to overwrite temporary state file: {temp.name}")
    with temp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def _matched_files(run_dir: Path, stage: str) -> list[Path]:
    found: dict[str, Path] = {}
    for pattern in ARTIFACT_PATTERNS[stage]:
        for path in run_dir.glob(pattern):
            if path.is_file() and not path.is_symlink() and path.name not in PROTECTED:
                found[path.relative_to(run_dir).as_posix()] = path
    return [found[key] for key in sorted(found)]


def prepare_amendment(run_dir: str | Path, stage: str, reason: str) -> dict:
    if stage not in RESET_FROM:
        raise ValueError("Only STAGE_2 or STAGE_4 can be amended in the same Run")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("A concise amendment reason is required")

    supplied = Path(run_dir)
    if not supplied.is_absolute():
        supplied = ROOT / supplied
    runs = ROOT / "production" / "runs"
    if runs.is_symlink() or runs.resolve() != runs.absolute() or supplied.is_symlink():
        raise ValueError("Run path must be canonical and non-symlinked")
    run = supplied.resolve()
    if run.parent != runs.resolve() or not run.name.startswith("TAC-"):
        raise ValueError("Run must be a direct child of production/runs")
    state_path = run / "run-state.json"
    context_path = run / "run-context.json"
    if not state_path.is_file() or not context_path.is_file():
        raise ValueError("Run context and authoritative run-state are required")

    context = json.loads(context_path.read_text(encoding="utf-8"))
    state = json.loads(state_path.read_text(encoding="utf-8"))
    validate_state(state, expected_run_id=run.name)
    if context.get("run_id") != run.name or state.get("run_id") != run.name:
        raise ValueError("Run identity mismatch")
    if any(item["status"] == "RUNNING" for item in state["stages"].values()):
        raise ValueError("Cannot amend while any stage is RUNNING; stop the active workflow first")
    if state["stages"]["STAGE_1"]["status"] != "PASS":
        raise ValueError("Stage 1 must remain PASS")
    if state["stages"]["STAGE_6"]["status"] == "PASS":
        raise ValueError("A delivered Run is immutable; create a new Run instead of amending it")

    current = state["stages"][stage]["status"]
    if current not in {"PASS", "DELIVERED_WITH_NOTES", "FAILED", "SUBMITTED"}:
        raise ValueError(f"{stage} is not in an amendable state: {current}")
    if stage == "STAGE_4" and state["stages"]["STAGE_3"]["status"] != "PASS":
        raise ValueError("Stage 4 amendment requires Stage 3 PASS")

    candidates = _matched_files(run, stage)
    revision_root = run / ("stage2-revisions" if stage == "STAGE_2" else "stage4-revisions")
    if revision_root.exists() and revision_root.is_symlink():
        raise ValueError("Revision archive path must not be a symlink")
    revision_root.mkdir(exist_ok=True)
    revision_number = 1 + len(list(revision_root.glob("revision-*.json")))
    archive_dir = revision_root / f"revision-{revision_number:03d}-artifacts"
    if archive_dir.exists():
        raise FileExistsError(f"Revision archive already exists: {archive_dir.name}")

    created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    previous_state = copy.deepcopy(state)
    moved = []
    record_path = revision_root / f"revision-{revision_number:03d}.json"
    record_written = False
    archive_dir.mkdir()
    try:
        for source in candidates:
            relative = source.relative_to(run)
            destination = archive_dir / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(destination))
            moved.append({
                "path": relative.as_posix(),
                "archive_path": destination.relative_to(run).as_posix(),
                "sha256": sha256(destination),
                "size_bytes": destination.stat().st_size,
            })

        for name in RESET_FROM[stage]:
            old = state["stages"][name]
            attempt = old["attempt"]
            new_status = "READY" if name == stage else "NOT_STARTED"
            state["stages"][name] = {
                "status": new_status,
                "attempt": attempt,
                "started_at": None,
                "completed_at": None,
                "input_sha256": None,
                "output_sha256": None,
                "receipt_path": None,
                "error_code": None,
                "lease_owner": None,
                "lease_expires_at": None,
            }
        state["amendment_history"] = list(state.get("amendment_history", []))
        state["amendment_history"].append({
            "stage": stage,
            "revision": revision_number,
            "reason": reason.strip(),
            "created_at": created_at,
            "archive_dir": archive_dir.relative_to(ROOT).as_posix(),
            "archived_files": moved,
        })
        state["state_version"] += 1
        state["updated_at"] = created_at
        _derive(state)
        validate_state(state, expected_run_id=run.name)

        record = {
            "schema_version": "1.0",
            "run_id": run.name,
            "report_date": context.get("report_date"),
            "stage": stage,
            "revision": revision_number,
            "reason": reason.strip(),
            "created_at": created_at,
            "previous_state_version": previous_state["state_version"],
            "new_state_version": state["state_version"],
            "previous_stage_states": {
                name: previous_state["stages"][name]
                for name in RESET_FROM[stage]
            },
            "archived_files": moved,
            "archive_dir": archive_dir.relative_to(ROOT).as_posix(),
        }
        atomic_json(record_path, record)
        record_written = True
        atomic_json(state_path, state)
    except Exception:
        # Roll back moved artifacts and any incomplete revision record if persistence fails.
        if record_written or record_path.exists():
            record_path.unlink(missing_ok=True)
        for item in reversed(moved):
            archived = run / item["archive_path"]
            original = run / item["path"]
            if archived.exists():
                original.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(archived), str(original))
        shutil.rmtree(archive_dir, ignore_errors=True)
        raise

    return {
        "status": "READY_FOR_REPLACEMENT_SUBMISSION",
        "run_id": run.name,
        "stage": stage,
        "revision": revision_number,
        "state_version": state["state_version"],
        "reopened_stages": list(RESET_FROM[stage]),
        "preserved_stages": [name for name in STAGE_ORDER if name not in RESET_FROM[stage]],
        "archive_record": record_path.relative_to(ROOT).as_posix(),
        "archived_file_count": len(moved),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--stage", required=True, choices=tuple(RESET_FROM))
    parser.add_argument("--reason", required=True)
    args = parser.parse_args()
    print(json.dumps(prepare_amendment(args.run_dir, args.stage, args.reason),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
