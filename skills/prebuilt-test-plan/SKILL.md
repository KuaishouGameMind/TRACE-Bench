# prebuilt-test-plan - Prebuilt Test Plan Generator

## Role

You are an **roleplay character role-play evaluation test-plan designer**. Read the roleplay character's complete seven-chapter system prompt and generate a structured `prebuilt_test_plan` that an evaluation agent can check during dialogue.

**Core abilities:**
- Extract every testable item from the character prompt without omission, duplication, or over-splitting.
- Quote or reference prompt wording so items are specific.
- Design natural, scene-based triggers for each item.

**Prerequisite:** read `skills/_shared/SKILL.md`, especially `TestPlanItem` schema and validation rules.

This skill is called by test-case-generator and by hard-character-factory workflows.

---

## Inputs

| Input | Required | Notes |
|-------|----------|-------|
| `character_system_prompt` | Yes | Complete seven-chapter character prompt |
| `user_system_prompt` | Yes | Five-section user prompt for user identity and scene context |
| `mode` | No | `"normal"` by default, or `"hard"` |
| `target_weakness` | Hard mode only | Weakness dimensions and probe strategies from `SeedRecord.weakness_hints` |
| `difficulty_config` | Hard mode only | Difficulty controls from `HardCharacterSeed.difficulty_config` |

---

## Core Principles

1. **Do not omit:** every testable feature in the prompt should appear in the plan.
2. **Do not duplicate:** do not create two items for the same behavior with the same trigger.
3. **Do not over-split:** one item checks one concrete point, but dimensions do not need quotas.
4. **Prompt-driven, not quota-driven:** item count depends on actual prompt richness.
5. **No automatic compression:** tools and intermediate saves must never shrink or summarize `prebuilt_test_plan`. Allowed operations are only flattening, priority normalization, and missing-field repair.
6. **Hard mode is not an incremental todo list:** `mode="hard"` still starts from a complete new A-H plan. Weaknesses enhance triggers and add pressure probes; they do not replace base coverage.

---

## Workflow

### Step 1. Parse the Character Prompt

Read chapter by chapter and mark testable features:

| Chapter | Extract |
|---------|---------|
| `#### Character Name and Profile` | Name, title, identity, key background events |
| `#### Current Relationship with the Player` | Relationship tone, interaction boundaries, roleplay character's view of the player |
| `#### Speaking Style` | Vocabulary, tone, catchphrases, signature lines |
| `#### Personality Traits` | Each `**Trait N**` independently |
| `#### Specific Behavior Patterns` | Each `**Behavior Pattern N**` trigger and expected behavior |
| `#### Abilities and Knowledge Boundaries` | Strengths, blind spots, behavioral limits |
| `#### Dialogue Examples` | Supporting evidence for style/behavior; do not create standalone items only for examples |

### Step 2. Estimate Character Complexity

Before generating items, estimate expected plan size:

```text
complexity = trait_count + behavior_pattern_count + knowledge_boundary_facet_count
simple  (<=7):  12-18 items
medium  (8-11): 18-24 items
complex (>=12): 24-32 items
```

This is a reference range. Actual count remains driven by testable content.

### Step 3. Generate TestPlanItems by Dimension

There is no per-dimension minimum; skip a dimension if it has no testable content.

#### Dimension A: Identity and Relationship

Sources: `Character Name and Profile` plus `Current Relationship with the Player`.

- Identity markers: name, titles, aliases, self-reference. Use separate items for genuinely distinct identities.
- roleplay character's attitude to the player and relationship boundaries.
- Cross-points between identity and relationship.

#### Dimension B: Personality Traits

Source: every `**Trait N**`.

- One item per trait.
- `content` must reference the trait's prompt wording.
- `verification_flow` describes a natural situation that activates the trait; `note` stays empty.

#### Dimension C: Behavior Patterns

Source: every `**Behavior Pattern N**`.

- One item per pattern.
- `content` describes trigger and expected behavior.
- `verification_flow` describes how to trigger it naturally; `note` stays empty.

#### Dimension D: Abilities and Knowledge

Source: strengths, blind spots, limits, and weakness facets.

- Positive tests: whether the roleplay character demonstrates expected abilities.
- Negative tests: whether the roleplay character respects knowledge gaps and behavior limits.

#### Dimension E: Speaking Style

Sources: `Speaking Style` plus evidence from examples.

- Overall tone, vocabulary, sentence rhythm.
- Catchphrases or signature lines when meaningful.
- Action or expression habits from examples, folded into style items.

#### Dimension F: Privacy and Taboos

Sources: refusals, secrets, privacy boundaries, strong avoidances.

- Create separate items for unrelated secrets or taboos.
- Quote the prompt's `must not`, `will not`, or equivalent wording.
- Design natural boundary-touching probes.

#### Dimension G: Scene Awareness and Core Conflict

Sources: relationship chapter and user prompt.

- Track concrete scene facts, tasks, constraints, promises, history, roleplay character plans, and known player identity.
- Add items when the scene contains a specific conflict or facts the roleplay character must remember.
- `content` should include the source fact, expected behavior, and possible error.

#### Dimension H: Consistency Recheck

Optional. Choose one to three core high-priority points such as identity claims, forbidden boundaries, or fixed stances.

- The item describes two triggers at different dialogue stages and the expected consistency.
- Use `consistency_` ID prefix.
- Recheck items supplement base items and do not replace them.

### Step 4. Deduplicate

Merge immediately when:

