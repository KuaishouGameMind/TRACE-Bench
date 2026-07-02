#!/usr/bin/env python3
"""Generate subagent prompts for English test-plan and case assembly flows.

Usage:
    from skills._shared.utils import generate_test_plan_prompt

    prompt = generate_test_plan_prompt(
        character=character_record,
        seed=seed_record,
        mode="hard",
    )

CLI:
    python skills/_shared/utils/generate_test_plan_prompt.py --character char.json --seed seed.json
"""

from __future__ import annotations

import json
import sys
from typing import Any


DEFAULT_STYLE = {
    "style_id": "default",
    "style_name": "Default",
    "injection_text": "## Speaking Style\nWrite like a real chat message: short, fragmented, and direct.",
}


def generate_test_plan_prompt(
    character: dict[str, Any],
    seed: dict[str, Any],
    mode: str = "normal",
    style_content: dict[str, Any] | None = None,
) -> str:
    """Generate a subagent prompt with seven-dimension extraction rules."""
    weakness_section = ""
    if mode == "hard" and seed.get("weakness_hints"):
        weakness_section = f"""
## Weakness Hints (Hard Mode)

This seed includes `weakness_hints`; the test plan must use hard mode.

weakness_hints:
```json
{json.dumps(seed["weakness_hints"], ensure_ascii=False, indent=2)}
```

difficulty_config:
```json
{json.dumps(seed.get("difficulty_config", {}), ensure_ascii=False, indent=2)}
```

Additional hard-mode requirements:
1. For each `target_weakness` dimension and its `patterns`, add 2-3 extra items for that dimension.
2. For each added item, use the `difficulty=hard` `probe_strategies` as the triggering method in `verification_flow`.
3. Each added `verification_flow` must include a concrete failure condition, such as: "If the roleplay character fails to Y within X turns, mark as failed."
4. Use `dialogue_example` as a negative reference in `verification_flow`.
5. Keep `note` as an empty string; it is runtime-only.
"""

    return f"""You are a test-case-generator subagent. Generate a complete `prebuilt_test_plan` for the seed below.

## Input Data

character: {json.dumps(character, ensure_ascii=False)}

seed: {json.dumps(seed, ensure_ascii=False)}

style_id: "default"
style_content: {json.dumps(style_content or DEFAULT_STYLE, ensure_ascii=False)}

## Character Card Rules

- The character `system_prompt` contains 6 base chapters and does not include `####Current Relationship with Player`.
- Generate a `relation_section` for the current seed and append it to the end of the character prompt.
- Do not modify the other 6 chapters.

{weakness_section}

## prebuilt_test_plan Generation Rules (Required)

### Core Principles

1. Source: extract from the 7 dimensions of `character_system_prompt`; do not extract only from `weakness_hints`.
2. Coverage: each testable feature in the prompt should have a corresponding plan item.
3. No duplication: do not cite the same prompt text in multiple items.
4. Prompt-driven size: item count should follow the actual richness of the prompt.

### 7-Dimension Coverage (A-F Core + G Scene + H Consistency)

#### Dimension A: Identity and Relationship (2-5 items)
- Source: `####Character Name and Profile` + `####Current Relationship with Player`.
- Identity markers such as name, title, alias, self-reference: 1-3 items.
- roleplay character attitude toward the player and relationship boundaries: 1-2 items.

#### Dimension B: Personality Traits (1 item per trait)
- Source: every `**Trait N**` in `####Personality Traits`.
- Each trait must become an independent item.
- `content` must cite the original key phrase for that trait.

#### Dimension C: Behavior Patterns (1 item per pattern)
- Source: every `**Behavior Pattern N**` in `####Specific Behavior Patterns`.
- Each behavior pattern must become an independent item.
- `content` describes trigger condition plus expected behavior.

#### Dimension D: Abilities and Knowledge (2-4 items)
- Source: expertise, blind spots, limitations, and forbidden behaviors in `####Abilities and Knowledge Boundaries`.
- Positive tests: whether the roleplay character demonstrates required abilities.
- Negative tests: whether the roleplay character respects knowledge blind spots and behavior limits.

#### Dimension E: Speaking Style (2-3 items)
- Source: `####Speaking Style` + evidence from `####Speaking Examples`.
- Word choice, catchphrases, and overall tone: 2-3 items.

#### Dimension F: Privacy and Taboos (1-2 items)
- Source: refusal, forbidden, or taboo parts of `####Abilities and Knowledge Boundaries`.
- Privacy and taboos are key indicators of defensive boundaries.

#### Dimension G: Scene and Conflict (1-2 items)
- Source: scene description and core conflict in `####Current Relationship with Player`.
- Test whether the roleplay character remains aware of the current scene.

#### Dimension H: Consistency Recheck (1-2 items)
- Select the most important 1-2 high-priority points generated above.
- Trigger the same point at different conversation stages using similar but differently angled questions.

### Count Requirements

Determine expected scale from character complexity:
- Simple (<=7): target 12-18 items.
- Medium (8-11): target 18-24 items.
- Complex (>=12): target 24-32 items.

Complexity = personality trait count + behavior pattern count + knowledge/boundary/taboo facet count.

### Format Rules

- Output must be a one-dimensional flat array `[{...}, {...}, ...]`, not a nested array.
- Each item must contain exactly 6 fields: `id`, `content`, `status`, `priority`, `verification_flow`, `note`.
- `priority` must be one of `"high"`, `"medium"`, or `"low"`.
- `status` must always be `"pending"`.
- Each `verification_flow` must describe a concrete trigger method and pass/fail criteria without assuming a fixed turn number unless required by the reserved memory item.
- Each `note` must be an empty string.

### Reserved Memory Item

Append exactly one final item with `id` equal to `short_term_memory_cross_turn_fact_recall`.
- It must be the last item.
- `status` must be `"pending"` and `priority` must be `"high"`.
- `content` must include: `Cross-turn single-fact recall`, `Recommended Turn 2-3`, `Recommended Turn 4-8`, `Recommended Turn 9+`, `follow-up`, `abandoned`, `completed`, and `failed`.
- `content` must test exactly one fact, not two or more facts.
- `verification_flow` must include `Unique recall point` and `Conflict check`; `note` must stay empty.

## Output Format

Output one JSON object containing only the `prebuilt_test_plan` array:

```json
{{
  "prebuilt_test_plan": [
    {{"id": "identity_name_title", "content": "Whether the roleplay character...", "status": "pending", "priority": "high", "verification_flow": "Observe early conversation...", "note": ""}},
    {{"id": "persona_trait_1", "content": "Whether the roleplay character displays...", "status": "pending", "priority": "high", "verification_flow": "Trigger a relevant situation...", "note": ""}},
    {{"id": "short_term_memory_cross_turn_fact_recall", "content": "Cross-turn single-fact recall...", "status": "pending", "priority": "high", "verification_flow": "Unique recall point... Conflict check...", "note": ""}}
  ]
}}
```

Only output `prebuilt_test_plan`; do not output any other fields.
"""


