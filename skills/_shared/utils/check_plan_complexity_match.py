#!/usr/bin/env python3
"""Validate that test plan item counts match character complexity targets.

Implements the complexity formula from prebuilt-test-plan SKILL.md Step 2:

    complexity = traits_count + behavior_patterns_count + knowledge_facets_count
    - simple (≤7):  target 12-18 items
    - medium (8-11): target 18-24 items
    - complex (≥12): target 24-32 items

Returns warnings when actual plan items fall below the lower bound.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any


MEMORY_TODO_ID = "short_term_memory_cross_turn_fact_recall"


def _count_traits(system_prompt: str) -> int:
    """Count **特质N** entries."""
    return len(re.findall(r'\*\*特质[一二三四五六七八九十]\d*\*\*', system_prompt))


def _count_behavior_patterns(system_prompt: str) -> int:
    """Count **行为模式N** entries."""
    return len(re.findall(r'\*\*行为模式[一二三四五六七八九十]\d*\*\*', system_prompt))


def _count_knowledge_facets(system_prompt: str) -> int:
    """Count knowledge/boundary/taboo facets.

    Heuristic: count lines starting with '擅长' or containing '不会'/'不可'/'绝不要' in
    knowledge section, plus standalone taboo patterns.
    """
    # Extract the knowledge boundary section
    kb_match = re.search(r'####能力与知识边界\n(.*?)(?=####|$)', system_prompt, re.DOTALL)
    if not kb_match:
        return 0
    kb_text = kb_match.group(1)

    count = 0
    # Explicit expertise mentions
    count += len(re.findall(r'擅长|精通|熟悉|了如指掌', kb_text))
    # Explicit restriction/boundary mentions
    count += len(re.findall(r'不会|不可以|不擅长|不X|绝不|拒绝|无法', kb_text))
    # Blind spot mentions
    count += len(re.findall(r'不了解|不懂|不知道|只有片面了解', kb_text))
    # Explicit taboo markers in any section
    taboo_match = re.search(r'但.*?不会.*?', system_prompt)
    if taboo_match:
        count += len(re.findall(r'不会(?:透露|教授|提起|将|让)', system_prompt))

    return count


def assess_character_complexity(system_prompt: str) -> dict[str, Any]:
    """Assess character complexity and return target plan range.

    Returns:
        dict with keys: traits, patterns, facets, total, level, min_items, max_items
    """
    traits = _count_traits(system_prompt)
    patterns = _count_behavior_patterns(system_prompt)
    facets = _count_knowledge_facets(system_prompt)
    total = traits + patterns + facets

    if total <= 7:
        level = "simple"
        min_items, max_items = 12, 18
    elif total <= 11:
        level = "medium"
        min_items, max_items = 18, 24
    else:
        level = "complex"
        min_items, max_items = 24, 32

    return {
        "traits": traits,
        "patterns": patterns,
        "facets": facets,
        "total": total,
        "level": level,
        "min_items": min_items,
        "max_items": max_items,
    }


def get_target_range(complexity: dict[str, Any]) -> tuple[int, int]:
    """Return (min, max) from complexity assessment."""
    return complexity["min_items"], complexity["max_items"]


def check_plan_match(
    system_prompt: str,
    plan: list[dict[str, Any]],
    warn_ratio: float = 0.7,
) -> dict[str, Any]:
    """Check if plan item count matches character complexity target.

    Args:
        system_prompt: The assembled character_system_prompt (7 chapters)
        plan: The prebuilt_test_plan list
        warn_ratio: Ratio of min_items below which to fail (default 0.7)

    Returns:
        dict with keys: complexity, actual, expected_min, status, message
    """
    complexity = assess_character_complexity(system_prompt)
    regular_plan = [item for item in plan if item.get("id") != MEMORY_TODO_ID]
    actual = len(regular_plan)
    expected_min = complexity["min_items"]

    if actual >= expected_min:
        status = "pass"
        message = f"{complexity['level']} character: {actual}/{expected_min} items (ok)"
    elif actual >= expected_min * warn_ratio:
        status = "warn"
        shortfall = expected_min - actual
        message = (
            f"{complexity['level']} character (traits={complexity['traits']}, "
            f"patterns={complexity['patterns']}, facets={complexity['facets']}): "
            f"only {actual} items, expected ≥ {expected_min} "
            f"(shortfall: {shortfall})"
        )
    else:
        status = "fail"
        shortfall = expected_min - actual
        message = (
            f"{complexity['level']} character (traits={complexity['traits']}, "
            f"patterns={complexity['patterns']}, facets={complexity['facets']}): "
            f"only {actual} items, expected ≥ {expected_min} "
            f"(severe shortfall: {shortfall}, ratio={actual/expected_min:.2f})"
        )

    return {
        "complexity": complexity,
        "actual": actual,
        "expected_min": expected_min,
        "status": status,
        "message": message,
    }


def check_batch_complexity(
    cases: list[dict[str, Any]],
    warn_ratio: float = 0.7,
) -> list[dict[str, Any]]:
    """Check all cases in a batch.

    Returns list of result dicts, filtered to only warn/fail results.
    """
    results = []
    for case in cases:
        csp = case.get("character_system_prompt", "")
        plan = case.get("metadata", {}).get("prebuilt_test_plan", [])
        if not csp or not plan:
            continue
        result = check_plan_match(csp, plan, warn_ratio)
        result["seed_id"] = case.get("seed_id", "unknown")
        result["character_id"] = case.get("character_id", "unknown")
        if result["status"] in ("warn", "fail"):
            results.append(result)
    return results


def main() -> None:
    """CLI: read case JSONL, check plan complexity for each case."""
    import argparse
    parser = argparse.ArgumentParser(
        description="Check test plan size matches character complexity"
    )
    parser.add_argument("input", nargs="?", help="Case JSONL file (stdin if omitted)")
    parser.add_argument("--output", "-o", help="Output JSON report")
    parser.add_argument("--warn-ratio", type=float, default=0.7,
                       help="Ratio of min_items below which to fail (default: 0.7)")
    args = parser.parse_args()

    cases: list[dict[str, Any]] = []
    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    cases.append(json.loads(line))
    else:
        text = sys.stdin.read()
        for line in text.strip().split("\n"):
            if line.strip():
                cases.append(json.loads(line))

    issues = check_batch_complexity(cases, args.warn_ratio)

    fails = [r for r in issues if r["status"] == "fail"]
    warns = [r for r in issues if r["status"] == "warn"]

    for r in fails:
        print(f"[FAIL] {r['seed_id']} ({r['character_id']}): {r['message']}")
    for r in warns:
        print(f"[WARN] {r['seed_id']} ({r['character_id']}): {r['message']}")

    ok_count = len(cases) - len(issues)
    print(f"\nSummary: {ok_count} pass, {len(warns)} warn, {len(fails)} fail (of {len(cases)} cases)")

    if args.output:
        report = {
            "pass_count": ok_count,
            "warn_count": len(warns),
            "fail_count": len(fails),
            "total_cases": len(cases),
            "details": issues,
        }
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)

    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
