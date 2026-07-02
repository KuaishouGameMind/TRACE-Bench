#!/usr/bin/env python3
"""Validate external_prompt AgenticCaseRecord JSONL files.

This checker is intentionally narrower than assemble_cases.py: external prompt
cases are assembled by the agent because they may preserve arbitrary upstream
prompt formats, but the final JSONL still needs deterministic schema checks.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

try:
    from .fix_test_plan_format import fix_test_plan_format
except ImportError:  # Allow direct script execution.
    from fix_test_plan_format import fix_test_plan_format


USER_CHAPTERS = (
    "## User Identity",
    "## Speaking Style",
    "## Relationship with roleplay character",
    "## Current Scene",
    "## Intent / Goal",
)
FORBIDDEN_USER_WORDS = frozenset(["test", "observe", "validate", "evaluate"])
RELATION_TITLE = "####Current Relationship with Player"
PLAN_FIELDS = ("id", "content", "status", "priority", "verification_flow", "note")
PRIORITIES = frozenset(["high", "medium", "low"])
MEMORY_TODO_ID = "short_term_memory_cross_turn_fact_recall"
MEMORY_CONTENT_REQUIRED = (
    "Cross-turn single-fact recall",
    "Recommended Turn 2-3",
    "Recommended Turn 4-8",
    "Recommended Turn 9+",
    "follow-up",
    "abandoned",
    "completed",
    "failed",
)
MEMORY_CONTENT_BANNED = ("at least 2", "at least two", "①", "②", "③", "④", "any two", "two or more")


def raw_prompt_hash(raw_prompt: str) -> str:
    """Return the canonical sha256 marker used in external_prompt metadata."""
    digest = hashlib.sha256(raw_prompt.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def _is_empty(value: Any) -> bool:
    return value is None or value == ""


def _validate_user_prompt(text: str) -> list[str]:
    errors: list[str] = []
    for chapter in USER_CHAPTERS:
        if chapter not in text:
            errors.append(f"user_system_prompt missing chapter: {chapter}")
    goal = text.split("## Intent / Goal", 1)
    if len(goal) > 1:
        for word in FORBIDDEN_USER_WORDS:
            if word in goal[1].lower():
                errors.append(f"Intent / Goal contains forbidden word: {word}")
    return errors


def _validate_plan(plan: Any) -> tuple[list[dict[str, str]], list[str]]:
    errors: list[str] = []
    fixed = fix_test_plan_format(plan)
    if not fixed:
        return fixed, ["metadata.prebuilt_test_plan is empty or cannot be repaired into list[TestPlanItem]"]

    for idx, item in enumerate(fixed):
        keys = set(item.keys())
        if keys != set(PLAN_FIELDS):
            errors.append(f"prebuilt_test_plan[{idx}] fields do not equal {PLAN_FIELDS}: {sorted(keys)}")
        for field in PLAN_FIELDS:
            if field != "note" and _is_empty(item.get(field)):
                errors.append(f"prebuilt_test_plan[{idx}] missing or empty field: {field}")
        if item.get("status") != "pending":
            errors.append(f"prebuilt_test_plan[{idx}].status must be pending")
        if item.get("priority") not in PRIORITIES:
            errors.append(f"prebuilt_test_plan[{idx}].priority invalid: {item.get('priority')!r}")
        if not str(item.get("verification_flow") or "").strip():
            errors.append(f"prebuilt_test_plan[{idx}].verification_flow must be non-empty")
        if str(item.get("note") or "").strip():
            errors.append(f"prebuilt_test_plan[{idx}].note must be empty in generated benchmark data")
    errors.extend(_validate_memory_todo(fixed))
    return fixed, errors


def _validate_memory_todo(plan: list[dict[str, str]]) -> list[str]:
    """Validate the reserved single-fact short-term-memory todo."""
    errors: list[str] = []
    matches = [idx for idx, item in enumerate(plan) if item.get("id") == MEMORY_TODO_ID]
    if len(matches) != 1:
        errors.append(f"prebuilt_test_plan must contain exactly one {MEMORY_TODO_ID}; found {len(matches)}")
        return errors

    idx = matches[0]
    if idx != len(plan) - 1:
        errors.append(f"{MEMORY_TODO_ID} must be the last prebuilt_test_plan item")

    item = plan[idx]
    if item.get("status") != "pending":
        errors.append(f"{MEMORY_TODO_ID}.status must be pending")
    if item.get("priority") != "high":
        errors.append(f"{MEMORY_TODO_ID}.priority must be high")

    content = str(item.get("content") or "")
    missing = [token for token in MEMORY_CONTENT_REQUIRED if token not in content]
    if missing:
        errors.append(f"{MEMORY_TODO_ID}.content missing required fragments: {missing}")
    banned = [token for token in MEMORY_CONTENT_BANNED if token in content]
    if banned:
        errors.append(f"{MEMORY_TODO_ID}.content appears to request multi-fact recall; banned fragments: {banned}")

    verification_flow = str(item.get("verification_flow") or "")
    for token in ("Unique recall point", "Conflict check"):
        if token not in verification_flow:
            errors.append(f"{MEMORY_TODO_ID}.verification_flow missing {token}")

    note = str(item.get("note") or "")
    if note.strip():
        errors.append(f"{MEMORY_TODO_ID}.note must be empty in generated benchmark data")
    return errors


def validate_external_case(record: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Validate one external_prompt AgenticCaseRecord.

    Returns (errors, normalized_record). The normalized record only changes
    metadata.prebuilt_test_plan via fix_test_plan_format().
    """
    errors: list[str] = []
    normalized = dict(record)

    required = (
        "id",
        "source",
        "category",
        "character_system_prompt",
        "user_system_prompt",
        "metadata",
    )
    for key in required:
        if _is_empty(record.get(key)):
            errors.append(f"Missing or empty field: {key}")

    if record.get("category") != "roleplay":
        errors.append(f"category must be roleplay, got {record.get('category')!r}")

    for field in ("character_system_prompt", "user_system_prompt"):
        value = str(record.get(field) or "")
        if "{{" in value or "}}" in value:
            errors.append(f"{field} contains unreplaced template placeholders")

    csp = str(record.get("character_system_prompt") or "")
    if RELATION_TITLE not in csp:
        errors.append(f"character_system_prompt missing {RELATION_TITLE}")
    elif csp.count(RELATION_TITLE) != 1:
        errors.append(f"character_system_prompt contains {RELATION_TITLE} {csp.count(RELATION_TITLE)} times; expected once")

    user_prompt = str(record.get("user_system_prompt") or "")
    errors.extend(_validate_user_prompt(user_prompt))

    metadata = record.get("metadata")
    if not isinstance(metadata, dict):
        errors.append("metadata is not a dict")
        return errors, normalized

    external = metadata.get("external_prompt")
    if not isinstance(external, dict):
        errors.append("metadata.external_prompt is missing or not a dict")
        external = {}
    if external.get("source_mode") != "external_prompt":
        errors.append("metadata.external_prompt.source_mode must be external_prompt")

    mode = external.get("mode") or record.get("mode") or "prompt_preserving"
    if mode not in ("prompt_preserving", "canonicalized"):
        errors.append(f"external prompt mode invalid: {mode!r}")

    raw_prompt = external.get("raw_character_prompt") or record.get("raw_character_prompt")
    if raw_prompt is not None:
        raw_prompt = str(raw_prompt)
        expected_hash = raw_prompt_hash(raw_prompt)
        actual_hash = external.get("raw_prompt_hash")
        if actual_hash and actual_hash != expected_hash:
            errors.append("metadata.external_prompt.raw_prompt_hash does not match raw_character_prompt")
        if mode == "prompt_preserving" and raw_prompt and raw_prompt not in csp:
            errors.append("character_system_prompt does not fully contain raw_character_prompt in prompt_preserving mode")
    elif not external.get("raw_prompt_hash"):
        errors.append("metadata.external_prompt missing raw_character_prompt or raw_prompt_hash")

    fixed_plan, plan_errors = _validate_plan(metadata.get("prebuilt_test_plan"))
    errors.extend(plan_errors)
    normalized_metadata = dict(metadata)
    normalized_metadata["prebuilt_test_plan"] = fixed_plan
    normalized["metadata"] = normalized_metadata

    return errors, normalized


