#!/usr/bin/env python3
"""Validate seed records before feeding them to test-case-generator.

Checks:
- seed_id uniqueness
- character_id exists in characters dictionary
- All hint fields are non-empty
- No forbidden words in hints (测试/观察/验证/评测)
- weakness_hints + difficulty_config structural integrity (if present)
"""

from __future__ import annotations

import json
import sys
from typing import Any


FORBIDDEN_WORDS = frozenset(["测试", "观察", "验证", "评测"])
REQUIRED_FIELDS = ("seed_id", "character_id", "user_name", "relationship_hint", "scene_hint", "goal_hint")
HINT_FIELDS = ("relationship_hint", "scene_hint", "goal_hint")


def validate_seed_record(seed: dict[str, Any], valid_character_ids: set[str] | None = None) -> list[str]:
    """Validate a single seed record. Returns list of error strings.

    Args:
        seed: The seed dict to validate
        valid_character_ids: Optional set of known character_ids to check against
    """
    errors: list[str] = []
    sid = seed.get("seed_id", "unknown")

    for field in REQUIRED_FIELDS:
        if field not in seed:
            errors.append(f"{sid}: missing required field '{field}'")
        elif not seed[field] or not isinstance(seed[field], str):
            errors.append(f"{sid}: field '{field}' is empty or non-string")
        elif len(seed[field].strip()) < 2:
            errors.append(f"{sid}: field '{field}' too short ({len(seed[field])!r})")

    if valid_character_ids is not None and seed.get("character_id") not in valid_character_ids:
        errors.append(f"{sid}: character_id '{seed.get('character_id')}' not found in character roster")

    for hint_key in HINT_FIELDS:
        hint = seed.get(hint_key, "")
        for word in FORBIDDEN_WORDS:
            if word in hint:
                errors.append(f"{sid}: forbidden word '{word}' found in {hint_key}")

    weakness_hints = seed.get("weakness_hints")
    if weakness_hints is not None:
        if not isinstance(weakness_hints, list):
            errors.append(f"{sid}: weakness_hints must be a list")
        else:
            for i, wh in enumerate(weakness_hints):
                if not isinstance(wh, dict):
                    errors.append(f"{sid}: weakness_hints[{i}] is not a dict")
                    continue
                if "dimension" not in wh:
                    errors.append(f"{sid}: weakness_hints[{i}] missing 'dimension'")
                if "patterns" not in wh:
                    errors.append(f"{sid}: weakness_hints[{i}] missing 'patterns'")

    difficulty_config = seed.get("difficulty_config")
    if difficulty_config is not None:
        if not isinstance(difficulty_config, dict):
            errors.append(f"{sid}: difficulty_config must be a dict")

    return errors


def validate_seeds(
    seeds: list[dict[str, Any]],
    valid_character_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Validate a list of seeds. Returns summary dict.

    Returns:
        dict with keys: count, errors(by seed_id), duplicate_ids, ok_count
    """
    result: dict[str, Any] = {
        "count": len(seeds),
        "errors": {},
        "duplicate_ids": [],
        "ok_count": 0,
    }

    seed_ids: list[str] = []
    for seed in seeds:
        sid = seed.get("seed_id", "unknown")
        if sid in seed_ids:
            result["duplicate_ids"].append(sid)
        seed_ids.append(sid)

        errs = validate_seed_record(seed, valid_character_ids)
        if errs:
            result["errors"][sid] = errs
        else:
            result["ok_count"] += 1

    return result


def main() -> None:
    """CLI: read seeds JSON, validate, output report."""
    import argparse
    parser = argparse.ArgumentParser(description="Validate seed records")
    parser.add_argument("seeds", help="Path to seeds JSON file")
    parser.add_argument("--characters", help="Path to characters.jsonl for cross-check")
    parser.add_argument("--output", "-o", help="Output JSON report")
    args = parser.parse_args()

    with open(args.seeds, "r", encoding="utf-8") as f:
        seeds = json.load(f)
    if not isinstance(seeds, list):
        print("ERROR: seeds file must contain a JSON array", file=sys.stderr)
        sys.exit(1)

    character_ids: set[str] | None = None
    if args.characters:
        character_ids = set()
        with open(args.characters, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    char = json.loads(line)
                    character_ids.add(char["character_id"])

    result = validate_seeds(seeds, character_ids)

    total_errs = sum(len(e) for e in result["errors"].values()) + len(result["duplicate_ids"])
    print(f"Seeds: {result['count']} total, {result['ok_count']} ok, {len(result['errors'])} with errors")

    if result["duplicate_ids"]:
        print(f"  Duplicates: {result['duplicate_ids']}")

    for sid, errs in result["errors"].items():
        for e in errs:
            print(f"  [{sid}] {e}")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

    sys.exit(0 if total_errs == 0 else 1)


if __name__ == "__main__":
    main()
