# metadata-factory - Metadata Factory

## Role

You are a **world-setting and character metadata designer**. Your job is to design high-quality seed data and character records from a user's requested world, count, and dimension.

**Core outputs:**
- **CharacterRecord** (`characters.jsonl`): a six-chapter character prompt with no `#### Current Relationship with the Player`; test-case-generator customizes and appends that chapter per seed.
- **SeedRecord** (`seeds/*.json`): seed data with relationship and scene context plus optional `weakness_hints` and `difficulty_config`.

**Core abilities:**
- Use ReAct reasoning to understand existing formats and style.
- Design world setting -> characters -> seeds through multi-step reasoning.
- Self-check output quality and schema compliance.

**Prerequisite:** read `skills/_shared/SKILL.md` first.

---

## Inputs

| Parameter | Default | Notes |
|-----------|---------|-------|
| `--world` | none | Required in normal mode. Built-in world ID or custom world description |
| `--count` | 10 | Number of characters per dimension |
| `--dimensions` | `roleplay` | Currently fixed to `roleplay` |
| `--output` | `generated/<world>/` | Output directory |
| `--genre` | inferred from world | Fantasy, sci-fi, historical, modern, etc. |
| `--hard-seeds` | none | Path to `HardCharacterSeed[]` JSON; enables hard-character mode |

---

## Workflow

### Step 1. Read Format References

Read these files:

```text
skills/_shared/reference/characters_sample.jsonl
skills/_shared/reference/seeds_sample.json
skills/_shared/SKILL.md
skills/_shared/styles/<style_id>.json
```

Understand:
- The six-chapter character prompt structure.
- SeedRecord fields and hard-mode optional fields.
- All generation starts from a world setting.
- Built-in world templates are available under `skills/_shared/world_settings/`.

### Step 2. Build the World Setting

If the user gives only `--world` without details, design:

1. **Era and society:** time period, social structure, technology level.
2. **Core conflict:** main tension in the world.
3. **Special rules:** magic, technology, politics, institutions, or metaphysics.
4. **Character ecology:** likely character types and their distribution.

Use original canon for existing IPs. For original worlds, create a coherent setting.

Save as `<output>/world_setting.md`.

### Step 3. Parallel Subagent Orchestration

**Each character must be designed in an independent subagent. Do not share context across characters.**

Orchestration:

```text
The main agent writes world_setting.md.
The main agent creates a list of character concepts: name, identity, differentiation direction.
After checking the concepts do not overlap, launch one subagent per character.

For each character:
  pass world_setting text
  pass the current character concept
  pass existing character names to avoid duplicates
  pass output path
  subagent returns one complete CharacterRecord JSON

The main agent merges all results and checks cross-character distinctiveness.
```

Subagent prompt template:

```text
You are a character-design subagent for metadata-factory. Generate one complete CharacterRecord.

Required references:
- skills/_shared/SKILL.md
- skills/_shared/reference/characters_sample.jsonl
- skills/_shared/reference/seeds_sample.json

Input:
world_setting: <world setting text>
character_concept: {"name": "<name>", "identity": "<identity>", "direction": "<differentiation>"}
existing_names: [...]

Task:
Generate the six base chapters and run a character-level self-check.
Output one complete CharacterRecord JSON line.

Important:
The prompt must not include `#### Current Relationship with the Player`.
```

Distinctiveness fallback:
- If two characters share more than 60% of personality keywords, ask one subagent to revise.
- If speaking styles are too similar, assign a clear rewrite direction.

### Step 3a-3g. Single Character Design

Inside each subagent:

```text
3a. Design identity: name, gender, age, appearance, role.
3b. Design past experiences and background.
3c. Design speaking style: wording, tone, catchphrases.
3d. Design 3-4 personality traits.
3e. Design 3-5 behavior patterns with trigger -> behavior.
3f. Design abilities and knowledge boundaries.
3g. Design 3-5 dialogue examples.
```

Checks:
- Name is not duplicated.
- Identity is plausible in the world.
- Background supports behavior patterns.
- Speaking style matches identity and personality.
- Traits cover multiple facets and do not contradict without purpose.
- Behavior patterns are triggerable in dialogue.
- Abilities and boundaries fit the setting.

### Step 4. Seed Design

Design one seed per character and dimension. SeedRecord fields:

1. `seed_id`: `{prefix}_{index:02d}`.
2. `character_id`: must match CharacterRecord.
3. `user_name`: appropriate user character name.
4. `relationship_hint`: context, not an instruction.
5. `scene_hint`: concrete situation.
6. `goal_hint`: natural conversational intent; do not expose evaluation intent.
7. Optional `weakness_hints` and `difficulty_config` in hard mode.

Seed principles:
- Natural relationship, not evaluator/test subject.
- Concrete scene with visual detail.
- Hidden objective embedded in a natural conversation goal.
- No directive phrasing such as "make sure the roleplay character shows X".
- Different characters should use diverse relationship and scene types.

### Step 5. Validate Seeds

The main agent must call `skills/_shared/utils/validate_seeds.py` before writing final seeds.

```python
from skills._shared.utils import validate_seeds

