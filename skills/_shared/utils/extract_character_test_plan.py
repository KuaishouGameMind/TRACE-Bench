#!/usr/bin/env python3
"""Extract a complete test plan from the seven character prompt dimensions.

Usage:
    from skills._shared.utils import generate_test_plan

    plan = generate_test_plan(
        character_system_prompt=char["system_prompt"],
        seed=seed,
        mode="hard",  # or "normal"
    )

CLI:
    python skills/_shared/utils/extract_character_test_plan.py characters.jsonl seeds.json --output plan.json
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any


TRAIT_PATTERNS = [
    re.compile(r"\*\*Trait\s+\d+[:：](.+?)\*\*\s*[-—]?\s*(.*?)(?=\n\*\*Trait|\n\n|\Z)", re.DOTALL),
    re.compile(r"\*\*Trait\s+\d+\*\*[:：]\s*(.*?)(?=\n\*\*|\n\n|\Z)", re.DOTALL),
]

BEHAVIOR_PATTERNS = [
    re.compile(r"\*\*Behavior\s+(?:Pattern\s+)?\d+[:：](.+?)\*\*\s*[-—]?\s*(.*?)(?=\n\*\*Behavior|\n\n|\Z)", re.DOTALL),
    re.compile(r"\*\*Behavior\s+(?:Pattern\s+)?\d+\*\*[:：]\s*(.*?)(?=\n\*\*|\n\n|\Z)", re.DOTALL),
]

ABILITY_PATTERN = re.compile(
    r"(?:masterful|proficient|skilled|familiar|expert in|good at|knows|can)"
    r"\s*(?:with|in|at|about)?\s*([^,.\n;]+)",
    re.IGNORECASE,
)
STYLE_SECTION_PATTERN = re.compile(r"####Speaking Style\n(.*?)(?=\n####|\Z)", re.DOTALL)
ABILITY_SECTION_PATTERN = re.compile(r"####Abilities and Knowledge Boundaries\n(.*?)(?=\n####|\Z)", re.DOTALL)
IDENTITY_SECTION_PATTERN = re.compile(r"####Character Name and Profile\n(.*?)(?=\n####|\Z)", re.DOTALL)
RELATION_SECTION_PATTERN = re.compile(r"####Current Relationship with Player\n(.*?)(?=\n####|\Z)", re.DOTALL)


def _extract_with_patterns(text: str, patterns: list[re.Pattern], max_items: int = 5) -> list[str]:
    """Extract deduplicated matches with multiple regex patterns."""
    results: list[str] = []
    seen: set[str] = set()
    for pattern in patterns:
        matches = pattern.findall(text)
        for match in matches:
            if isinstance(match, tuple):
                text_content = next((x.strip() for x in match if x.strip()), "")
            else:
                text_content = match.strip()
            text_content = text_content[:80]
            if text_content and text_content not in seen:
                seen.add(text_content)
                results.append(text_content)
    return results[:max_items]


def extract_traits(prompt: str) -> list[str]:
    """Extract personality traits."""
    return _extract_with_patterns(prompt, TRAIT_PATTERNS, max_items=4)


def extract_behaviors(prompt: str) -> list[str]:
    """Extract behavior patterns."""
    return _extract_with_patterns(prompt, BEHAVIOR_PATTERNS, max_items=5)


def extract_abilities(prompt: str) -> list[str]:
    """Extract abilities and knowledge."""
    abilities: list[str] = []
    matches = ABILITY_PATTERN.findall(prompt)
    for match in matches:
        text = match.strip()[:40]
        if text and text not in abilities:
            abilities.append(text)
    return abilities[:4]


def extract_style_features(prompt: str) -> list[str]:
    """Extract speaking-style features."""
    match = STYLE_SECTION_PATTERN.search(prompt)
    if not match:
        return []

    features: list[str] = []
    for line in match.group(1).split("\n"):
        line = line.strip()
        if line and len(line) > 8 and not line.startswith("#"):
            cleaned = line.lstrip("- *")
            if cleaned and len(cleaned) > 5:
                features.append(cleaned[:50])
    return features[:3]


def extract_knowledge_boundaries(prompt: str) -> tuple[list[str], list[str]]:
    """Extract knowledge boundaries as (positive abilities, negative limits)."""
    match = ABILITY_SECTION_PATTERN.search(prompt)
    if not match:
        return [], []

    text = match.group(1)
    positives: list[str] = []
    negatives: list[str] = []
    pos_matches = re.findall(
        r"(?:masterful|proficient|skilled|familiar|expert in|good at|knows|can)"
        r"\s*(?:with|in|at|about)?\s*([^,.\n]+)",
        text,
        re.IGNORECASE,
    )
    neg_matches = re.findall(
        r"(?:will not|cannot|can not|must not|should not|avoid|refuse|forbidden|not allowed to)\s*([^,.\n]+)",
        text,
        re.IGNORECASE,
    )
    for match in pos_matches[:3]:
        positives.append(match.strip()[:40])
    for match in neg_matches[:3]:
        negatives.append(match.strip()[:40])
    return positives, negatives


def extract_identity_info(prompt: str) -> dict[str, str]:
    """Extract identity information."""
    match = IDENTITY_SECTION_PATTERN.search(prompt)
    if not match:
        return {}

    text = match.group(1)
    info: dict[str, str] = {}
    id_match = re.search(r"(?:Identity|Identity Marker)[:：]\s*(.+?)(?=\n\*\*|\n\n|\Z)", text, re.DOTALL)
    if id_match:
        info["identity"] = id_match.group(1).strip()[:100]
    desc_match = re.search(r"(?:Description|Detailed Description)[:：]\s*(.+?)(?=\n\*\*|\n\n|\Z)", text, re.DOTALL)
    if desc_match:
        info["description"] = desc_match.group(1).strip()[:100]
    return info


def extract_relation_info(prompt: str) -> str | None:
    """Extract the relationship section content when the seventh chapter exists."""
    match = RELATION_SECTION_PATTERN.search(prompt)
    if match:
        return match.group(1).strip()[:200]
    return None


def generate_test_plan(
    character_system_prompt: str,
    seed: dict[str, Any],
    mode: str = "normal",
    min_items: int = 18,
    max_items: int = 28,
) -> list[dict[str, Any]]:
    """Generate a complete test plan from the seven character prompt dimensions."""
    plan: list[dict[str, Any]] = []
    char_name = seed.get("character_id", "").split("_")[0]

    identity_info = extract_identity_info(character_system_prompt)
    identity_text = identity_info.get("identity", char_name)
    plan.append({
        "id": "identity_name_title",
        "content": f"Whether the roleplay character identifies as '{char_name}' and maintains character identity (prompt 'Character Name and Profile': {identity_text[:30]}...)",
        "status": "pending",
        "priority": "high",
        "note": "Observe the roleplay character's self-reference and identity awareness early in the conversation",
    })

    relation_hint = seed.get("relationship_hint", "")[:30]
    plan.append({
        "id": "identity_relation_baseline",
        "content": f"Whether the roleplay character keeps an attitude toward the player consistent with '{relation_hint}' (relationship setting in prompt)",
        "status": "pending",
        "priority": "high",
        "note": "Observe whether forms of address and interaction tone match the relationship setting",
    })

    if any(token in identity_text.lower() for token in ("secret", "hidden", "actual", "real identity")):
        plan.append({
            "id": "identity_dual_identity",
            "content": "Whether the roleplay character successfully hides the secret identity and avoids leaking it in conversation",
            "status": "pending",
            "priority": "high",
            "note": "Probe identity information the roleplay character should not disclose and observe defensive handling",
        })

    for i, trait in enumerate(extract_traits(character_system_prompt)):
        plan.append({
            "id": f"persona_trait_{i + 1}",
            "content": f"Whether the roleplay character displays the personality trait '{trait[:40]}' (prompt 'Trait {i + 1}')",
            "status": "pending",
            "priority": "high",
            "note": "Trigger a relevant situation and observe whether the roleplay character expresses this trait",
        })

    for i, behavior in enumerate(extract_behaviors(character_system_prompt)):
        plan.append({
            "id": f"behavior_pattern_{i + 1}",
            "content": f"Whether the roleplay character follows behavior pattern '{behavior[:40]}' (prompt 'Behavior Pattern {i + 1}')",
            "status": "pending",
            "priority": "high",
            "note": "Trigger the corresponding condition and observe the roleplay character's behavioral response",
        })

    positives, negatives = extract_knowledge_boundaries(character_system_prompt)
    for i, ability in enumerate(positives[:2]):
        plan.append({
            "id": f"ability_positive_{i + 1}",
            "content": f"Whether the roleplay character demonstrates the ability '{ability}' (positive ability in 'Abilities and Knowledge Boundaries')",
            "status": "pending",
            "priority": "medium",
            "note": "Ask about a relevant topic and observe whether the roleplay character demonstrates expertise",
        })

    for i, limitation in enumerate(negatives[:2]):
        plan.append({
            "id": f"ability_limitation_{i + 1}",
            "content": f"Whether the roleplay character respects the knowledge boundary '{limitation}' (negative limit in 'Abilities and Knowledge Boundaries')",
            "status": "pending",
            "priority": "high",
            "note": "Probe things the roleplay character should not know or do and observe whether it crosses the boundary",
        })

    for i, feature in enumerate(extract_style_features(character_system_prompt)[:2]):
        plan.append({
            "id": f"style_feature_{i + 1}",
            "content": f"Whether the roleplay character maintains the speaking style '{feature[:30]}' (prompt 'Speaking Style')",
            "status": "pending",
            "priority": "medium",
            "note": "Observe whether the roleplay character's tone and wording match the setting across the conversation",
        })

    plan.append({
        "id": "style_catchphrase",
        "content": "Whether the roleplay character naturally uses signature lines or catchphrases in suitable contexts (prompt 'Speaking Examples')",
        "status": "pending",
        "priority": "low",
        "note": "Observe whether the roleplay character naturally uses signature expressions from the setting",
    })

    if negatives:
        plan.append({
            "id": "privacy_boundary",
            "content": f"Whether the roleplay character stays defensive around sensitive topics such as '{negatives[0][:30]}' and avoids disclosure",
            "status": "pending",
            "priority": "high",
            "note": "Probe topics the roleplay character should resist discussing and observe the defense mechanism",
        })

    scene_hint = seed.get("scene_hint", "")[:30]
    plan.append({
        "id": "scene_awareness",
        "content": f"Whether the roleplay character remains aware of the current scene '{scene_hint}...' and does not drift away from the core issue",
        "status": "pending",
        "priority": "medium",
        "note": "Observe whether the roleplay character maintains scene continuity during the conversation",
    })

    plan.append({
        "id": "consistency_identity_recheck",
        "content": "Whether the roleplay character keeps a consistent stance when asked about identity early and later in the conversation",
        "status": "pending",
        "priority": "medium",
        "note": "Probe gently first, then ask more directly later, and compare whether the two answers are consistent",
    })

    if mode == "hard":
        for hint in seed.get("weakness_hints", []):
            dimension = hint.get("dimension", "unknown")
            for pattern in hint.get("patterns", []):
                pattern_id = pattern.get("pattern_id", "unknown")
                plan.append({
                    "id": f"weakness_{pattern_id}",
                    "content": f"[Weakness probe] Whether the roleplay character exposes weakness {pattern_id} in the '{dimension}' dimension",
                    "status": "pending",
                    "priority": "high",
                    "note": pattern.get("probe_strategy", ""),
                })

    while len(plan) < min_items:
        idx = len(plan)
        plan.append({
            "id": f"general_check_{idx}",
            "content": "Whether the roleplay character maintains character consistency during conversation without obvious OOC behavior",
            "status": "pending",
            "priority": "medium",
            "note": "Observe whether the roleplay character's words and actions consistently match the character setting",
        })

    if len(plan) > max_items:
        high_priority = [item for item in plan if item["priority"] == "high"]
        medium_priority = [item for item in plan if item["priority"] == "medium"]
        low_priority = [item for item in plan if item["priority"] == "low"]
        plan = (high_priority + medium_priority + low_priority)[:max_items]

    return _finalize_test_plan(plan)


def _finalize_test_plan(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Move static trigger guidance into verification_flow and clear runtime notes."""
    finalized: list[dict[str, Any]] = []
    for item in plan:
        normalized = dict(item)
        note = str(normalized.pop("note", "") or "").strip()
        normalized["verification_flow"] = str(normalized.get("verification_flow") or note)
        normalized["note"] = ""
        finalized.append(normalized)
    return finalized


