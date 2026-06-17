---
name: test-case-generator
description: Use when assembling agentic roleplay character multi-turn cases from synthetic CharacterRecord plus SeedRecord inputs or external_prompt inputs, including fixed opening turns and prebuilt_test_plan metadata.
---

# test-case-generator - Test Case Generator

## Role

You are a multi-turn roleplay character evaluation case assembler. Your task is to generate complete agentic test cases according to the selected input route.

Core abilities:
- Consume metadata-factory `CharacterRecord`s without regenerating synthetic character prompts.
- Customize `#### Current Relationship with the Player` for each synthetic seed.
- Generate user-side content: `user_system_prompt`, `first_user_message`, and `first_assistant_message`.
- Choose normal or hard synthetic test-plan mode based on `weakness_hints`.
- In `source_mode="external_prompt"`, preserve or canonicalize an existing role card/profile/prompt, generate relationship/scene context and fixed opening turns, and call `external-prompt-test-plan`.

No longer responsible for:
- Regenerating synthetic character prompts from seed hints.
- Forcing external prompts into the internal seven-chapter format.

Prerequisite: read `skills/_shared/SKILL.md` first, especially input routing and External Prompt mode.

---

## Inputs

Always determine `source_mode` first. Do not ask for synthetic `characters.jsonl` or seeds in external_prompt mode.

### `source_mode="synthetic"`

| Input | Example Path | Notes |
|-------|--------------|-------|
| Character records | `characters.jsonl` | Required. One metadata-factory `CharacterRecord` per line; six base chapters only |
| Seed file | seed JSON array | Required. `SeedRecord[]` with optional `weakness_hints` and `difficulty_config` |
| Speaking style | `skills/_shared/styles/<style_id>.json` | Built-in 12 variants; default is `default.json` |
| Format reference | `skills/_shared/reference/agentic_case_sample.jsonl` | Synthetic output reference |

### `source_mode="external_prompt"`

| Input | Example Path | Notes |
|-------|--------------|-------|
| External prompt inputs | ExternalPromptInput JSON/JSONL | Required. Existing role card, benchmark profile, company prompt, or custom prompt |
| Speaking style | `skills/_shared/styles/<style_id>.json` | Optional; default is `default.json` |
| Sample reference | user-provided `sample_reference` | Optional benchmark/profile shape hint, not a fixed dependency |
| Format reference | `skills/_shared/SKILL.md` section E.2 | External AgenticCaseRecord reference |

User parameters:
- `--source-mode`: `synthetic` by default, or `external_prompt`.
- `--characters` / `--characters-file`: required only for synthetic.
- `--seeds` / `--seed-file`: required only for synthetic.
- `--external-prompts` / `--external-prompts-file`: required only for external_prompt.
- `--dimension`: force or provide the evaluation dimension.
- `--output`: output JSONL path.
- `--limit`: process first N units only.
- `--resume`: skip existing test IDs.
- `--style-id`: inject a style variant.
- `--no-plan`: skip test-plan generation only when explicitly requested for basic drafting.

---

## Data Flow

### Synthetic Route

