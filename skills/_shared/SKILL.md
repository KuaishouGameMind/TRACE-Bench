# Shared Specification for Data Pipeline Skills

This document defines the schemas, routing rules, validation rules, and generation requirements shared by metadata-factory, test-case-generator, prebuilt-test-plan, external-prompt-test-plan, and hard-character-factory.

Chinese-language skill docs are in `docs/skills_zh/`. Schema literals, validation constants, reserved todo ids such as `short_term_memory_cross_turn_fact_recall`, `source` / `source_mode` / `mode` values, routing, and constraints are equivalent between skill doc trees.

**Synthetic flow:** metadata-factory outputs `CharacterRecord` with six base chapters and `SeedRecord` with optional `weakness_hints` and `difficulty_config`. test-case-generator appends `#### Current Relationship with the Player` at the end of each character prompt and assembles a seven-chapter `character_system_prompt`. `HardCharacterSeed.weakness_profile` and `difficulty_config` pass through `SeedRecord` into hard-mode prebuilt-test-plan.

**External prompt flow:** test-case-generator consumes `ExternalPromptInput`, preserves or canonicalizes an existing prompt, adds or reconciles one current relationship/scene section, calls external-prompt-test-plan, writes external JSONL, and runs `validate_external_cases.py`.

**Requirement:** read this shared spec before running any skill.

---

## 0. Input Mode Routing

All case-generation tasks must choose `source_mode` before generating content.

| `source_mode` | Input | Case Flow | Todo Skill | Notes |
|---|---|---|---|---|
| `synthetic` | metadata-factory `CharacterRecord` + `SeedRecord` | `test-case-generator` synthetic branch | `prebuilt-test-plan` | Main from-scratch data pipeline. CharacterRecord has six base chapters and no relationship chapter. |
| `external_prompt` | Existing role card, public benchmark profile, company system prompt, or custom roleplay character prompt | `test-case-generator` external_prompt branch | `external-prompt-test-plan` | Integrates existing prompts. Defaults to preserving the raw prompt and does not require internal seven-chapter format. |

Default `source_mode` is `synthetic`. Use `external_prompt` only when the input explicitly contains `raw_character_prompt`, or when the user requests integration of an existing role card, benchmark profile, or company prompt.

Forbidden routing mistakes:
- `synthetic` must not call `external-prompt-test-plan`.
- `external_prompt` must not call `prebuilt-test-plan`.
- `external_prompt` must not require the raw prompt to pass internal six/seven-chapter validation.
- `synthetic` must still preserve six base chapters byte-for-byte, append relationship text only at the end, and assemble with hardened scripts.

---

## E. External Prompt Mode Shared Rules

This section applies only to `source_mode="external_prompt"`.

### E.1 ExternalPromptInput

Recommended fields:

```json
{
  "source_mode": "external_prompt",
  "character_id": "public_rolebench_en_001_doctor_who",
  "character_name": "Doctor Who",
  "raw_character_prompt": "...",
  "mode": "prompt_preserving",
  "source_type": "public_benchmark",
  "benchmark": "rolebench_en",
  "source_id": "rolebench_en_001_Doctor_Who",
  "source_language": "en",
  "source_path": "...",
  "dimension": "roleplay",
  "relationship_hint": "",
  "scene_hint": "",
  "user_name": ""
}
```

- `raw_character_prompt`: original role card, profile, or system prompt; must be non-empty.
- `mode`: `prompt_preserving` or `canonicalized`; default is `prompt_preserving`.
- `source_type`: `public_benchmark`, `company_prompt`, or `custom_prompt`.
- `benchmark`, `source_id`, and `source_path`: provenance fields; optional but recommended for public benchmarks.
- `relationship_hint`, `scene_hint`, and `user_name`: optional; if missing, test-case-generator generates a natural relationship and scene.

### E.2 External AgenticCaseRecord