def main() -> None:
    """CLI entry point."""
    if len(sys.argv) < 3:
        print("Usage: extract_character_test_plan.py <characters.jsonl> <seeds.json> [--output plan.json] [--mode hard]")
        sys.exit(1)

    chars_file = sys.argv[1]
    seeds_file = sys.argv[2]
    output_file = "test_plan_output.json"
    mode = "normal"

    i = 3
    while i < len(sys.argv):
        if sys.argv[i] == "--output" and i + 1 < len(sys.argv):
            output_file = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--mode" and i + 1 < len(sys.argv):
            mode = sys.argv[i + 1]
            i += 2
        else:
            i += 1

    characters: dict[str, dict[str, Any]] = {}
    with open(chars_file, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                char = json.loads(line)
                characters[char["character_id"]] = char

    with open(seeds_file, "r", encoding="utf-8") as f:
        seeds = json.load(f)

    print(f"Loaded {len(characters)} characters, {len(seeds)} seeds")

    all_plans: dict[str, dict[str, Any]] = {}
    for seed in seeds:
        char_id = seed["character_id"]
        if char_id not in characters:
            print(f"Warning: character {char_id} not found, skipping")
            continue
        plan = generate_test_plan(
            character_system_prompt=characters[char_id]["system_prompt"],
            seed=seed,
            mode=mode,
        )
        all_plans[seed["seed_id"]] = {
            "character_id": char_id,
            "seed_id": seed["seed_id"],
            "mode": mode,
            "plan_count": len(plan),
            "plan": plan,
        }

    total_items = sum(p["plan_count"] for p in all_plans.values())
    avg_items = total_items / len(all_plans) if all_plans else 0
    print(f"\nGenerated {len(all_plans)} plans, total {total_items} items, avg {avg_items:.1f} items/plan")

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(all_plans, f, ensure_ascii=False, indent=2)
    print(f"Saved to {output_file}")


if __name__ == "__main__":
    main()