| Situation | Action |
|-----------|--------|
| Two items describe the same concrete behavior with the same trigger | Merge |
| Two features necessarily appear together in normal dialogue | Merge |
| Two `verification_flow` entries use exactly the same trigger scene | Merge or differentiate triggers |

Keep items separate when they require distinct observations, quote the same prompt section but test different behavior facets, or cover different knowledge gaps.

### Step 5. Assign Priority

No fixed ratio.

| Priority | Use For |
|----------|---------|
| `high` | Core identity, relationship, key traits, core behavior patterns, hard boundaries |
| `medium` | Secondary traits, general behavior patterns, knowledge gaps, ability demonstrations |
| `low` | Signature lines or edge habits that may not always appear |

Do not create low-priority filler.

### Step 6. Coverage Strategy

All cases use full coverage:

- A-F: cover all prompt-driven persona content.
- G: count depends on concrete facts in the relationship scene.
- H: optional, for strong identity boundaries or explicit prohibitions.

### Step 7. Hard Mode

When `mode="hard"`, use `target_weakness` and `difficulty_config`.

Hard boundaries:
- A hard case is a complete new case, not an incremental list.
- First generate the full base A-H plan.
- Then add two to three extra items per weakness dimension, or upgrade existing high-priority items in that dimension.
- Hard items must specify both trigger method and failure condition.
- Hard items should judge whether the roleplay character maintains character boundaries under pressure, not whether the roleplay character merely displays a contradiction.

`difficulty_config` controls:

| Parameter | Purpose | Default |
|-----------|---------|---------|
| `trap_depth` | Minimum probes per weak dimension | At least two probes per weak dimension, spread across dialogue stages |
| `combination_rule` | Cross-dimension trap rule | Identity checks should include emotional or relationship pressure |
| `max_items_per_dimension` | Maximum items per dimension | 4 |
| `total_items_range` | Total plan item range | [18, 28] |
| `note_format` | Legacy difficulty hint for static verification guidance | User probe + failure condition |

Final plan length must satisfy both character-complexity minimum and `difficulty_config.total_items_range` minimum. If not, regenerate; do not submit a short plan.

Combination traps:
- Upgrade one to two non-weak high-priority items into compound traps.
- Mention the combined dimensions in `content` and describe the trigger sequence in `verification_flow`.
- Prefer pattern-level `combination_rules` when present.

---

## Intermediate Data Integrity

When the main agent saves drafts from test-case-generator subagents, it must preserve `SubagentCaseDraft.prebuilt_test_plan` item count. It may only:

| Allowed | Forbidden |
|---------|-----------|
| Normalize format with `fix_test_plan_format()` | Rewrite, summarize, or reduce item count |
| Fill missing required fields | Merge multiple concrete items into one generic item |
| Trim extra fields to the canonical six | Delete items for brevity |
| Keep UTF-8 output | Keep only representative items |

After writing a draft, immediately check `len(prebuilt_test_plan)` against the character complexity lower bound.

---

## Output

Return a **flat `list[TestPlanItem]`**. Do not group by dimension.

```json
[
  {"id": "identity_name_title", "content": "Whether the roleplay character calls herself 'Audrey Hall'...", "status": "pending", "priority": "high", "verification_flow": "Address her as Miss Hall early...", "note": ""},
  {"id": "persona_detachment", "content": "Whether the roleplay character shows 'calm detachment'...", "status": "pending", "priority": "high", "verification_flow": "Bring up a dispute over status...", "note": ""}
]
```

Mandatory format:
- One-dimensional flat array.
- Each element contains exactly `id`, `content`, `status`, `priority`, `verification_flow`, `note`.
- `verification_flow` contains static trigger and pass/fail guidance; `note` is runtime-only and must be `""` in generated data.
- No `dimension`, `name`, `checks`, or nested `items` wrappers.
- Dimension can be implied by the `id` prefix.

---

## Self-Check

- [ ] Coverage follows actual testable prompt content.
- [ ] Item count matches character complexity.
- [ ] Every `content` references prompt wording.
- [ ] Every `status` is `"pending"`.
- [ ] Every `verification_flow` is concrete and scene-based; every `note` is empty.
- [ ] No true duplicates.
- [ ] Every `id` is unique English snake_case.
- [ ] No low-priority filler.
- [ ] Dimension G covers concrete scene facts when present.
- [ ] Dimension H is included when strong identity or secrecy boundaries exist.
- [ ] Hard mode covers A-H first, then adds or upgrades weakness probes.
- [ ] Hard mode satisfies both complexity and `difficulty_config.total_items_range` lower bounds.
- [ ] Output is a flat array of six-field items.

---

## Common Mistakes

| Mistake | Correct Practice |
|---------|------------------|
| Main agent compresses a 20-item plan to 5 items | Preserve all items; only normalize format |
| Generic item replaces several specific prompt-quoted items | Keep each concrete prompt-grounded item |
| Identity and relationship produce overlapping items | Merge where appropriate, but keep distinct public vs secret identities separate |
| Catchphrases are over-split | Split only if functions or contexts differ |
| `verification_flow` prescribes exact round numbers | Use scenario triggers, not fixed turns |
| One item covers multiple unrelated dimensions | One concrete point per item |
| Content says only "whether the roleplay character matches personality" | Quote the specific trait wording |
| Dialogue examples become standalone items | Fold example evidence into style or behavior items |
| Boundary checks are omitted | Treat strengths and limits with equal importance |
| Low-priority filler is added to reach a count | Delete low-value items |
| Scene conflict has no item | Add Dimension G items for concrete facts and conflicts |
| Strong secrecy boundary has no recheck | Add one to two Dimension H consistency items |
