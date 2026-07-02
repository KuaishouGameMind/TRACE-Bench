from __future__ import annotations

from copy import deepcopy
from typing import Any

from src.evolution.types import VerificationFlowUpdate


def synthesize_cases(
    cases: list[dict[str, Any]],
    updates: list[VerificationFlowUpdate],
    *,
    evolution_id: str,
    parent_dataset: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_key = {(update.case_id, update.todo_id): update for update in updates if update.verification_flow}

    evolved = deepcopy(cases)
    lineage: list[dict[str, Any]] = []
    for case in evolved:
        case_id = str(case.get("id") or "")
        metadata = case.setdefault("metadata", {})
        if isinstance(metadata, dict):
            metadata["evolution"] = {
                "id": evolution_id,
                "parent_dataset": parent_dataset,
                "lineage_file": "lineage.jsonl",
            }
        plan = metadata.get("prebuilt_test_plan") if isinstance(metadata, dict) else None
        if not isinstance(plan, list):
            continue
        for item in plan:
            if not isinstance(item, dict):
                continue
            todo_id = str(item.get("id") or "")
            selected = by_key.get((case_id, todo_id))
            if selected is None:
                continue
            item["verification_flow"] = selected.verification_flow
            item["note"] = ""
            lineage.append({
                "case_id": case_id,
                "todo_id": todo_id,
                "parent_case_id": case_id,
                "source_runs": selected.source_runs,
                "source_models": selected.source_models,
                "evolution_id": evolution_id,
            })
    return evolved, lineage