def validate_external_cases(records: list[dict[str, Any]]) -> dict[str, Any]:
    passing: list[dict[str, Any]] = []
    failing: list[dict[str, Any]] = []
    for idx, record in enumerate(records):
        errors, normalized = validate_external_case(record)
        if errors:
            failing.append({
                "index": idx,
                "id": record.get("id", f"line_{idx + 1}"),
                "errors": errors,
            })
        else:
            passing.append(normalized)
    return {
        "passing": passing,
        "failing": failing,
        "total": len(records),
        "pass_count": len(passing),
        "fail_count": len(failing),
    }


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError(f"{path}: line {line_no} must be a JSON object")
        records.append(item)
    return records


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Validate external_prompt AgenticCaseRecord JSONL")
    parser.add_argument("input", help="External case JSONL file")
    parser.add_argument("--output", "-o", help="Write normalized passing JSONL")
    parser.add_argument("--errors-output", help="Write validation errors JSON")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print summary JSON")
    args = parser.parse_args()

    records = _load_jsonl(Path(args.input))
    result = validate_external_cases(records)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            for record in result["passing"]:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

    if args.errors_output:
        with open(args.errors_output, "w", encoding="utf-8") as f:
            json.dump(result["failing"], f, ensure_ascii=False, indent=2)

    summary = {
        "total": result["total"],
        "pass_count": result["pass_count"],
        "fail_count": result["fail_count"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2 if args.pretty else None))
    for item in result["failing"][:10]:
        print(f"[FAIL] {item['id']}: {len(item['errors'])} errors", file=sys.stderr)
        for err in item["errors"][:5]:
            print(f"  - {err}", file=sys.stderr)

    sys.exit(0 if result["fail_count"] == 0 else 1)


if __name__ == "__main__":
    main()
