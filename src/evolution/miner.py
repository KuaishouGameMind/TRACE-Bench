from __future__ import annotations

import hashlib
from typing import Any

from src.evolution.collector import INCOMPLETE_STATUSES
from src.evolution.types import EvolutionSource, FailureSignal


def collect_failure_signals(cases: list[dict[str, Any]], sources: list[EvolutionSource]) -> list[FailureSignal]:
    case_by_id = {str(case.get("id") or ""): case for case in cases}
    signature_index = {_case_signature(case): str(case.get("id") or "") for case in cases}
    signals: list[FailureSignal] = []
    for source in sources:
        from src.core.io import read_jsonl_records

        for record in read_jsonl_records(source.dialogue_path):
            if record.get("error"):
                continue
            case_id = _case_id_of(record)
            case = case_by_id.get(case_id)
            if case is None:
                matched_case_id = signature_index.get(_case_signature(record), "")
                case_id = matched_case_id or case_id
                case = case_by_id.get(case_id)
            if not case:
                continue
            plan = _prebuilt_plan(case)
            final_todos = _final_todos(record)
            final_by_id = {str(item.get("id") or ""): item for item in final_todos if isinstance(item, dict)}
            for item in plan:
                todo_id = str(item.get("id") or "").strip()
                if not todo_id:
                    continue
                if todo_id == "short_term_memory_cross_turn_fact_recall":
                    continue
                final = final_by_id.get(todo_id)
                status = str((final or {}).get("status") or "missing").strip().lower()
                if status not in INCOMPLETE_STATUSES and status != "missing":
                    continue
                signals.append(
                    FailureSignal(
                        case_id=case_id,
                        todo_id=todo_id,
                        status=status,
                        source_run_id=source.run_id,
                        source_model=str(record.get("model") or ""),
                        checklist_content=str(item.get("content") or ""),
                        original_verification_flow=str(item.get("verification_flow") or ""),
                        evidence=str((final or {}).get("evidence") or (final or {}).get("notes") or ""),
                        public_dialogue=_compact_messages(record.get("messages") or record.get("turns") or []),
                        character_system_prompt=str(record.get("character_system_prompt") or case.get("character_system_prompt") or ""),
                        user_system_prompt=str(record.get("user_system_prompt") or case.get("user_system_prompt") or ""),
                    )
                )
    return signals


def _case_id_of(record: dict[str, Any]) -> str:
    for field in ("id", "prompt_id", "test_id"):
        value = str(record.get(field) or "").strip()
        if value.startswith("case_"):
            return value
    return str(record.get("id") or record.get("prompt_id") or record.get("test_id") or "").strip()


def _case_signature(record: dict[str, Any]) -> str:
    parts = [
        str(record.get("character_system_prompt") or "").strip(),
        str(record.get("user_system_prompt") or "").strip(),
    ]
    return hashlib.sha1("\n---\n".join(parts).encode("utf-8")).hexdigest()


def _prebuilt_plan(case: dict[str, Any]) -> list[dict[str, Any]]:
    metadata = case.get("metadata")
    plan = metadata.get("prebuilt_test_plan") if isinstance(metadata, dict) else None
    return [x for x in plan if isinstance(x, dict)] if isinstance(plan, list) else []


def _final_todos(record: dict[str, Any]) -> list[dict[str, Any]]:
    metadata = record.get("metadata")
    todos = metadata.get("agentic_final_todos") if isinstance(metadata, dict) else None
    return [x for x in todos if isinstance(x, dict)] if isinstance(todos, list) else []


def _compact_messages(messages: Any) -> list[dict[str, str]]:
    if not isinstance(messages, list):
        return []
    out: list[dict[str, str]] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "").strip()
        content = str(message.get("content") or "").strip()
        if role and content:
            out.append({"role": role, "content": content})
    return out