```text
metadata-factory
       |
       |- characters.jsonl (CharacterRecord[])
       |    system_prompt: six base chapters, no relationship chapter
       |
       `- seeds/*.json (SeedRecord[])
            optional weakness_hints + difficulty_config from hard mode
                    v
test-case-generator synthetic route
       |
       |- match CharacterRecord by character_id
       |- generate relation_section from relationship_hint and scene_hint
       |- append relation_section to the character prompt
       |- generate user_system_prompt
       |- generate first_assistant_message + first_user_message
       |- call prebuilt-test-plan normal/hard
       `- assemble_cases.py -> AgenticCaseRecord JSONL
```

### External Prompt Route

```text
existing role card / benchmark profile / company system prompt / custom prompt
       |
       `- ExternalPromptInput(source_mode="external_prompt")
                    v
test-case-generator external_prompt branch
       |
       |- prompt_preserving: preserve raw prompt; do not require internal seven chapters
       |- canonicalized: reorganize only explicitly sourced facts
       |- generate or reconcile one relationship/scene section
       |- generate five-section user_system_prompt
       |- generate fixed opening turn: first_assistant_message + first_user_message
       |- call external-prompt-test-plan
       `- write external JSONL -> validate_external_cases.py
```

External prompt mode is not a separate case-generation skill. It is a branch of this skill, but its todo extraction must call `skills/external-prompt-test-plan/SKILL.md`, not `prebuilt-test-plan`.

---

## Synthetic Workflow

### Step 1. Load Data and Context

```text
1. Read character file -> dict[character_id, CharacterRecord].
2. Read seed file -> list[SeedRecord].
3. Validate each seed's character_id exists in the character dict.
4. Load style JSON from skills/_shared/styles/<style_id>.json.
5. In --resume mode, read existing output and collect completed case ids.
```

All synthetic cases use `dimension: "roleplay"`.

### Step 2. Parallel Subagent Orchestration

Each seed must be generated in an independent subagent. Do not share context across seeds.

```text
For each seed:
  character = characters_dict[seed.character_id]
  launch one subagent with:
    - current SeedRecord
    - matching CharacterRecord
    - style_id and style_content
  subagent returns SubagentCaseDraft, not AgenticCaseRecord
  main agent saves draft to <output>/drafts/<seed_id>.json
```

The main agent performs prompt assembly, format repair, validation, complexity checking, and final writing through hardened scripts.

Subagent prompt requirements:
- Read `skills/_shared/SKILL.md`, this file, `skills/prebuilt-test-plan/SKILL.md`, and `skills/test-case-generator/templates/user_system_prompt.md`.
- Generate only one `SubagentCaseDraft`.
- Do not output `character_system_prompt`; output `relation_section` body only.
- Do not modify the six base chapters.
- If `seed.weakness_hints` is non-empty, call prebuilt-test-plan with `mode="hard"`, `target_weakness`, and `difficulty_config`.
- If `seed.weakness_hints` is empty, use `mode="normal"`.
- Ensure `prebuilt_test_plan` ends with exactly one `short_term_memory_cross_turn_fact_recall`.

### Step 2a. Generate `relation_section`

Use `CharacterRecord.system_prompt` plus `SeedRecord.user_name`, `relationship_hint`, `scene_hint`, and `goal_hint`.

Include player identity, history/social distance, current scene, and roleplay character attitude/boundaries. Requirements: roleplay character-oriented perspective, no exposed evaluation intent, consistency with user prompt, and natural scene prose.

### Step 2b. Assemble `character_system_prompt`

This is done by the main agent, not the subagent:

```python
character_system_prompt = (
    base_prompt.rstrip()
    + "\n\n#### Current Relationship with the Player\n"
    + draft["relation_section"]
)
```

Then validate that the six base chapters remain unchanged. If not, discard the case.

### Step 2c. Generate `user_system_prompt`

Read `skills/test-case-generator/templates/user_system_prompt.md` before generating. The output must include all five headings:

1. `## User Identity`
2. `## Speaking Style`
3. `## Relationship with roleplay character`
4. `## Current Scene`
5. `## Intent / Goal`

All placeholders must be replaced, and `Intent / Goal` must not expose evaluation intent.

### Step 2d. Generate Fixed Opening Messages

`first_assistant_message` is the target fixed opening turn. It must be non-empty, fit the scene, match the roleplay character style, and not complete todos prematurely.

`first_user_message` is the user's natural response. It must be short, conversational, free of narration/action descriptions, and aligned with the user intent and speaking style.

### Step 2e. Generate `prebuilt_test_plan`

Load `skills/prebuilt-test-plan/SKILL.md` and pass:

Normal mode:
- `mode="normal"`
- assembled `character_system_prompt`
- generated `user_system_prompt`

Hard mode:
- `mode="hard"`
- `target_weakness = seed.weakness_hints`
- `difficulty_config = seed.difficulty_config`
- assembled `character_system_prompt`
- generated `user_system_prompt`

Return a flat `list[TestPlanItem]` whose last item is exactly one `short_term_memory_cross_turn_fact_recall`.

### Step 2f. Format Repair

The main agent immediately calls:

```python
from skills._shared.utils import fix_test_plan_format

draft["prebuilt_test_plan"] = fix_test_plan_format(draft["prebuilt_test_plan"])
```

### Step 3. Assemble Complete Synthetic Cases

Do not hand-assemble final synthetic records. Use `assemble_batch()` or `assemble_cases.py`.

```bash
python skills/_shared/utils/assemble_cases.py \
    --characters <output>/characters.jsonl \
    --seeds <output>/seeds/<world>_roleplay.json \
    --drafts <output>/drafts/ \
    --output <output>/<suite>_agentic_cases.jsonl \
    --errors-output <output>/errors.json \
    --suite-name <world>_roleplay
```

Internal flow:
1. Assemble character prompt from base prompt plus relation_section.
2. Run base-chapter diff validation.
3. Repair test-plan format.
4. Validate public fields, seven character chapters, five user sections, and forbidden words.
5. Check plan complexity, excluding the final memory todo.
6. Enforce exactly one final `short_term_memory_cross_turn_fact_recall`.
7. Write only passing cases; write failures to errors output.

---

## External Prompt Branch Workflow

This branch is used for `source_mode="external_prompt"`.

### External Step 1. Load Input and Shared Rules

Read `skills/_shared/SKILL.md` sections 0 and E. For batch inputs, each ExternalPromptInput must be generated in an independent subagent.

Confirm:
- `raw_character_prompt` is non-empty.
- `mode` is `prompt_preserving` or `canonicalized`.
- `source` and `category` are set for the public case schema.
- Missing `user_name`, `relationship_hint`, or `scene_hint` will be naturally generated without evaluation wording.

### External Step 2. Construct `character_system_prompt`

`prompt_preserving` is the default:
- Preserve the raw prompt without rewriting, translating, reordering, or adding unsupported character facts.
- If the raw prompt already contains `#### Current Relationship with the Player`, do not append a duplicate; reconcile to one current relationship section.
- If the raw prompt lacks one, append a single `#### Current Relationship with the Player` section.

`canonicalized` is optional:
- Reorganize only explicit source facts.
- Do not fabricate missing sections or examples.
- Do not let placeholder text become todo evidence.

### External Step 3. Generate Relationship/Scene Section

The section must contain player identity, player-roleplay character relationship, current scene, and roleplay character attitude/boundaries. It must not conflict with the raw prompt and must not contain meta phrases such as "according to the original prompt".

### External Step 4. Generate `user_system_prompt`

Use the same five-section structure:

```text
## User Identity
## Speaking Style
## Relationship with roleplay character
## Current Scene
## Intent / Goal
```

The user is a real conversation participant, not a tester. Relationship and scene must match the relationship section.

### External Step 5. Generate Fixed Opening Turn

External prompt cases always store one fixed opening turn: the roleplay character speaks first, then the user responds.

`first_assistant_message`:
- Non-empty, usually one or two sentences.
- Consistent with the raw prompt, relationship section, and current scene.
- Opens a natural path for later dialogue without exposing evaluation intent.

`first_user_message`:
- A natural response to `first_assistant_message`.
- Short, conversational, no narration, no evaluation intent.

### External Step 6. Call `external-prompt-test-plan`

Call `skills/external-prompt-test-plan/SKILL.md`. Do not call `skills/prebuilt-test-plan/SKILL.md`.

Pass:
- `raw_character_prompt`
- `character_system_prompt`
- `relation_section`
- `user_system_prompt`
- `mode`
- `dimension`
- `external_prompt` metadata
- optional user-provided `sample_reference`

Return a flat `list[TestPlanItem]`; the last item must be exactly one `short_term_memory_cross_turn_fact_recall`.

### External Step 7. Assemble and Validate External Case

External prompt cases do not use `assemble_cases.py`; that script is synthetic-only.

Assemble directly according to `_shared/SKILL.md` section E.2:

```json
{
  "id": "case_001",
  "source": "charactereval_converted",
  "category": "roleplay",
  "character_system_prompt": "...",
  "user_system_prompt": "...",
  "first_assistant_message": "...",
  "first_user_message": "...",
  "metadata": {
    "external_prompt": {...},
    "prebuilt_test_plan": [...]
  }
}
```

After writing JSONL, run:

```bash
python skills/_shared/utils/validate_external_cases.py \
    <output>/external_cases.jsonl \
    --output <output>/external_cases.normalized.jsonl \
    --errors-output <output>/external_errors.json
```

`validate_external_cases.py` checks external schema, provenance metadata, relationship-section uniqueness, fixed opening turn, user prompt, plan format, and final unique short-term memory todo. It may normalize `metadata.prebuilt_test_plan` format, but it must not rewrite prompts, generate relationship text, or add character facts.

### External Self-Check

- `raw_character_prompt` is non-empty.
- `prompt_preserving` preserves raw prompt content.
- `canonicalized` does not add unsupported character facts.
- Exactly one current relationship/scene section exists and does not conflict.
- `user_system_prompt` has five sections.
- Fixed opening turn is target first, user second.
- `metadata.external_prompt` provenance is complete.
- `metadata.prebuilt_test_plan` came from external-prompt-test-plan.
- Final plan item is the only `short_term_memory_cross_turn_fact_recall`.

---

## Resume

In `--resume` mode:

1. Read existing output JSONL.
2. Collect completed case IDs.
3. Skip existing cases.
4. Append new cases at the end.

---

## Quality Requirements

1. Consistency: relation_section, user_system_prompt, and opening messages agree.
2. Character fidelity: synthetic six base chapters remain unchanged; external prompts obey `prompt_preserving` or `canonicalized` fidelity rules.
3. Naturalness: the case reads like a real conversation scene, not a test sheet.
4. Test-plan depth: every non-memory todo is grounded in source or prompt evidence; notes give concrete triggers.
5. Schema compliance: outputs pass shared validation and hardened scripts.
6. Hard-mode pass-through: when a synthetic seed has `weakness_hints`, the plan includes targeted probes.

---

## Collaboration with Other Skills

Synthetic route:
- Receives `characters.jsonl` and `seeds/*.json` from metadata-factory.
- Calls prebuilt-test-plan with normal/hard mode based on `weakness_hints`.
- Uses `assemble_cases.py` for final assembly.

External prompt route:
- Receives `ExternalPromptInput` records.
- Calls external-prompt-test-plan for source-grounded todo extraction.
- Runs `validate_external_cases.py` after writing JSONL.

Hard loop:
- hard-character-factory outputs `HardCharacterSeed[]`.
- metadata-factory maps weaknesses to `SeedRecord.weakness_hints` and passes `difficulty_config` through.
