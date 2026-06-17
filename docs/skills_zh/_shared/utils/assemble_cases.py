#!/usr/bin/env python3
r"""Assemble SubagentCaseDrafts into validated AgenticCaseRecord JSONL.

Core pipeline for the test-case-generator assembly step.

Key responsibilities:
1. Load characters.jsonl, seeds, and style
2. For each draft: fix plan format → assemble case → validate → complexity check
3. Write passing cases to output JSONL, failing cases to errors.jsonl

Usage as library:
    from skills._shared.utils.assemble_cases import assemble_batch
    result = assemble_batch(drafts, characters_dict, seeds_list, style_cfg)
    # result["passing"] → list[dict], result["failing"] → list[dict]

Usage as CLI:
    python skills/_shared/utils/assemble_cases.py \
        --characters artifacts/.../characters.jsonl \
        --seeds artifacts/.../seeds/xianxia_roleplay.json \
        --drafts artifacts/.../drafts/ \
        --output artifacts/.../cases.jsonl
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

try:
    from .fix_test_plan_format import fix_test_plan_format
    from .check_plan_complexity_match import check_plan_match
except ImportError:  # Allow `python skills/_shared/utils/assemble_cases.py ...`.
    from fix_test_plan_format import fix_test_plan_format
    from check_plan_complexity_match import check_plan_match


REQUIRED_CHAPTERS_6 = (
    "####Character Name and Profile",
    "####Speaking Style",
    "####Personality Traits",
    "####Specific Behavior Patterns",
    "####Abilities and Knowledge Boundaries",
    "####Speaking Examples",
)
REQUIRED_CHAPTERS_7 = REQUIRED_CHAPTERS_6 + ("####Current Relationship with Player",)
FORBIDDEN_USER_WORDS = frozenset(["test", "observe", "validate", "evaluate"])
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


def _validate_base_chapters_intact(original: str, assembled: str) -> list[str]:
    """Verify that the 6 base chapters are untouched by relation append."""
    errors: list[str] = []
    if not assembled.startswith(original.rstrip()):
        errors.append("Base chapters were modified: assembled prompt does not start with original text")
    return errors


def _validate_agentic_case(record: dict[str, Any]) -> list[str]:
    """Validate a complete AgenticCaseRecord against schema."""
    errors: list[str] = []
    required_keys = [
        "id", "source", "category",
        "character_system_prompt", "user_system_prompt",
        "first_user_message", "first_assistant_message",
        "metadata",
    ]
    for key in required_keys:
        val = record.get(key)
        if val is None or val == "":
            errors.append(f"Missing or empty field: {key}")

    if record.get("category") != "roleplay":
        errors.append(f"Invalid category value: {record.get('category')!r}")

    metadata = record.get("metadata", {})
    if not isinstance(metadata, dict):
        errors.append("metadata is not a dict")
    else:
        for mk in ("prebuilt_test_plan",):
            if mk not in metadata:
                errors.append(f"metadata missing key: {mk}")
        plan = metadata.get("prebuilt_test_plan", [])
        if not isinstance(plan, list) or len(plan) == 0:
            errors.append("prebuilt_test_plan is empty or not a list")
        else:
            errors.extend(_validate_memory_todo(plan))

    fum = record.get("first_user_message", "")
    if not (4 <= len(fum) <= 30):
        errors.append(f"first_user_message length out of range ({len(fum)} chars)")

    for field in ("character_system_prompt", "user_system_prompt", "first_user_message", "first_assistant_message"):
        val = record.get(field, "")
        if "{{" in val or "}}" in val:
            errors.append(f"{field} contains unreplaced template placeholders")

    csp = record.get("character_system_prompt", "")
    for ch in REQUIRED_CHAPTERS_7:
        if ch not in csp:
            errors.append(f"character_system_prompt missing chapter: {ch}")

    usp = record.get("user_system_prompt", "")
    for ch in ("## User Identity", "## Speaking Style", "## Relationship with roleplay character", "## Current Scene", "## Intent / Goal"):
        if ch not in usp:
            errors.append(f"user_system_prompt missing chapter: {ch}")
    goal = usp.split("## Intent / Goal")
    if len(goal) > 1:
        for w in FORBIDDEN_USER_WORDS:
            if w in goal[1].lower():
                errors.append(f"Intent / Goal contains forbidden word: {w}")

    for w in FORBIDDEN_USER_WORDS:
        if w in fum.lower():
            errors.append(f"first_user_message contains forbidden word: {w}")

    return errors


def _validate_memory_todo(plan: list[Any]) -> list[str]:
    """Validate the reserved single-fact short-term-memory todo."""
    errors: list[str] = []
    matches = [idx for idx, item in enumerate(plan) if isinstance(item, dict) and item.get("id") == MEMORY_TODO_ID]
    if len(matches) != 1:
        errors.append(f"prebuilt_test_plan must contain exactly one {MEMORY_TODO_ID}; found {len(matches)}")
        return errors

    idx = matches[0]
    if idx != len(plan) - 1:
        errors.append(f"{MEMORY_TODO_ID} must be the last prebuilt_test_plan item")

    item = plan[idx]
    if not isinstance(item, dict):
        errors.append(f"prebuilt_test_plan[{idx}] is not a dict")
        return errors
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

    note = str(item.get("note") or "")
    for token in ("Unique recall point", "Conflict check"):
        if token not in note:
            errors.append(f"{MEMORY_TODO_ID}.note missing {token}")
    return errors


def assemble_case(
    draft: dict[str, Any],
    characters_dict: dict[str, dict[str, Any]],
    seed: dict[str, Any],
    suite_name: str,
    source_files: list[str],
) -> dict[str, Any] | None:
    """Assemble a single AgenticCaseRecord from draft + character + seed.

    Args:
        draft: SubagentCaseDraft with relation_section, user_system_prompt, etc.
        characters_dict: Pre-loaded character records keyed by character_id
        seed: The full SeedRecord
        suite_name: Name for metadata.agentic_full_suite
        source_files: List of file names for metadata.agentic_source_files

    Returns:
        Complete AgenticCaseRecord dict, or None if assembly failed critically.
    """
    char_id = draft["character_id"]
    character = characters_dict.get(char_id)
    if character is None:
        print(f"  ✗ {seed.get('seed_id')}: character_id '{char_id}' not found in characters_dict")
        return None

    base_prompt = character["system_prompt"]
    relation_section = draft.get("relation_section", "")
    character_system_prompt = base_prompt.rstrip() + "\n\n####Current Relationship with Player\n" + relation_section

    chunk_errors = _validate_base_chapters_intact(base_prompt, character_system_prompt)
    if chunk_errors:
        print(f"  ✗ {seed.get('seed_id')}: base chapters corrupted: {chunk_errors}")
        return None

    raw_plan = draft.get("prebuilt_test_plan", [])
    fixed_plan = fix_test_plan_format(raw_plan)

    case: dict[str, Any] = {
        "id": f"mt_{char_id}_roleplay",
        "source": "original",
        "category": "roleplay",
        "character_system_prompt": character_system_prompt,
        "user_system_prompt": draft.get("user_system_prompt", ""),
        "first_user_message": draft.get("first_user_message", ""),
        "first_assistant_message": draft.get("first_assistant_message", ""),
        "metadata": {
            "agentic_source_files": source_files,
            "agentic_full_suite": suite_name,
            "seed_id": seed.get("seed_id", draft.get("seed_id", "")),
            "injected_style_id": draft.get("injected_style_id", "default"),
            "injected_style_name": draft.get("injected_style_name", "Default"),
            "prebuilt_test_plan": fixed_plan,
        },
    }
    return case


def assemble_batch(
    drafts: list[dict[str, Any]],
    characters_dict: dict[str, dict[str, Any]],
    seeds: list[dict[str, Any]],
    suite_name: str = "default",
    source_files: list[str] | None = None,
    *,
    verbose: bool = True,
) -> dict[str, Any]:
    """Process a batch of drafts through the full assembly pipeline.

    Args:
        drafts: List of SubagentCaseDraft dicts
        characters_dict: character_id → CharacterRecord mapping
        seeds: Full seeds list (used for seed lookup)
        suite_name: metadata.agentic_full_suite value
        source_files: metadata.agentic_source_files value
        verbose: Print per-case status

    Returns:
        dict with keys: passing(list), failing(list), total, pass_count, fail_count
    """
    if source_files is None:
        source_files = ["seeds/default.json"]

    seeds_by_id: dict[str, dict[str, Any]] = {s["seed_id"]: s for s in seeds}

    passing: list[dict[str, Any]] = []
    failing: list[dict[str, Any]] = []

    for i, draft in enumerate(drafts):
        seed_id = draft.get("seed_id", f"draft_{i}")
        seed = seeds_by_id.get(seed_id, {})
        char_id = draft.get("character_id", "???")

        case = assemble_case(draft, characters_dict, seed, suite_name, source_files)
        if case is None:
            failing.append({"seed_id": seed_id, "character_id": char_id, "errors": ["assembly failed (character not found or chapters corrupted)"]})
            if verbose:
                print(f"  [{i+1}/{len(drafts)}] {seed_id} ✗ (assembly failed)")
            continue

        errors = _validate_agentic_case(case)
        if errors:
            failing.append({"seed_id": seed_id, "character_id": char_id, "errors": errors})
            if verbose:
                print(f"  [{i+1}/{len(drafts)}] {seed_id} ✗ ({len(errors)} validation errors)")
                for e in errors[:3]:
                    print(f"      {e}")
            continue

        plan_len = len(case["metadata"]["prebuilt_test_plan"])
        complexity = check_plan_match(case["character_system_prompt"], case["metadata"]["prebuilt_test_plan"])
        if complexity["status"] == "fail":
            failing.append({"seed_id": seed_id, "character_id": char_id, "errors": [complexity["message"]]})
            if verbose:
                print(f"  [{i+1}/{len(drafts)}] {seed_id} ✗ (plan={plan_len}, complexity FAIL: {complexity['message'][:80]})")
            continue
        elif complexity["status"] == "warn":
            case["_complexity_warning"] = complexity["message"]
            if verbose:
                print(f"  [{i+1}/{len(drafts)}] {seed_id} ⚠ (plan={plan_len}, complexity WARN)")
        passing.append(case)

        if verbose and complexity["status"] == "pass":
            print(f"  [{i+1}/{len(drafts)}] {seed_id} ✓ (plan={plan_len})")

    return {
        "passing": passing,
        "failing": failing,
        "total": len(drafts),
        "pass_count": len(passing),
        "fail_count": len(failing),
    }


def main() -> None:
    """CLI entry point."""
    import argparse
    import glob

    parser = argparse.ArgumentParser(
        description="Assemble SubagentCaseDrafts into AgenticCaseRecord JSONL"
    )
    parser.add_argument("--characters", required=True, help="characters.jsonl file")
    parser.add_argument("--seeds", required=True, help="seeds JSON file")
    parser.add_argument("--drafts", required=True, help="Directory with draft JSON files")
    parser.add_argument("--output", required=True, help="Output JSONL file")
    parser.add_argument("--errors-output", help="Errors output JSON file")
    parser.add_argument("--suite-name", default="default", help="Suite name for metadata")
    parser.add_argument("--quiet", action="store_true", help="Suppress per-case output")
    args = parser.parse_args()

    # Load characters
    characters_dict: dict[str, dict[str, Any]] = {}
    with open(args.characters, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                char = json.loads(line)
                characters_dict[char["character_id"]] = char

    # Load seeds
    with open(args.seeds, "r", encoding="utf-8") as f:
        seeds = json.load(f)

    # Load drafts
    draft_files = sorted(glob.glob(os.path.join(args.drafts, "*.json")))
    drafts: list[dict[str, Any]] = []
    for fp in draft_files:
        with open(fp, "r", encoding="utf-8") as f:
            draft = json.load(f)
            drafts.append(draft)

    source_files = [os.path.basename(args.seeds)]

    result = assemble_batch(
        drafts,
        characters_dict,
        seeds,
        suite_name=args.suite_name,
        source_files=source_files,
        verbose=not args.quiet,
    )

    with open(args.output, "w", encoding="utf-8") as f:
        for case in result["passing"]:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")

    print(f"\nDone: {result['pass_count']}/{result['total']} cases written to {args.output}")

    if result["failing"] and args.errors_output:
        with open(args.errors_output, "w", encoding="utf-8") as f:
            json.dump(result["failing"], f, ensure_ascii=False, indent=2)
        print(f"  {result['fail_count']} failures written to {args.errors_output}")


if __name__ == "__main__":
    main()