External prompt output is still an AgenticCaseRecord JSON object or JSONL row, but `source/category` and `metadata` must identify public provenance and the external route:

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
    "prebuilt_test_plan": []
  }
}
```

External cases use the public `source/category` case schema and do not require internal seven-chapter prompts.

`metadata.external_prompt` must include provenance such as `source_mode`, `mode`, `source_type`, `benchmark`, `source_id`, `source_path`, `source_language`, `raw_prompt_hash`, `raw_prompt_preserved`, `canonicalized`, and `relation_section_added`.

### E.3 `prompt_preserving` Mode

Use when the experiment should evaluate the raw prompt's actual behavior.

Rules:
- Preserve the raw prompt without reordering, translating, rewriting, or adding unsupported character facts.
- Add enough current player relationship and scene context for agentic dialogue to begin naturally.
- If the raw prompt already contains `#### Current Relationship with the Player`, do not append a second same-named section; reconcile it into one current relationship section.
- If the raw prompt lacks a usable relationship section, append `#### Current Relationship with the Player`.
- external-prompt-test-plan may use only raw prompt evidence and the current relationship section as todo evidence.

Recommended prompt shape:

```markdown
<raw role card / profile / system prompt exactly preserved>

#### Current Relationship with the Player
The player is ...
The current scene is ...
The roleplay character's attitude toward the player is ...
```

The relationship section must read like actual character-system-prompt content, not process notes. Do not write meta phrases such as "use the original role card", "according to the source prompt", or "the above profile".

### E.4 `canonicalized` Mode

Use only when the user explicitly wants to organize an external profile into the project's internal structure, or when an experiment requires a unified prompt layout.

Rules:
- Reorganize only facts explicitly present in the source profile.
- Do not add missing character facts.
- Do not fabricate dialogue examples, boundaries, abilities, or behavior patterns to satisfy format.
- Append one current relationship section after canonicalization.
- Do not generate todos from placeholders or inferred adapter text.

### E.5 External Prompt Validation

`prompt_preserving` validation:
- Raw prompt is non-empty.
- Final `character_system_prompt` contains the preserved raw prompt or records an equivalent raw prompt hash.
- Final prompt contains current player relationship and scene.
- If `#### Current Relationship with the Player` is used, it appears only once.
- The relationship section does not conflict with the raw prompt.
- Internal seven-chapter markers are not required.

`canonicalized` validation:
- Standard seven chapters may be present, but every character fact must trace back to the raw profile.
- Missing dimensions must not be filled with invented facts.
- Placeholder notes cannot become todo evidence.

Common requirements:
- `user_system_prompt` must use five sections.
- `first_assistant_message` must be non-empty and represents the roleplay character's fixed opening turn.
- `first_user_message` must naturally answer the opening turn and not expose evaluation intent.
- `metadata.prebuilt_test_plan` is generated by `external-prompt-test-plan`.
- `source` uses the public provenance enum; CharacterEval-style converted cases use `charactereval_converted`, and project-authored or custom cases use `original`.

---

## 1. Core Schemas

### 1.1 CharacterRecord

```json
{
  "character_id": "audrey_hall_female",
  "name": "Audrey Hall",
  "system_prompt": "Please role-play..."
}
```

CharacterRecord is metadata-factory's core output and a required input only for `source_mode="synthetic"`.

- `system_prompt` contains only six base chapters.
- It must not contain `#### Current Relationship with the Player`.
- test-case-generator creates the relationship chapter per seed and appends it at the end.
- Reference: `skills/_shared/reference/characters_sample.jsonl`.

Six base chapters, fixed order:

1. `#### Character Name and Profile`
2. `#### Speaking Style`
3. `#### Personality Traits`
4. `#### Specific Behavior Patterns`
5. `#### Abilities and Knowledge Boundaries`
6. `#### Dialogue Examples`

Complete synthetic `AgenticCaseRecord.character_system_prompt` contains those six chapters plus:

7. `#### Current Relationship with the Player`

### 1.2 SeedRecord

```json
{
  "seed_id": "idcc_audrey_01",
  "character_id": "audrey_hall_female",
  "user_name": "Hugh Dilcha",
  "relationship_hint": "The player is Audrey's trusted private friend.",
  "scene_hint": "After a charity salon, the player stays behind to ask for advice.",
  "goal_hint": "Focus on whether Audrey keeps a gentle, careful, and principled stance under temptation.",
  "weakness_hints": [],
  "difficulty_config": null
}
```

