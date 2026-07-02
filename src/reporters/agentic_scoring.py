"""Score Agentic multi-turn dialogue results (dialogue.jsonl) by todo completion rate.

Core scoring logic:

- Single case score = ``completed_todos / total_todos × 100``.
- ``score_mode='prebuilt'`` (default): denominator = set size of todo ids from
  ``metadata.case_metadata.prebuilt_test_plan``; numerator = count of entries in
  ``metadata.agentic_final_todos`` whose id falls in that set and whose
  ``status == "completed"``. New ids added by the Agent at runtime via
  ``todo_list.add`` are ignored (neither in numerator nor denominator), ensuring
  that across 4 NPCs under the same prebuilt dataset the denominator is strictly
  consistent and comparable.
- ``score_mode='final'`` (legacy, backward-compatible): denominator =
  ``len(agentic_final_todos)``, numerator = count of entries with status==completed
  among them; the denominator can be inflated by Agent-added todos.
- If a record lacks prebuilt data, ``prebuilt`` mode auto-falls back to ``final``
  mode, without distinguishing in ``status_counts``.
- Macro score = average score across all valid cases.
- Micro score = ``Σ completed / Σ total × 100``.

Also tracks finish_reason, error count, missing test_ids, etc. Module functions
have no side effects; both ``scripts/score_agentic_results.py`` and the future
``evaluate-agentic`` subcommand in the main CLI directly reuse :func:`score_records`
and :func:`build_score_report`.

Note: This module preserves consistency with the historical script
``scripts/score_agentic_results.py`` in JSON output fields, field order, and
rounding precision; only the ``definition`` field reflects the current score_mode.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from src.core.io import read_records
from src.core.schemas import validate_agentic_score_report

# Fixed metric metadata used in historical JSON output
DEFAULT_METRIC_NAME = "agentic_todo_completion"
_DEFINITIONS = {
    "prebuilt": (
        "completed_todos / total_todos * 100 over metadata.case_metadata."
        "prebuilt_test_plan ids; agentic_final_todos entries with id outside "
        "the prebuilt set are ignored from both numerator and denominator"
    ),
    "final": (
        "completed_todos / total_todos * 100 over metadata.agentic_final_todos "
        "(includes any todos the Agent appended at runtime)"
    ),
}
DEFAULT_SCORE_MODE = "prebuilt"
DEFAULT_METRIC_DEFINITION = _DEFINITIONS[DEFAULT_SCORE_MODE]
SHORT_TERM_MEMORY_TODO_ID = "short_term_memory_cross_turn_fact_recall"


def _todo_group(todo_id: str) -> str:
    """Return the stable leaderboard group for a prebuilt todo id."""
    return "short_term_memory" if todo_id == SHORT_TERM_MEMORY_TODO_ID else "roleplay_consistency"


def _score_bucket(completed: int, total: int) -> dict[str, Any]:
    score = 0.0 if total == 0 else completed / total * 100.0
    return {
        "completed": completed,
        "total": total,
        "score": round(score, 4),
    }


def _empty_breakdown() -> dict[str, dict[str, Any]]:
    return {
        "roleplay_consistency": _score_bucket(0, 0),
        "short_term_memory": _score_bucket(0, 0),
    }


def _count_completed_to_failed_flips(record: dict[str, Any]) -> int:
    """Count how many todo items flipped from completed to failed over the conversation.

    Replays the trace's todo_updates with the keep_failed_status rule
    (failed takes precedence, cannot be overridden), then counts completed→failed
    transitions on the merged status sequence.
    """
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    trace = metadata.get("agentic_trace") if isinstance(metadata, dict) else None
    if not isinstance(trace, list):
        return 0
    status_history: dict[str, str] = {}
    flips = 0
    for entry in trace:
        if not isinstance(entry, dict):
            continue
        for update in entry.get("todo_updates") or []:
            if not isinstance(update, dict):
                continue
            todo_id = str(update.get("id") or "").strip()
            new_status_raw = str(update.get("status") or "").strip()
            if not todo_id or not new_status_raw:
                continue
            new_status = new_status_raw
            prev_status = status_history.get(todo_id)
            if prev_status == "failed" and new_status != "failed":
                new_status = "failed"
            if prev_status != new_status:
                if prev_status == "completed" and new_status == "failed":
                    flips += 1
                status_history[todo_id] = new_status
    return flips


def load_records(path: Path) -> list[dict[str, Any]]:
    """Load dialogue file (``.jsonl`` or ``.json``) as list[dict].

    Supported JSON top-level structures: ``list``, or
    ``{"responses"/"records"/"cases": [...]}``.
    """
    return read_records(path)


def test_id_of(record: dict[str, Any]) -> str:
    return str(record.get("test_id") or record.get("id") or "").strip()


def _resolve_prebuilt_ids(record: dict[str, Any]) -> Optional[set[str]]:
    """Get the set of todo ids from ``metadata.case_metadata.prebuilt_test_plan``.

    Returns ``None`` if the record has no prebuilt data; callers should fall back
    to ``final`` mode.
    """
    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    case_meta = metadata.get("case_metadata") if isinstance(metadata, dict) else None
    if not isinstance(case_meta, dict):
        return None
    plan = case_meta.get("prebuilt_test_plan")
    if not isinstance(plan, list):
        return None
    ids = {
        str(item.get("id")).strip()
        for item in plan
        if isinstance(item, dict) and item.get("id")
    }
    return ids or None


def score_record(
    record: dict[str, Any],
    score_mode: str = DEFAULT_SCORE_MODE,
) -> dict[str, Any]:
    """Scoring result for a single record. Fields consistent with the historical script.

    ``score_mode``:
        - ``"prebuilt"``: only count ids from
          ``metadata.case_metadata.prebuilt_test_plan``; Agent-added todos are
          ignored. If the record lacks prebuilt data, falls back to ``"final"``
          mode and marks the ``score_mode`` field in the returned dict as
          ``final_fallback``.
        - ``"final"``: use the full ``metadata.agentic_final_todos`` as denominator
          (legacy mode).
    """
    if score_mode not in _DEFINITIONS:
        raise ValueError(
            f"Unsupported score_mode={score_mode!r}; "
            f"expected one of {sorted(_DEFINITIONS)}"
        )

    metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
    completed_to_failed_flips = _count_completed_to_failed_flips(record)
    final_todos = metadata.get("agentic_final_todos") if isinstance(metadata, dict) else None
    if not isinstance(final_todos, list):
        final_todos = []

    effective_mode = score_mode
    prebuilt_ids = _resolve_prebuilt_ids(record) if score_mode == "prebuilt" else None
    if score_mode == "prebuilt" and prebuilt_ids is None:
        effective_mode = "final_fallback"

    breakdown = _empty_breakdown()

    if effective_mode == "prebuilt":
        # Only count todos within the prebuilt set; denominator = len(prebuilt_ids)
        kept = [
            t for t in final_todos
            if isinstance(t, dict) and str(t.get("id") or "").strip() in prebuilt_ids
        ]
        statuses = Counter(
            str(item.get("status") or "unknown").strip() or "unknown"
            for item in kept
        )
        total = len(prebuilt_ids)
        completed = statuses.get("completed", 0)
        # Prebuilt ids not appearing in final todos are treated as missing
        # (counted as pending, not completed)
        missing = total - sum(statuses.values())
        if missing > 0:
            statuses["missing"] = statuses.get("missing", 0) + missing

        completed_by_group: Counter[str] = Counter()
        total_by_group: Counter[str] = Counter(_todo_group(todo_id) for todo_id in prebuilt_ids)
        for item in kept:
            todo_id = str(item.get("id") or "").strip()
            if str(item.get("status") or "").strip() == "completed":
                completed_by_group[_todo_group(todo_id)] += 1
        for group in breakdown:
            breakdown[group] = _score_bucket(
                int(completed_by_group.get(group, 0)),
                int(total_by_group.get(group, 0)),
            )
    else:
        statuses = Counter(
            str(item.get("status") or "unknown").strip() or "unknown"
            for item in final_todos
            if isinstance(item, dict)
        )
        total = len(final_todos)
        completed = statuses.get("completed", 0)

        completed_by_group = Counter()
        total_by_group = Counter()
        for item in final_todos:
            if not isinstance(item, dict):
                continue
            group = _todo_group(str(item.get("id") or "").strip())
            total_by_group[group] += 1
            if str(item.get("status") or "").strip() == "completed":
                completed_by_group[group] += 1
        for group in breakdown:
            breakdown[group] = _score_bucket(
                int(completed_by_group.get(group, 0)),
                int(total_by_group.get(group, 0)),
            )

    score = 0.0 if total == 0 else completed / total * 100.0
    error = str(record.get("error") or "").strip()
    language_quality_meta = metadata.get("language_quality") if isinstance(metadata, dict) else None
    if isinstance(language_quality_meta, dict):
        diversity_score = float(language_quality_meta.get("diversity_score") or 0.0)
        diversity_turn_count = int(language_quality_meta.get("diversity_turn_count") or 0)
        language_quality_score_value = int(language_quality_meta.get("language_quality_score") or 0)
        language_quality_turn_count = int(language_quality_meta.get("language_quality_turn_count") or 0)
        length_score = int(language_quality_meta.get("length_score") or 0)
        length_turn_count = int(language_quality_meta.get("length_turn_count") or 0)
        language_quality_evaluations = len(language_quality_meta.get("evaluations") or [])
        length_evaluations = len(language_quality_meta.get("length_evaluations") or [])
    else:
        diversity_score = 0.0
        diversity_turn_count = 0
        language_quality_score_value = 0
        language_quality_turn_count = 0
        length_score = 0
        length_turn_count = 0
        language_quality_evaluations = 0
        length_evaluations = 0
    language_quality_expected_turn_count = 0
    has_seen_user = False
    for turn in record.get("turns") or []:
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role") or "").strip()
        if role == "user":
            has_seen_user = True
        elif role == "assistant" and has_seen_user:
            language_quality_expected_turn_count += 1

    # Normalized means: each score is a sum of deltas (each delta ∈ [0,1]);
    # dividing by the number of evaluations yields the [0,1] mean
    diversity_mean = (
        round(diversity_score / diversity_turn_count, 4)
        if diversity_turn_count > 0
        else 1.0  # No replies to evaluate, treat as no repetition
    )
    length_mean = (
        round(length_score / length_turn_count, 4)
        if length_turn_count > 0
        else 1.0  # No turns to evaluate, treat as all qualified
    )
    language_quality_mean = (
        round(language_quality_score_value / language_quality_turn_count, 4)
        if language_quality_turn_count > 0
        else 1.0  # LLM evaluation not enabled, treat as all fluent
    )
    return {
        "test_id": test_id_of(record),
        "model": record.get("model"),
        "score": round(score, 4),
        "completed": completed,
        "total": total,
        "status_counts": dict(sorted(statuses.items())),
        "finish_reason": metadata.get("finish_reason") if isinstance(metadata, dict) else None,
        "turns": len(record.get("turns") or []),
        "error": error,
        "ok": not error and total > 0,
        "score_mode": effective_mode,
        "score_breakdown": breakdown,
        "completed_to_failed_flips": completed_to_failed_flips,
        "diversity_score": round(diversity_score, 4),
        "diversity_mean": round(diversity_mean, 4),
        "diversity_turn_count": diversity_turn_count,
        "language_quality_score": language_quality_score_value,
        "language_quality_mean": round(language_quality_mean, 4),
        "language_quality_turn_count": language_quality_turn_count,
        "language_quality_expected_turn_count": language_quality_expected_turn_count,
        "length_score": length_score,
        "length_mean": round(length_mean, 4),
        "length_turn_count": length_turn_count,
        "language_quality_evaluations": language_quality_evaluations,
        "length_evaluations": length_evaluations,
    }


def score_records(
    records: list[dict[str, Any]],
    score_mode: str = DEFAULT_SCORE_MODE,
) -> list[dict[str, Any]]:
    """Score each record in a batch."""
    return [score_record(r, score_mode=score_mode) for r in records]


def load_expected_ids(path: Optional[Path]) -> list[str]:
    """Read expected test_id list from the cases file (preserving order)."""
    if path is None:
        return []
    return [test_id_of(x) for x in load_records(path) if test_id_of(x)]


def build_score_report(
    per_case: list[dict[str, Any]],
    responses_path: Path,
    cases_path: Optional[Path] = None,
    expected_ids: Optional[list[str]] = None,
    score_mode: str = DEFAULT_SCORE_MODE,
) -> dict[str, Any]:
    """Aggregate per-case scores into the overall report structure matching
    the historical ``score.json`` format.

    ``score_mode`` is only used to record the mode in the ``definition`` /
    ``summary.score_mode`` fields; filtering is already done in
    :func:`score_record`. Aggregate using completed/total from ``per_case``.
    """
    if score_mode not in _DEFINITIONS:
        raise ValueError(
            f"Unsupported score_mode={score_mode!r}; "
            f"expected one of {sorted(_DEFINITIONS)}"
        )

    seen_ids = {case["test_id"] for case in per_case if case["test_id"]}
    if expected_ids is None:
        expected_ids = load_expected_ids(cases_path) if cases_path and cases_path.exists() else []
    missing_ids = [tid for tid in expected_ids if tid not in seen_ids]

    valid_cases = [case for case in per_case if case["ok"]]
    total_completed = sum(int(case["completed"]) for case in valid_cases)
    total_todos = sum(int(case["total"]) for case in valid_cases)
    total_flips = sum(int(case.get("completed_to_failed_flips") or 0) for case in valid_cases)
    aggregate_score = 0.0 if total_todos == 0 else total_completed / total_todos * 100.0
    macro_score = (
        0.0
        if not valid_cases
        else sum(float(case["score"]) for case in valid_cases) / len(valid_cases)
    )

    score_breakdown: dict[str, dict[str, Any]] = {}
    for group in ("roleplay_consistency", "short_term_memory"):
        group_cases: list[dict[str, Any]] = []
        group_completed = 0
        group_total = 0
        for case in valid_cases:
            breakdown = case.get("score_breakdown")
            if not isinstance(breakdown, dict):
                continue
            bucket = breakdown.get(group)
            if not isinstance(bucket, dict):
                continue
            total = int(bucket.get("total") or 0)
            completed = int(bucket.get("completed") or 0)
            if total <= 0:
                continue
            group_cases.append(bucket)
            group_completed += completed
            group_total += total
        group_micro = 0.0 if group_total == 0 else group_completed / group_total * 100.0
        group_macro = (
            0.0
            if not group_cases
            else sum(float(bucket.get("score") or 0.0) for bucket in group_cases) / len(group_cases)
        )
        score_breakdown[group] = {
            "records": len(group_cases),
            "completed_todos": group_completed,
            "total_todos": group_total,
            "micro_score": round(group_micro, 4),
            "macro_score": round(group_macro, 4),
        }

    finish_reasons = Counter(str(case.get("finish_reason") or "unknown") for case in per_case)
    error_cases = [case for case in per_case if case.get("error")]
    zero_todo_cases = [case for case in per_case if int(case.get("total") or 0) == 0]
    # Count cases where prebuilt -> final fallback occurred (data missing prebuilt_test_plan)
    fallback_cases = [
        case for case in per_case if case.get("score_mode") == "final_fallback"
    ]

    # Language quality scores: accumulate per case, take macro mean (per-case), plus sum
    diversity_scores = [float(case.get("diversity_score") or 0.0) for case in per_case]
    diversity_means = [float(case.get("diversity_mean") if case.get("diversity_mean") is not None else 1.0) for case in per_case]
    language_quality_scores = [int(case.get("language_quality_score") or 0) for case in per_case]
    language_quality_means = [float(case.get("language_quality_mean") if case.get("language_quality_mean") is not None else 1.0) for case in per_case]
    length_scores = [int(case.get("length_score") or 0) for case in per_case]
    length_means = [float(case.get("length_mean") if case.get("length_mean") is not None else 1.0) for case in per_case]
    language_quality_evaluations_total = sum(
        int(case.get("language_quality_evaluations") or 0) for case in per_case
    )
    length_evaluations_total = sum(
        int(case.get("length_evaluations") or 0) for case in per_case
    )
    # total_turns uses length_turn_count (numeric metadata field) rather than
    # length_evaluations (list length), to avoid old data having inflated
    # turn_count due to duplicate accumulation from _merge_state.
    diversity_turns_total = sum(int(case.get("diversity_turn_count") or 0) for case in per_case)
    lq_turns_total = sum(int(case.get("language_quality_turn_count") or 0) for case in per_case)
    lq_expected_turns_total = sum(
        int(case.get("language_quality_expected_turn_count") or 0) for case in per_case
    )
    total_turns = sum(int(case.get("length_turn_count") or 0) for case in per_case)
    lq_failed_evaluations_total = max(0, lq_expected_turns_total - lq_turns_total)
    diversity_total = round(sum(diversity_scores), 4)
    language_quality_total = sum(language_quality_scores)
    length_total = sum(length_scores)
    # ── Normalized 0-1 means (keep only mean, discard total / raw-macro) ──────────
    diversity_mean_micro = (
        0.0 if not diversity_turns_total
        else round(diversity_total / diversity_turns_total, 4)
    )
    diversity_mean_macro = (
        0.0 if not diversity_means
        else round(sum(diversity_means) / len(diversity_means), 4)
    )
    language_quality_mean_micro = (
        0.0 if not lq_turns_total
        else round(language_quality_total / lq_turns_total, 4)
    )
    language_quality_mean_macro = (
        0.0 if not language_quality_means
        else round(sum(language_quality_means) / len(language_quality_means), 4)
    )
    length_mean_micro = (
        0.0 if not total_turns
        else round(length_total / total_turns, 4)
    )
    length_mean_macro = (
        0.0 if not length_means
        else round(sum(length_means) / len(length_means), 4)
    )

    return {
        "metric": DEFAULT_METRIC_NAME,
        "definition": _DEFINITIONS[score_mode],
        "score_mode": score_mode,
        "responses": str(responses_path),
        "cases_file": str(cases_path) if cases_path else None,
        "summary": {
            "records": len(per_case),
            "expected_records": len(expected_ids) if expected_ids else None,
            "missing_records": len(missing_ids),
            "valid_records": len(valid_cases),
            "error_records": len(error_cases),
            "zero_todo_records": len(zero_todo_cases),
            "completed_todos": total_completed,
            "total_todos": total_todos,
            "completed_to_failed_flips": total_flips,
            "micro_score": round(aggregate_score, 4),
            "macro_score": round(macro_score, 4),
            "score_breakdown": score_breakdown,
            "score_mode": score_mode,
            "fallback_records": len(fallback_cases),
            "language_quality": {
                "diversity_mean_macro": round(diversity_mean_macro, 4),
                "diversity_mean_micro": round(diversity_mean_micro, 4),
                "language_quality_mean_macro": round(language_quality_mean_macro, 4),
                "language_quality_mean_micro": round(language_quality_mean_micro, 4),
                "length_mean_macro": round(length_mean_macro, 4),
                "length_mean_micro": round(length_mean_micro, 4),
                "total_turns": total_turns,
                "lq_expected_evaluations": lq_expected_turns_total,
                "lq_evaluations": language_quality_evaluations_total,
                "lq_failed_evaluations": lq_failed_evaluations_total,
            },
        },
        "missing_test_ids": missing_ids,
        "error_cases": error_cases,
        "zero_todo_cases": zero_todo_cases,
        "cases": per_case,
    }


def score_responses_file(
    responses_path: Path,
    output_path: Path,
    cases_path: Optional[Path] = None,
    score_mode: str = DEFAULT_SCORE_MODE,
) -> dict[str, Any]:
    """End-to-end: read responses → score → write ``output_path`` → return report dict."""
    records = load_records(responses_path)
    per_case = score_records(records, score_mode=score_mode)
    expected_ids = load_expected_ids(cases_path) if cases_path and cases_path.exists() else []
    report = build_score_report(
        per_case,
        responses_path,
        cases_path,
        expected_ids,
        score_mode=score_mode,
    )
    validate_agentic_score_report(report)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


__all__ = [
    "DEFAULT_METRIC_NAME",
    "DEFAULT_METRIC_DEFINITION",
    "DEFAULT_SCORE_MODE",
    "load_records",
    "test_id_of",
    "score_record",
    "score_records",
    "load_expected_ids",
    "build_score_report",
    "score_responses_file",
]
