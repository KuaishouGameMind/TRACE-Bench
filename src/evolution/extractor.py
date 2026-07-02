from __future__ import annotations

from typing import Any, Callable

from src.core.json_llm import parse_llm_json
from src.evolution.prompts import STAGE1_SYSTEM_PROMPT, STAGE2_SYSTEM_PROMPT, build_stage1_user_prompt, build_stage2_user_prompt
from src.evolution.types import FailureSignal, TraceSummary, VerificationFlowUpdate

ChatFn = Callable[[str, list[dict[str, str]]], str]


def extract_summary(signal: FailureSignal, chat: ChatFn) -> TraceSummary:
    prompt = build_stage1_user_prompt(bundle=_signal_bundle(signal))
    raw = chat(STAGE1_SYSTEM_PROMPT, [{"role": "user", "content": prompt}])
    data = _parse_json_object(raw)
    return TraceSummary(
        case_id=signal.case_id,
        todo_id=signal.todo_id,
        source_run_id=signal.source_run_id,
        source_model=signal.source_model,
        status=signal.status,
        effective_probe=str(data.get("effective_probe") or "").strip(),
        failure_analysis=str(data.get("failure_analysis") or "").strip(),
        failure_signal=str(data.get("failure_signal") or "").strip(),
        do_not_invent=str(data.get("do_not_invent") or "").strip(),
    )


def aggregate_verification_flow(
    group: list[TraceSummary],
    checklist: dict[str, Any],
    chat: ChatFn,
) -> VerificationFlowUpdate:
    first = group[0]
    prompt = build_stage2_user_prompt(
        checklist=checklist,
        summaries=[
            {
                "effective_probe": item.effective_probe,
                "failure_analysis": item.failure_analysis,
                "failure_signal": item.failure_signal,
                "do_not_invent": item.do_not_invent,
            }
            for item in group
        ],
    )
    raw = chat(STAGE2_SYSTEM_PROMPT, [{"role": "user", "content": prompt}])
    data = _parse_json_object(raw)
    return VerificationFlowUpdate(
        case_id=first.case_id,
        todo_id=first.todo_id,
        content=str(checklist.get("content") or ""),
        initial_verification_flow=str(checklist.get("current_verification_flow") or ""),
        verification_flow=str(data.get("verification_flow") or "").strip(),
        source_models=sorted({item.source_model for item in group if item.source_model}),
        source_runs=sorted({item.source_run_id for item in group if item.source_run_id}),
    )


def _parse_json_object(raw: str) -> dict[str, Any]:
    data = parse_llm_json(raw)
    if not isinstance(data, dict):
        preview = str(raw or "").replace("\n", " ")[:200]
        raise ValueError(f"evolution extractor returned no JSON object: {preview!r}")
    return data


def _signal_bundle(signal: FailureSignal) -> dict[str, Any]:
    return {
        "case_id": signal.case_id,
        "checklist_id": signal.todo_id,
        "content": signal.checklist_content,
        "initial_verification_flow": signal.original_verification_flow,
        "status": signal.status,
        "evidence": signal.evidence,
        "messages": signal.public_dialogue,
        "character_system_prompt": signal.character_system_prompt,
        "user_system_prompt": signal.user_system_prompt,
    }