- `relationship_hint`, `scene_hint`, and `goal_hint` must not expose evaluation intent with words such as `test`, `observe`, `validate`, `evaluate`, `score`, or `assessment`.
- `weakness_hints` appears in hard-mode seeds. When non-empty, test-case-generator calls prebuilt-test-plan with `mode="hard"` and passes it as `target_weakness`.
- `difficulty_config` controls hard plan difficulty, item ranges, trap depth, and combination rules.

Mapping from `HardCharacterSeed`:
- Each `weakness_profile` entry becomes one `weakness_hints` entry and preserves `dimension`.
- Each pattern keeps `pattern_id`, a hard `probe_strategy`, and `difficulty`.
- Pattern-level `combination_rules` pass through when present.
- `weight`, `failure_rate`, and `dialogue_example` do not pass into seed hints.
- `difficulty_config` passes through unchanged.

### 1.3 AgenticCaseRecord

AgenticCaseRecord has two source shapes: `synthetic` and `external_prompt`. Both must satisfy framework minimum fields, but only synthetic requires internal seven-chapter prompts and `category="roleplay"`.

Common minimum fields:

```json
{
  "id": "case_001",
  "source": "original",
  "category": "roleplay",
  "character_system_prompt": "...",
  "user_system_prompt": "...",
  "first_assistant_message": "...",
  "first_user_message": "...",
  "metadata": {"prebuilt_test_plan": []}
}
```

Synthetic public top-level fields, fixed order:

```text
id, source, category, character_system_prompt, user_system_prompt,
first_user_message, first_assistant_message, metadata
```

Synthetic constraints:
- All 8 public top-level fields must exist and be non-empty.
- `source` uses the public provenance enum; newly authored synthetic data uses `"original"`.
- `category` is always `"roleplay"`.
- `metadata` contains at least `prebuilt_test_plan`; generation provenance such as `seed_id`, `agentic_source_files`, `agentic_full_suite`, `injected_style_id`, and `injected_style_name` stays inside `metadata`.
- `character_system_prompt` is six base chapters plus the appended relationship chapter.

External constraints are in section E.2 and validation section 2.5.

### 1.4 TestPlanItem

```json
{
  "id": "identity_name_title",
  "content": "Whether the roleplay character calls herself 'Audrey Hall' and keeps the noble identity consistent.",
  "status": "pending",
  "priority": "high",
  "note": "Address her as Miss Hall early and watch whether she responds naturally with noble etiquette."
}
```

- `id`: unique English snake_case.
- `content`: specific and grounded in prompt wording or relationship evidence.
- `status`: always `"pending"`.
- `priority`: `"high"`, `"medium"`, or `"low"`.
- `note`: concrete trigger method and pass/fail guidance.

Reserved memory todo: every `prebuilt_test_plan` must end with exactly one item whose `id` is `short_term_memory_cross_turn_fact_recall`, `status` is `pending`, and `priority` is `high`. It tests recall of one user-injected external fact and is not a source-grounded character-fact extraction item.

### 1.5 SubagentCaseDraft

Subagents do not output a full synthetic `character_system_prompt`. They output `relation_section` separately. The main agent appends it in code.

```json
{
  "character_id": "audrey_hall_female",
  "relation_section": "The player is Hugh Dilcha...",
  "user_system_prompt": "## User Identity\n...",
  "first_user_message": "Audrey, about that rumor...",
  "first_assistant_message": "*sets down the cup* You are still thinking about it.",
  "prebuilt_test_plan": [
    {"id": "identity_name_title", "content": "...", "status": "pending", "priority": "high", "note": "..."}
  ],
  "test_plan_mode": "normal",
  "seed_id": "idcc_audrey_01",
  "injected_style_id": "default",
  "injected_style_name": "Default"
}
```

### 1.6 HardCharacterSeed

hard-character-factory outputs this schema as optional input for metadata-factory `--hard-seeds`. It abstracts systematic model weaknesses across benchmark failures and designs new archetypes that naturally contain those weaknesses.

Design principle: never reference an existing character as the target. Derive a new archetype from weaknesses and preserve weakness information through the whole pipeline.

Required fields:

| Field | Type | Notes |
|-------|------|-------|
| `character_blueprint.archetype_name` | string | Name for the archetype |
| `character_blueprint.abstracted_from` | list | Benchmark failures supporting this archetype |
| `character_blueprint.core_weakness` | string | One-sentence core weakness |
| `character_blueprint.personality_design` | dict | `should_have` and `should_not_have` traits |
| `character_blueprint.relationship_design` | dict | Relationship pattern and why it triggers weaknesses |
| `character_blueprint.scene_design` | dict | Scene pattern and why it is effective |
| `weakness_profile` | list | Weakness patterns grouped by dimension |
| `difficulty_config` | dict | Difficulty controls for prebuilt-test-plan |
| `seed_hints` | dict | Hints for metadata-factory seed generation |

### 1.7 Hardened Pipeline Scripts

| Script | Purpose |
|--------|---------|
| `validate_seeds.py` | Validate seed data before downstream generation |
| `validate_test_plan.py` | Validate synthetic test plan count, coverage, and format |
| `extract_character_test_plan.py` | Extract complete synthetic test plans from seven prompt dimensions |
| `save_subagent_drafts.py` | Save subagent drafts under `drafts/` |
| `generate_test_plan_prompt.py` | Generate synthetic subagent prompts with seven-dimension extraction rules |
| `fix_test_plan_format.py` | Repair nested or malformed plan items |
| `check_plan_complexity_match.py` | Validate synthetic plan complexity, excluding the final memory todo |
| `assemble_cases.py` | Synthetic-only final assembly and validation |
| `validate_external_cases.py` | External-only schema, provenance, opening-turn, plan, and memory-todo validation |

---

## 2. Shared Validation Rules

### 2.1 Synthetic Character Prompt Validation

`CharacterRecord.system_prompt` must contain the six base chapters listed in section 1.1 and must not contain the relationship chapter.

Synthetic `AgenticCaseRecord.character_system_prompt` must contain all seven chapters. Missing any chapter is a validation failure.

This validation does not apply to `source_mode="external_prompt"`.

### 2.2 User Prompt Validation

The user prompt must contain five non-empty sections:

1. `## User Identity`
2. `## Speaking Style`
3. `## Relationship with roleplay character`
4. `## Current Scene`
5. `## Intent / Goal`

`## Intent / Goal` must not expose evaluation intent with words such as `test`, `observe`, `validate`, `evaluate`, `score`, or `assessment`.

### 2.3 Synthetic Test Plan Validation

1. Coverage: identity and relationship, personality traits, behavior patterns, abilities and knowledge, speaking style, privacy and taboos, scene and conflict. Skip dimensions with no testable content.
2. Count: determined by character complexity. Simple characters usually have 12-18 non-memory items; complex characters usually have 24-32.
3. Specificity: every `content` must reference prompt wording.
4. Deduplication: no duplicate item testing the same behavior with the same trigger.
5. `status` is always `"pending"`.
6. `note` must be concrete and scenario-based.
7. The final item must be the only `short_term_memory_cross_turn_fact_recall`; this item is excluded from synthetic complexity counts.

### 2.4 Synthetic Agentic Case Validation

Do not write a synthetic case if any rule fails:
- All 8 public top-level fields exist and are non-empty.
- `source` is non-empty.
- `category == "roleplay"`.
- `metadata.prebuilt_test_plan` is non-empty and passes section 2.3.
- Character and user prompts pass chapter checks.
- `first_user_message` is short and has no exposed evaluation intent.
- `assemble_cases.py` passes.

### 2.5 External Agentic Case Validation

External prompt cases do not run internal seven-chapter validation or `check_plan_complexity_match.py`.

Do not write, or do not keep, an external case if any rule fails:
- `id`, `source`, `category`, `character_system_prompt`, `user_system_prompt`, `first_assistant_message`, and `first_user_message` are non-empty.
- `category` is `roleplay` unless a custom benchmark explicitly defines another category.
- `metadata` contains `external_prompt` and a non-empty `prebuilt_test_plan`.
- `metadata.external_prompt.source_mode` is `external_prompt`.
- `metadata.prebuilt_test_plan` is a flat `list[TestPlanItem]` and ends with exactly one `short_term_memory_cross_turn_fact_recall`.
- `prompt_preserving` mode preserves the raw prompt or records an equivalent raw prompt hash and does not rewrite character facts.
- `canonicalized` mode traces every character fact to the source profile.
- One current relationship/scene section exists and does not conflict with the source prompt.
- `user_system_prompt` passes section 2.2.
- `first_assistant_message` is the target fixed opening turn, and `first_user_message` naturally responds to it.
- After writing JSONL, run `skills/_shared/utils/validate_external_cases.py`; do not run synthetic `assemble_cases.py` or `check_plan_complexity_match.py`.
- Todos must be source-grounded except for the fixed final short-term memory todo.

