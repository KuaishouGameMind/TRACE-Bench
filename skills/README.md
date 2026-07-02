# Skills - Data Pipeline Skill Collection

Five Coding Agent skills support existing role cards, public benchmark profiles, company system prompts, and custom roleplay character prompts. They use the agent's ReAct reasoning for flexible generation while keeping schemas, routing, provenance, and validation strict.

Chinese-language skill docs are in `docs/skills_zh/`.

## Directory

```text
skills/
├── AGENTS.md                          # Directory-specific rules
├── README.md                          # This file
├── SKILL.md                           # Entry point
├── _shared/
│   ├── SKILL.md                       # Shared schemas, routing, validation rules, assembly templates
│   ├── reference/                     # Complete reference datasets
│   ├── utils/                         # Hardened pipeline scripts
│   │   ├── validate_seeds.py
│   │   ├── validate_test_plan.py
│   │   ├── extract_character_test_plan.py
│   │   ├── save_subagent_drafts.py
│   │   ├── generate_test_plan_prompt.py
│   │   ├── fix_test_plan_format.py
│   │   ├── check_plan_complexity_match.py
│   │   ├── assemble_cases.py
│   │   └── validate_external_cases.py
│   ├── world_settings/                # 20 built-in world templates
│   └── styles/                        # 12 built-in user speaking styles
├── metadata-factory/
│   └── SKILL.md                       # Skill 1: world + characters + seeds
├── prebuilt-test-plan/
│   └── SKILL.md                       # Skill 2: synthetic test plan generator
├── external-prompt-test-plan/
│   └── SKILL.md                       # Skill 3: external prompt todo generator
├── test-case-generator/
│   ├── SKILL.md                       # Skill 4: case generator with synthetic + external_prompt routes
│   └── templates/
│       ├── character_system_prompt.md
│       └── user_system_prompt.md
└── hard-character-factory/
    ├── SKILL.md                       # Skill 5: hard character factory
    └── templates/
        ├── hard_character_report_template.html
        └── REPORT_DATA_CONTRACT.md
```

## Skill Overview

| Skill | Purpose | Inputs | Outputs |
|-------|---------|--------|---------|
| **metadata-factory** | Generate world setting, six-chapter character prompts, and seeds; supports `--hard-seeds` | `--world`, `--count`, optional `--hard-seeds` | `world_setting.md`, `characters.jsonl`, `seeds/*.json` with optional `weakness_hints` and `difficulty_config` |
| **prebuilt-test-plan** | Extract synthetic prompt test plans and append short-term memory todo | `character_system_prompt`, `user_system_prompt`, `mode`, optional `target_weakness` | Flat `list[TestPlanItem]`; final item is `short_term_memory_cross_turn_fact_recall` |
| **external-prompt-test-plan** | Extract source-grounded todos from existing role cards, benchmark profiles, company prompts, or custom prompts | `raw_character_prompt`, `character_system_prompt`, `relation_section`, `user_system_prompt`, `mode`, `dimension`, external provenance metadata | Flat `list[TestPlanItem]`; final item is `short_term_memory_cross_turn_fact_recall` |
| **test-case-generator** | Consume synthetic characters + seeds, or consume external prompts, then assemble agentic cases | synthetic: `characters.jsonl` + `seeds/*.json`; external_prompt: `ExternalPromptInput` | Agentic case JSONL with `metadata.prebuilt_test_plan` |
| **hard-character-factory** | Analyze failures, abstract weaknesses, and design new hard archetypes | `score.json`, `dialogue.jsonl`, threshold | `HardCharacterSeed[]`, analysis report, HTML report |

**Input route:** `source_mode="synthetic"` uses `metadata-factory -> test-case-generator -> prebuilt-test-plan`. `source_mode="external_prompt"` uses the `test-case-generator` external branch and must call `external-prompt-test-plan`. External prompt cases do not require the raw prompt to match the internal six/seven-chapter format.

**Synthetic data-flow change:** test-case-generator never regenerates character prompts. It consumes `CharacterRecord.system_prompt` from metadata-factory, appends `#### Current Relationship with the Player` at the end, and passes optional `weakness_hints` plus `difficulty_config` into hard-mode test-plan generation.

**External prompt behavior:** `prompt_preserving` is the default. It preserves the raw prompt without reordering, translating, rewriting, or adding unsupported character facts; it only adds or reconciles one current relationship/scene section so the agentic dialogue can start naturally. `canonicalized` is optional and may only reorganize facts explicitly present in the source.

**Short-term memory requirement:** every `metadata.prebuilt_test_plan` must end with exactly one item whose `id` is `short_term_memory_cross_turn_fact_recall`. It tests cross-turn recall of one user-injected external fact and is not counted as normal synthetic complexity coverage.

