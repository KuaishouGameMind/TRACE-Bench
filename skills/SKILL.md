---
name: skills
description: Use when navigating the roleplay character evaluation framework skills data pipeline, choosing between metadata-factory, test-case-generator, prebuilt-test-plan, external-prompt-test-plan, and hard-character-factory.
---

# skills/ - Entry Point

> Progressive disclosure: this file is the entry point. Details live in each subdirectory's `SKILL.md`.

Chinese-language skill docs are in `docs/skills_zh/`. Structure, schemas, validation literals, reserved ids, source/mode values, routing, and behavior are equivalent across all skill docs.

## Five Skills in One Sentence

| Skill | Purpose | Load File |
|-------|---------|-----------|
| **metadata-factory** | Design character records and seed data from a world setting, including `--hard-seeds` mode | `skills/metadata-factory/SKILL.md` |
| **prebuilt-test-plan** | Extract a structured synthetic test plan and append the short-term memory todo | `skills/prebuilt-test-plan/SKILL.md` |
| **external-prompt-test-plan** | Extract source-grounded todos from existing role cards, benchmark profiles, company prompts, or custom roleplay character prompts | `skills/external-prompt-test-plan/SKILL.md` |
| **test-case-generator** | Consume synthetic characters + seeds, or consume external prompts, and assemble complete agentic cases | `skills/test-case-generator/SKILL.md` |
| **hard-character-factory** | Analyze evaluation failures, abstract cross-character weaknesses, and design new hard character archetypes | `skills/hard-character-factory/SKILL.md` |

---

## Where to Start

```text
Have a world-setting or character requirement?
  -> metadata-factory -> characters.jsonl + seeds/*.json
        -> [validate_seeds.py] seed precheck
              -> test-case-generator synthetic route (subagent drafts)
                    -> [fix_test_plan_format.py] format repair
                          -> [assemble_cases.py] assembly + validation + complexity + memory todo checks
                                -> agentic cases JSONL
                                      -> evaluation framework run-agentic
                                            -> hard-character-factory -> HardCharacterSeed[]
                                                  -> metadata-factory --hard-seeds -> hard characters + seeds
                                                        -> test-case-generator -> harder cases, closing the loop

Already have a character prompt and only need a test plan?
  -> internal seven-chapter prompt: prebuilt-test-plan
  -> generic role card / benchmark profile / company prompt: external-prompt-test-plan

Already have a character prompt and need a complete agentic case?
  -> test-case-generator(source_mode="external_prompt")
        -> external-prompt-test-plan -> source-grounded todos + final short-term memory todo
              -> [validate_external_cases.py] external schema + plan + memory todo checks
```

---

## Read Before Running Any Skill

**Read `skills/_shared/SKILL.md` first.** It defines input routing, schemas, validation rules, external prompt behavior, and generation requirements.

---

## Mandatory Rules

### 1. Isolate Batch Generation with Subagents

Batch generation for characters, cases, external cases, or hard cases must use subagents. Never generate multiple units sequentially in the same context.

### 2. Route by `source_mode`

`source_mode="synthetic"` uses `metadata-factory -> test-case-generator -> prebuilt-test-plan`. `source_mode="external_prompt"` uses the test-case-generator external branch and must call `external-prompt-test-plan`; it must not call `prebuilt-test-plan` or require the raw prompt to pass synthetic six/seven-chapter validation.

### 3. Pass Only Minimal Data to Each Subagent

Each subagent receives only the data needed for one unit, such as one seed, one character concept, one external prompt, or one `HardCharacterSeed`.

### 4. Keep README in Sync

After changing any `SKILL.md`, template, reference file, world setting, style file, or validation route, update `skills/README.md`.

---

## Common Mistakes

| Mistake | Correct Practice |
|---------|------------------|
| Generating multiple characters or cases in the main agent context | Start one isolated subagent per unit |
| synthetic test-case-generator regenerates a character prompt | It must consume `characters.jsonl` and only append `#### Current Relationship with the Player` |
| synthetic test-case-generator runs without `characters.jsonl` | `characters.jsonl` is required for `source_mode="synthetic"` and matched by `character_id` |
| A seed carries `weakness_hints` but the plan uses normal mode | Non-empty `weakness_hints` requires prebuilt-test-plan `mode="hard"` |
| external_prompt flow calls prebuilt-test-plan | It must call `external-prompt-test-plan` |
| Existing benchmark profiles are forced into the internal seven-chapter format | External prompt mode defaults to `prompt_preserving` |
| Raw prompt is rewritten in `prompt_preserving` mode | Preserve the raw prompt; only add or reconcile the current relationship/scene section |
| Short-term memory todo is missing or duplicated | Every `prebuilt_test_plan` must end with exactly one `short_term_memory_cross_turn_fact_recall` |
| external_prompt cases are passed through `assemble_cases.py` | Write external JSONL directly, then run `validate_external_cases.py` |

---

## Quick Reference

- Input routing and External Prompt mode: `skills/_shared/SKILL.md` sections 0 and E.
- Schema definitions: `skills/_shared/SKILL.md` section 1.
- Validation rules: `skills/_shared/SKILL.md` section 2.
- Short-term memory todo rules: `skills/_shared/SKILL.md` section 3.3.
- Speaking-style variants: `skills/_shared/styles/`.
- World-setting templates: `skills/_shared/world_settings/`.
- Complete examples: `skills/_shared/reference/`.
- Hardened scripts: `skills/_shared/utils/`, especially `assemble_cases.py` for synthetic and `validate_external_cases.py` for external_prompt.