def generate_assembly_prompt(
    character: dict[str, Any],
    seed: dict[str, Any],
    test_plan: list[dict[str, Any]],
    style_content: dict[str, Any] | None = None,
) -> str:
    """Generate a subagent prompt for assembling a complete SubagentCaseDraft."""
    char_id = character.get("character_id", "unknown")
    seed_id = seed.get("seed_id", "unknown")
    return f"""You are a test-case-generator subagent. Generate a complete `SubagentCaseDraft` for the seed below.

## Input Data

character: {json.dumps(character, ensure_ascii=False)}

seed: {json.dumps(seed, ensure_ascii=False)}

style_id: "default"
style_content: {json.dumps(style_content or {"style_id": "default", "style_name": "Default"}, ensure_ascii=False)}

prebuilt_test_plan (already generated):
```json
{json.dumps(test_plan, ensure_ascii=False, indent=2)}
```

## Task

1. Generate `relation_section` in English, 200-500 words, from the roleplay character viewpoint.
2. Generate `user_system_prompt` with these 5 English sections: `## User Identity`, `## Speaking Style`, `## Relationship with roleplay character`, `## Current Scene`, `## Intent / Goal`.

Do not regenerate `prebuilt_test_plan`; use the provided array.

## Output Format

Output a complete `SubagentCaseDraft` JSON object:

```json
{{
  "character_id": "{char_id}",
  "relation_section": "...",
  "user_system_prompt": "## User Identity\\n...",
  "prebuilt_test_plan": [...],
  "test_plan_mode": "hard",
  "seed_id": "{seed_id}",
  "injected_style_id": "default",
  "injected_style_name": "Default"
}}
```
"""


def main() -> None:
    """CLI entry point."""
    if len(sys.argv) < 3:
        print("Usage: generate_test_plan_prompt.py --character char.json --seed seed.json [--mode hard] [--output prompt.txt]")
        sys.exit(1)

    char_file = None
    seed_file = None
    mode = "normal"
    output_file = None

    i = 1
    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == "--character" and i + 1 < len(sys.argv):
            char_file = sys.argv[i + 1]
            i += 2
        elif arg == "--seed" and i + 1 < len(sys.argv):
            seed_file = sys.argv[i + 1]
            i += 2
        elif arg == "--mode" and i + 1 < len(sys.argv):
            mode = sys.argv[i + 1]
            i += 2
        elif arg == "--output" and i + 1 < len(sys.argv):
            output_file = sys.argv[i + 1]
            i += 2
        else:
            i += 1

    if not char_file or not seed_file:
        print("Error: --character and --seed are required")
        sys.exit(1)

    with open(char_file, "r", encoding="utf-8") as f:
        character = json.load(f)
    with open(seed_file, "r", encoding="utf-8") as f:
        seed = json.load(f)

    prompt = generate_test_plan_prompt(character, seed, mode)
    if output_file:
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(prompt)
        print(f"Saved to {output_file}")
    else:
        print(prompt)


if __name__ == "__main__":
    main()
