#!/usr/bin/env python3
"""Fix TestPlan format issues: nested→flat, field normalization, priority mapping.

Handles the most common failure modes of subagent-generated test plans:

1. Nested structure: [{"dimension":"A","items":[...]}, ...] → flat [{...}, {...}]
2. Priority mapping: "P0"/"critical"→"high", "P1"→"medium", "P2"→"low", int→map
3. Missing fields: generates id/content from available fields, adds defaults
4. Extra fields: strips to exactly 6 fields (id/content/status/priority/verification_flow/note)
5. Non-list input: wraps single dict or treats list-of-lists

This script is intentionally importable and CLI-callable.
"""

from __future__ import annotations

import json
import sys
from typing import Any


PRIORITY_MAP: dict[str, str] = {
    "high": "high", "p0": "high", "critical": "high",
    "medium": "medium", "mid": "medium", "p1": "medium",
    "low": "low", "p2": "low",
}
PRIORITY_NUM_MAP: dict[int, str] = {0: "high", 1: "high", 2: "medium", 3: "low"}

FIXED_FIELDS = ("id", "content", "status", "priority", "verification_flow", "note")
DIMENSION_ID_PREFIX: dict[str, str] = {
    "a": "identity", "b": "persona", "c": "behavior",
    "d": "ability", "e": "style", "f": "privacy", "g": "scene",
}


def normalize_priority(raw: Any) -> str:
    """Convert any priority representation to 'high'/'medium'/'low'."""
    if isinstance(raw, int):
        return PRIORITY_NUM_MAP.get(raw, "medium")
    if isinstance(raw, str):
        return PRIORITY_MAP.get(raw.strip().lower(), "medium")
    return "medium"


def _derive_id(item: dict[str, Any], index: int) -> str:
    """Derive a reasonable id from available fields."""
    if item.get("test_id"):
        return item["test_id"]
    if item.get("id"):
        return item["id"]
    dim = item.get("dimension", "")
    desc = item.get("description", item.get("content", ""))
    if dim:
        return f"{dim}_{index}"
    if desc:
        return f"item_{index}"
    return f"item_{index}"


def _derive_content(item: dict[str, Any]) -> str:
    """Derive content from available fields."""
    if item.get("content"):
        return item["content"]
    if item.get("description"):
        return item["description"]
    if item.get("test_method"):
        return f"{item.get('dimension','')}: {item['test_method'][:80]}"
    dim = item.get("dimension", "")
    expected = item.get("expected_behavior", item.get("expected", ""))
    check = item.get("check_points", "")
    parts = [p for p in [dim, expected, check] if p]
    return " | ".join(parts) if parts else ""


def _derive_verification_flow(item: dict[str, Any]) -> str:
    if item.get("verification_flow"):
        return str(item["verification_flow"])
    if item.get("note"):
        return str(item["note"])
    if item.get("expected_behavior") or item.get("expected"):
        return str(item.get("expected_behavior") or item.get("expected", ""))
    if item.get("check_points"):
        pts = item["check_points"]
        if isinstance(pts, list):
            return "; ".join(str(x) for x in pts[:3])
        return str(pts)[:100]
    if item.get("test_method"):
        return str(item["test_method"][:100])
    return ""


def _derive_note(item: dict[str, Any]) -> str:
    return ""


def _normalize_item(item: dict[str, Any], index: int = 0) -> dict[str, str]:
    """Normalize a single test plan item to the canonical 6-field format."""
    return {
        "id": _derive_id(item, index),
        "content": _derive_content(item),
        "status": "pending",
        "priority": normalize_priority(item.get("priority", item.get("weight", ""))),
        "verification_flow": _derive_verification_flow(item),
        "note": _derive_note(item),
    }


def _is_nested(plan: list[Any]) -> bool:
    """Check if plan is a nested structure (items grouped by dimension)."""
    return any(
        isinstance(item, dict) and "items" in item
        for item in plan
    )


def _flatten_nested(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flatten a nested plan into a flat list."""
    flat: list[dict[str, Any]] = []
    dim_label_map: dict[str, str] = {}
    for group in plan:
        if not isinstance(group, dict):
            continue
        dim_label = group.get("dimension", "")
        items = group.get("items", [])
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict):
                if "dimension" not in item and dim_label:
                    item["dimension"] = dim_label
                flat.append(item)
            elif isinstance(item, str):
                flat.append({"dimension": dim_label, "content": item})
    return flat


def fix_test_plan_format(raw: Any) -> list[dict[str, str]]:
    """Main entry point: fix any test plan format to canonical flat list.

    Args:
        raw: Any input - nested list, flat list, list-of-lists, single dict, string.

    Returns:
        List of normalized test plan items, each with exactly 6 fields.
    """
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return []

    if isinstance(raw, dict):
        raw = [raw]

    if not isinstance(raw, list):
        return []

    if not raw:
        return []

    # Check for deeply nested lists
    if all(isinstance(item, list) for item in raw):
        flat_items: list[dict[str, Any]] = []
        for sub in raw:
            if isinstance(sub, list):
                flat_items.extend(sub)
        raw = flat_items

    # Flatten nested dimension→items structure
    if _is_nested(raw):
        raw = _flatten_nested(raw)

    # Normalize each item
    fixed: list[dict[str, str]] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        normalized = _normalize_item(item, i)
        if normalized["content"]:
            fixed.append(normalized)

    return fixed


def main() -> None:
    """CLI: read JSON from stdin or file, output fixed plan."""
    import argparse
    parser = argparse.ArgumentParser(description="Fix test plan format")
    parser.add_argument("input", nargs="?", help="Input file (stdin if omitted)")
    parser.add_argument("--output", "-o", help="Output file (stdout if omitted)")
    parser.add_argument("--stats", action="store_true", help="Print stats after fixing")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print output")
    args = parser.parse_args()

    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            raw = json.load(f)
    else:
        raw = json.load(sys.stdin)

    fixed = fix_test_plan_format(raw)

    output = json.dumps(fixed, ensure_ascii=False, indent=2 if args.pretty else None)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output)
            f.write("\n")
    else:
        print(output)

    if args.stats:
        priorities = {}
        for item in fixed:
            p = item["priority"]
            priorities[p] = priorities.get(p, 0) + 1
        dims = set()
        for item in fixed:
            prefix = item["id"].split("_")[0]
            dims.add(prefix)
        print(f"\nStats: {len(fixed)} items, dims={sorted(dims)}, priorities={priorities}", file=sys.stderr)


if __name__ == "__main__":
    main()