**TestPlanItem fields:** generated data uses six fields: `id`, `content`, `status`, `priority`, `verification_flow`, and `note`. `verification_flow` is the static trigger/pass-fail guide. `note` is runtime-only and must be `""` in generated benchmark data.

## Dependency Graph

```text
metadata-factory (--hard-seeds optional)
    |  HardCharacterSeed[] from hard-character-factory
    |  maps weakness_profile -> SeedRecord.weakness_hints
    |  passes difficulty_config -> SeedRecord.difficulty_config
    v
characters.jsonl + seeds/*.json -> test-case-generator synthetic route
                                      | append relationship chapter
                                      | call prebuilt-test-plan normal/hard
                                      v
                                  AgenticCaseRecord JSONL

existing role card / benchmark profile / company prompt
    v
ExternalPromptInput(source_mode="external_prompt")
    v
test-case-generator external_prompt route
    | prompt_preserving by default
    | generate/reconcile one relationship section
    | call external-prompt-test-plan
    | run validate_external_cases.py after JSONL write
    v
External AgenticCaseRecord JSONL

run-agentic evaluation
    v
score.json + dialogue.jsonl -> hard-character-factory -> HardCharacterSeed[]
```

## Interface Contracts

### metadata-factory -> test-case-generator synthetic

| Data | Field | Type | Notes |
|------|-------|------|-------|
| Character file | `characters.jsonl` | `CharacterRecord[]` | Required for `source_mode="synthetic"`; each row contains `character_id`, `name`, and a six-chapter `system_prompt` |
| Seed file | `seeds/<world>_roleplay.json` | `SeedRecord[]` | Required for `source_mode="synthetic"`; contains `character_id`, `user_name`, `relationship_hint`, `scene_hint`, `goal_hint`, optional `weakness_hints`, and optional `difficulty_config` |

### test-case-generator -> test-plan skills

| Route | Todo Skill | Validation |
|-------|------------|------------|
| `synthetic` | `prebuilt-test-plan`; use `mode="hard"` when `weakness_hints` is non-empty | `assemble_cases.py`, `check_plan_complexity_match.py`; both enforce the final short-term memory todo rules |
| `external_prompt` | `external-prompt-test-plan`; never `prebuilt-test-plan` | Write external JSONL directly, then run `validate_external_cases.py`; do not run synthetic seven-chapter or complexity validation |

### hard-character-factory -> metadata-factory

`hard_character_seeds.json` is a `HardCharacterSeed[]`. Each item contains `character_blueprint`, `weakness_profile`, `difficulty_config`, `seed_hints`, and `source`. In hard mode, `weakness_profile` must pass through to `SeedRecord.weakness_hints`, and `difficulty_config` must pass through unchanged.

## Hardened Utility Scripts

The main agent must use hardened scripts under `skills/_shared/utils/` when assembling or validating outputs.

| Script | Applies To | Purpose |
|--------|------------|---------|
| `validate_seeds.py` | synthetic | Validate seed uniqueness, character matching, forbidden words, and `weakness_hints` structure |
| `validate_test_plan.py` | synthetic plan drafts | Validate plan length, coverage, independent trait/behavior items, and item format |
| `extract_character_test_plan.py` | synthetic plan generation | Extract a complete test plan from the seven prompt dimensions instead of using only `weakness_hints` |
| `save_subagent_drafts.py` | synthetic drafts | Save one subagent `SubagentCaseDraft` per seed under `drafts/` |
| `generate_test_plan_prompt.py` | synthetic subagent launch | Generate a prompt containing seven-dimension extraction rules |
| `fix_test_plan_format.py` | plan drafts | Flatten nested plans, normalize priority, fill missing fields, and trim extra fields |
| `check_plan_complexity_match.py` | synthetic assembly | Check plan length against internal prompt complexity, excluding the final memory todo |
| `assemble_cases.py` | synthetic final assembly | Load, repair, assemble, validate, complexity-check, write JSONL, and emit errors; enforces final unique memory todo |
| `validate_external_cases.py` | external_prompt JSONL | Validate external schema, provenance metadata, relationship-section uniqueness, plan format, and final unique memory todo |

`assemble_cases.py` and `check_plan_complexity_match.py` are synthetic-only. `validate_external_cases.py` is external_prompt-only.

## Usage

```text
/load-skill skills/test-case-generator

synthetic route:
1. Read characters and seeds.
2. Launch one subagent per seed.
3. Repair and validate drafts.
4. Assemble with hardened scripts.

external_prompt route:
1. Read ExternalPromptInput records.
2. Launch one subagent per external prompt.
3. Preserve or canonicalize according to mode.
4. Generate source-grounded todos with external-prompt-test-plan.
5. Write JSONL and run validate_external_cases.py.
```

## Change Policy

Any skill change must update this README when it affects structure, inputs, outputs, paths, routing, validation, or data flow.