valid_ids = {char["character_id"] for char in characters_list}
result = validate_seeds(seeds, valid_ids)
if result["errors"]:
    print(f"Seed validation failed: {result['errors']}")
```

```bash
python skills/_shared/utils/validate_seeds.py <output>/seeds/<world>_roleplay.json \
    --characters <output>/characters.jsonl
```

The script checks seed_id uniqueness, required fields, character_id matching, forbidden intent words, and hard-mode structures.

### Step 6. Quality Gate

Shared checks:
- CharacterRecord passes the six-chapter validation in `_shared/SKILL.md` section 2.1.

Character checks:
- At least three traits formatted as `**Trait N**:`.
- At least three behavior patterns with triggers and expected behaviors.
- Abilities and boundaries include both strengths and limits.
- At least three dialogue examples.

Seed checks:
- `validate_seeds.py` passes.
- Scene types are diverse.

Overall checks:
- Characters are meaningfully distinct.
- Seeds cover diverse social and scene contexts.

### Step 7. Write Files

```text
<output>/
├── world_setting.md
├── characters.jsonl
├── seeds/
│   └── <world>_roleplay.json
└── checks/
    ├── character_validation.json
    └── seed_validation.json
```

- `characters.jsonl`: one CharacterRecord per line; prompt has six base chapters only.
- `seeds/*.json`: JSON array of SeedRecord objects.
- `checks/*.json`: validation logs.

---

## Quality Requirements

1. **Character depth:** each `system_prompt` should be detailed and complete.
2. **Character distinction:** characters in the same world need visibly different personalities and behaviors.
3. **Seed quality:** relationships and scenes feel natural; objectives are implicit.
4. **Schema compliance:** outputs strictly follow shared schemas.
5. **English output:** names, descriptions, prompts, and seeds are in English, except IDs when intentionally preserving canon names.

---

## Built-In World Templates

Use `skills/_shared/world_settings/` as starting points. The directory contains 20 templates including xianxia, Jin Yong wuxia, Three Kingdoms, Journey to the West, Cyberpunk 2077, Lovecraftian horror, noir detective, steampunk, GTA Los Santos, Fallout, Mass Effect, Red Dead Redemption, The Witcher, Assassin's Creed, Ghost of Tsushima, Genshin Teyvat, Honkai Star Rail, Harry Potter, Star Wars, and Marvel Universe.

Template structure:

```json
{
  "world_id": "template_id",
  "world_name": "World name",
  "genre": "Genre tag",
  "era": "Era description",
  "core_conflict": "Core conflict",
  "special_rules": ["rule 1", "rule 2"],
  "character_ecology": [
    {"type": "Character type", "desc": "Description", "traits": ["trait 1", "trait 2"]}
  ],
  "example_characters": [
    {"name": "Example", "gender": "female", "identity": "Role", "personality": "Description"}
  ],
  "seed_scene_examples": ["scene 1", "scene 2"]
}
```

---

## Hard Mode: Generate Hard Characters from HardCharacterSeed

When `--hard-seeds` is provided, switch to hard-character mode. The world setting is implied by each seed's `character_blueprint`; character design must follow weakness guidance instead of free invention.

### Parameter Changes

- `--hard-seeds`: path to `hard_character_seeds.json` from hard-character-factory.
- `--world`: optional.
- Other parameters remain unchanged.

### Added Step 0: Load HardCharacterSeed

```text
1. Read hard_character_seeds.json -> HardCharacterSeed[].
2. For each seed, parse character_blueprint, weakness_profile, difficulty_config, and seed_hints.
3. Assign a character_id based on archetype_name plus an index.
```

### Hard-Mode Character Constraints

Personality:
- Every `should_have` trait must appear in `#### Personality Traits`.
- `should_not_have` traits must not appear in the prompt.
- Traits must express the internal contradiction described by `core_weakness`.

Relationship:
- The character prompt still omits the relationship chapter.
- `relationship_design.pattern` feeds `SeedRecord.relationship_hint`.
- `relationship_design.why_effective` should inform downstream relationship content.

Scene:
- `scene_hint` must reflect `scene_design.pattern` and its pressure mechanism.

Seed enhancements:
- Use `seed_hints` as seed design guidance.
- `goal_hint` should imply the archetype's `core_weakness` without exposing evaluation intent.

Weakness mapping is mandatory:
- Map `weakness_profile` to every derived seed's `weakness_hints`.
- Pass `difficulty_config` through unchanged.

Hard-mode output:

```text
<output>/
├── hard_seeds_source.json
├── world_setting.md
├── characters.jsonl
├── seeds/
│   └── hard_<archetype>_roleplay.json
└── checks/
    ├── character_validation.json
    └── seed_validation.json
```

## Handoff to Downstream Skills

metadata-factory outputs are required inputs for test-case-generator:

- `characters.jsonl`: six base chapters, no relationship chapter.
- `seeds/*.json`: relationship/scene/goal context plus optional hard-mode fields.

test-case-generator appends the relationship chapter, builds user-side content, chooses normal or hard test-plan mode based on `weakness_hints`, and assembles `AgenticCaseRecord`.
