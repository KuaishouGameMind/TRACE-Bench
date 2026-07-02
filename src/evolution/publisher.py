from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.core.io import write_jsonl_records
from src.evolution.prompts import prompt_hash
from src.evolution.types import EvolutionSource, FailureSignal, TraceSummary, VerificationFlowUpdate


def write_evolution_outputs(
    *,
    output_dir: Path,
    cases: list[dict[str, Any]] | None,
    lineage: list[dict[str, Any]],
    bundles: list[FailureSignal],
    summaries: list[TraceSummary],
    verification_flow_updates: list[VerificationFlowUpdate],
    sources: list[EvolutionSource],
    evolution_id: str,
    parent_dataset: str,
    summary: dict[str, Any],
    include_stage_outputs: bool = True,
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    bundles_path = output_dir / "trace_bundles.jsonl"
    write_jsonl_records(bundles_path, [_bundle_record(x) for x in bundles])
    paths["bundles"] = bundles_path
    summaries_path = output_dir / "trace_summaries.jsonl"
    updates_path = output_dir / "verification_flow_updates.jsonl"
    paths["summaries"] = summaries_path
    paths["updates"] = updates_path
    if include_stage_outputs:
        write_jsonl_records(summaries_path, [_summary_record(x, idx) for idx, x in enumerate(summaries, 1)])
        write_jsonl_records(updates_path, [_update_record(x, idx) for idx, x in enumerate(verification_flow_updates, 1)])
    if cases is not None:
        cases_path = output_dir / "cases.jsonl"
        write_jsonl_records(cases_path, cases)
        paths["cases"] = cases_path
        lineage_path = output_dir / "lineage.jsonl"
        write_jsonl_records(lineage_path, lineage)
        paths["lineage"] = lineage_path
        manifest_path = output_dir / "manifest.json"
        _write_json(manifest_path, _manifest(evolution_id, parent_dataset, sources, summary))
        paths["manifest"] = manifest_path
    report_path = output_dir / "evolution_report.json"
    _write_json(report_path, {"summary": summary, "source_runs": [_source_record(x) for x in sources]})
    paths["report"] = report_path
    return paths


def _manifest(
    evolution_id: str,
    parent_dataset: str,
    sources: list[EvolutionSource],
    summary: dict[str, Any],
) -> dict[str, Any]:
    return {
        "evolution_id": evolution_id,
        "parent_dataset": parent_dataset,
        "cases_file": "cases.jsonl",
        "lineage_file": "lineage.jsonl",
        "trace_bundles_file": "trace_bundles.jsonl",
        "trace_summaries_file": "trace_summaries.jsonl",
        "verification_flow_updates_file": "verification_flow_updates.jsonl",
        "verification_flow_policy": "metadata.prebuilt_test_plan[*].verification_flow is the static benchmark field; note is initialized as an empty runtime scratchpad and remains runtime-only.",
        "prompt_hash": prompt_hash(),
        "source_runs": [_source_record(x) for x in sources],
        "summary": summary,
    }


def _source_record(source: EvolutionSource) -> dict[str, Any]:
    return {
        "run_id": source.run_id,
        "dialogue": str(source.dialogue_path),
        "score": str(source.score_path) if source.score_path else None,
    }


def _bundle_record(bundle: FailureSignal) -> dict[str, Any]:
    return asdict(bundle)


def _summary_record(summary: TraceSummary, index: int) -> dict[str, Any]:
    return {"summary_id": f"summary_{index:06d}", **asdict(summary)}


def _update_record(update: VerificationFlowUpdate, index: int) -> dict[str, Any]:
    return {"update_id": f"update_{index:06d}", **asdict(update)}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
