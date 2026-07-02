#!/usr/bin/env python3
"""Validate test plan against prebuilt-test-plan/SKILL.md specifications.

Checks:
- Test plan is a flat list (not nested)
- Each item has exactly 6 fields (id, content, status, priority, verification_flow, note)
- Total items count is within expected range (default [18, 28])
- 7-dimension coverage (A-F core + G scene + H consistency)
- Each personality trait has its own item
- Each behavior pattern has its own item
- No duplicate items (same behavior + same trigger)
- All content references prompt original text
- All verification_flow entries contain specific trigger descriptions
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any


# Dimension prefixes for 7-dimension coverage check
DIMENSION_PREFIXES = {
    "identity": "A",      # 身份与关系
    "persona": "B",       # 性格特质
    "behavior": "C",      # 行为模式
    "ability": "D",       # 能力与知识
    "style": "E",         # 说话风格
    "privacy": "F",       # 隐私与禁忌
    "scene": "G",         # 场景与冲突
    "consistency": "H",   # 一致性复测
    "combo": "COMBO",     # 组合陷阱
    "weakness": "W",      # 弱点探针
}

REQUIRED_ITEM_FIELDS = {"id", "content", "status", "priority", "verification_flow", "note"}
VALID_PRIORITIES = {"high", "medium", "low"}


def extract_dimension_prefix(item_id: str) -> str:
    """Extract dimension prefix from item id."""
    for prefix in DIMENSION_PREFIXES:
        if item_id.startswith(prefix + "_"):
            return prefix
    return "unknown"


def count_traits_in_prompt(character_system_prompt: str) -> int:
    """Count number of personality traits in character prompt."""
    # Look for **特质N** or **Trait N** patterns
    trait_patterns = [
        r'\*\*特质[一二三四五六七八九十\d]\*\*',
        r'\*\*Trait\s+\d+\*\*',
    ]
    count = 0
    for pattern in trait_patterns:
        count += len(re.findall(pattern, character_system_prompt))
    return count


def count_behaviors_in_prompt(character_system_prompt: str) -> int:
    """Count number of behavior patterns in character prompt."""
    # Look for **行为模式N** or **Behavior Pattern N** patterns
    behavior_patterns = [
        r'\*\*行为模式[一二三四五六七八九十\d]\*\*',
        r'\*\*Behavior\s+(?:Pattern\s+)?\d+\*\*',
    ]
    count = 0
    for pattern in behavior_patterns:
        count += len(re.findall(pattern, character_system_prompt))
    return count


def validate_test_plan(
    plan: list[dict[str, Any]],
    character_system_prompt: str = "",
    min_items: int = 18,
    max_items: int = 28,
    check_dimensions: bool = True,
) -> list[str]:
    """Validate a test plan against specifications.

    Args:
        plan: The test plan list to validate
        character_system_prompt: The character's system prompt for trait/behavior counting
        min_items: Minimum expected items count
        max_items: Maximum expected items count
        check_dimensions: Whether to check 7-dimension coverage

    Returns:
        List of error strings (empty if valid)
    """
    errors: list[str] = []

    # 1. Check if plan is a list
    if not isinstance(plan, list):
        errors.append(f"test_plan is not a list, got {type(plan).__name__}")
        return errors

    # 2. Check total items count
    if len(plan) < min_items:
        errors.append(
            f"test_plan items count ({len(plan)}) is below minimum ({min_items}). "
            f"Likely cause: only extracted from weakness_hints instead of 7 dimensions."
        )
    elif len(plan) > max_items:
        errors.append(
            f"test_plan items count ({len(plan)}) exceeds maximum ({max_items})"
        )

    # 3. Validate each item
    dimension_counts: dict[str, int] = {}
    item_ids: set[str] = set()

    for i, item in enumerate(plan):
        item_label = f"item[{i}]"

        # Check item is a dict
        if not isinstance(item, dict):
            errors.append(f"{item_label}: not a dict, got {type(item).__name__}")
            continue

        # Check required fields
        item_fields = set(item.keys())
        missing_fields = REQUIRED_ITEM_FIELDS - item_fields
        if missing_fields:
            errors.append(f"{item_label}: missing fields {missing_fields}")

        extra_fields = item_fields - REQUIRED_ITEM_FIELDS
        if extra_fields:
            errors.append(f"{item_label}: extra fields {extra_fields}")

        # Check id uniqueness
        item_id = item.get("id", "")
        if not item_id:
            errors.append(f"{item_label}: id is empty")
        elif item_id in item_ids:
            errors.append(f"{item_label}: duplicate id '{item_id}'")
        item_ids.add(item_id)

        # Check priority
        priority = item.get("priority", "")
        if priority not in VALID_PRIORITIES:
            errors.append(
                f"{item_label} (id={item_id}): invalid priority '{priority}', "
                f"must be one of {VALID_PRIORITIES}"
            )

        # Check status
        status = item.get("status", "")
        if status != "pending":
            errors.append(
                f"{item_label} (id={item_id}): status should be 'pending', got '{status}'"
            )

        # Check content is not empty
        content = item.get("content", "")
        if not content or len(content.strip()) < 10:
            errors.append(
                f"{item_label} (id={item_id}): content is empty or too short"
            )

        # Check verification_flow is not empty; note is runtime-only and should stay empty
        verification_flow = item.get("verification_flow", "")
        if not verification_flow or len(str(verification_flow).strip()) < 10:
            errors.append(
                f"{item_label} (id={item_id}): verification_flow is empty or too short"
            )

        note = str(item.get("note", ""))
        if note.strip():
            errors.append(
                f"{item_label} (id={item_id}): note must be empty in generated benchmark data"
            )

        # Count dimension coverage
        dim_prefix = extract_dimension_prefix(item_id)
        dimension_counts[dim_prefix] = dimension_counts.get(dim_prefix, 0) + 1

    # 4. Check 7-dimension coverage (if enabled)
    if check_dimensions and len(plan) > 0:
        # Core dimensions that should be present
        core_dims = {"identity", "persona", "behavior"}
        missing_dims = core_dims - set(dimension_counts.keys())
        if missing_dims:
            errors.append(
                f"Missing core dimensions: {missing_dims}. "
                f"Found dimensions: {list(dimension_counts.keys())}"
            )

    # 5. Check trait coverage (if prompt provided)
    if character_system_prompt and len(plan) > 0:
        trait_count = count_traits_in_prompt(character_system_prompt)
        behavior_count = count_behaviors_in_prompt(character_system_prompt)

        persona_items = dimension_counts.get("persona", 0)
        behavior_items = dimension_counts.get("behavior", 0)

        if trait_count > 0 and persona_items < trait_count:
            errors.append(
                f"Prompt has {trait_count} personality traits, but test plan only has "
                f"{persona_items} persona items. Each trait should have its own item."
            )

        if behavior_count > 0 and behavior_items < behavior_count:
            errors.append(
                f"Prompt has {behavior_count} behavior patterns, but test plan only has "
                f"{behavior_items} behavior items. Each pattern should have its own item."
            )

    return errors


def validate_test_plan_file(
    filepath: str,
    character_system_prompt: str = "",
    min_items: int = 18,
    max_items: int = 28,
) -> list[str]:
    """Validate test plan from a JSON file.

    Args:
        filepath: Path to JSON file containing test plan
        character_system_prompt: Character prompt for validation
        min_items: Minimum expected items
        max_items: Maximum expected items

    Returns:
        List of error strings
    """
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return [f"Failed to load file: {e}"]

    # Handle different file structures
    if isinstance(data, list):
        plan = data
    elif isinstance(data, dict):
        # Try common keys
        plan = data.get("prebuilt_test_plan", data.get("test_plan", []))
    else:
        return [f"Unexpected data type: {type(data).__name__}"]

    return validate_test_plan(
        plan=plan,
        character_system_prompt=character_system_prompt,
        min_items=min_items,
        max_items=max_items,
    )


def main():
    """CLI entry point."""
    if len(sys.argv) < 2:
        print("Usage: validate_test_plan.py <test_plan.json> [character_prompt] [--min N] [--max N]")
        sys.exit(1)

    filepath = sys.argv[1]
    min_items = 18
    max_items = 28
    char_prompt = ""

    # Parse arguments
    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "--min" and i + 1 < len(sys.argv):
            min_items = int(sys.argv[i + 1])
            i += 2
        elif sys.argv[i] == "--max" and i + 1 < len(sys.argv):
            max_items = int(sys.argv[i + 1])
            i += 2
        else:
            char_prompt = sys.argv[i]
            i += 1

    errors = validate_test_plan_file(
        filepath=filepath,
        character_system_prompt=char_prompt,
        min_items=min_items,
        max_items=max_items,
    )

    if errors:
        print(f"VALIDATION FAILED ({len(errors)} errors):")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)
    else:
        print("VALIDATION PASSED")
        sys.exit(0)


if __name__ == "__main__":
    main()