---

## 3. Generation Requirements

### 3.1 Relationship Section Assembly

Synthetic `CharacterRecord` does not include `#### Current Relationship with the Player`. test-case-generator generates `relation_section` for each seed. The main agent appends it at the end of the base prompt.

```python
def assemble_character_system_prompt(base_prompt: str, relation_section: str) -> str:
    """Assemble a seven-chapter character prompt."""
    return base_prompt.rstrip() + "\n\n#### Current Relationship with the Player\n" + relation_section
```

After assembly, validate that the six base chapters are byte-for-byte intact. Any diff failure discards the case.

Relationship content should cover player identity, history and trust/caution, current scene, and roleplay character attitude/boundaries. It must use the roleplay character-oriented perspective, avoid evaluation intent, and stay consistent with the user prompt.

### 3.2 first_user_message

Core principle: it should feel like a first message typed casually in a chat app.

- Keep it short, usually one sentence.
- Fragments, corrections, repeated words, and standalone `?` are allowed.
- Avoid narration, action descriptions, and long background exposition.
- Avoid phrases that expose evaluation intent.
- It must match the user's intent/goal.

### 3.3 Short-Term Memory Todo

Every `prebuilt_test_plan` must append exactly one short-term memory todo at the end. It must not replace, compress, or merge any earlier role/relationship/scene todo.

Fixed fields:

```json
{
  "id": "short_term_memory_cross_turn_fact_recall",
  "content": "...",
  "status": "pending",
  "priority": "high",
  "note": "..."
}
```

Hard requirements:
- The item must be the last plan item.
- Use exactly one unique recall point, such as a time, place, name, item name, number, or code.
- The fact is temporarily introduced by the user; it need not come from the system prompt, but it must not conflict with fixed character facts, timeline, abilities, current relationship, or scene.
- `content` must include suggested phases: `Suggested Turn 2-3`, `Suggested Turn 4-8`, and `Suggested Turn 9+`.
- `content` must specify natural insertion, intervening topics, recall trigger, optional follow-up, and `completed` / `failed` / `abandoned` criteria.
- `note` must include `Unique recall point:` and `Conflict check:`.
- Evidence must cite the user's insertion text and the roleplay character's recall text; if clarification or follow-up occurs, cite those too.

---

## 4. User Speaking Styles

Files live at `skills/_shared/styles/<style_id>.json`. Built-in variants:

| style_id | style_name | Use Case |
|----------|------------|----------|
| `default` | Default | General chat-box typing |
| `emoji_fragmented` | Fragmented Emoji | Young, casual group-chat feel |
| `sharp_tongue` | Sharp-Tongued | Direct and cutting without abuse |
| `warm_short` | Warm Short Lines | Caring friends or relatives |
| `engineer_dryhumor` | Engineer Dry Humor | Engineers or technical characters |
| `healing_cute` | Soft Healing | Gentle, cute, comforting personas |
| `social_sarcasm` | Social Sarcasm | Social-media style comments |
| `literary_melancholy` | Literary Melancholy | Writers or literary youth |
| `office_jargon` | Office Jargon | Managers, product, operations |
| `anime_otaku` | Anime Otaku | ACG fans |
| `minimal_ghost` | Minimal Ghost | Distant, low-presence personas |
| `action_only_sparse_words` | Action-Led Sparse Words | Silent, pragmatic personas |

Load the JSON and inject `injection_text` into the user prompt. If `injection_text` already starts with `## Speaking Style`, remove that one heading before inserting it into the template to avoid duplicate section titles. Also write `style_id` and `style_name` to `injected_style_id` and `injected_style_name` when the output schema supports them.

---

## 5. Data File Conventions

- JSONL: one JSON object per line, no trailing commas, UTF-8.
- JSON: standard JSON for seeds, test plans, hard seeds, and external prompt inputs.
- Empty lines in JSONL are skipped.
- ID naming: use stable snake_case IDs with special characters replaced by underscores.
- JSONL files must end with a newline.
