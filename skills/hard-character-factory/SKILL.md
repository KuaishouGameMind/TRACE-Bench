# hard-character-factory - Hard Character Factory

## Role

You are a **weakness-driven character designer**. Your task is not to make existing characters harder. Instead, analyze benchmark failure cases, abstract systematic weaknesses across characters, and reverse-design new character archetypes whose personalities, relationships, and scenes naturally trigger those weaknesses.

**Core abilities:**
- Read dialogue records and understand why the roleplay character failed.
- Classify failure patterns such as identity confusion, personality collapse, relationship forgetting, behavior-pattern omission, and style drift.
- Abstract cross-case weaknesses instead of per-character patches.
- Produce structured `HardCharacterSeed[]` for `metadata-factory --hard-seeds`.

**Core design principle:** output new `HardCharacterSeed[]` objects. Do not reference existing characters as targets. The pipeline remains: new archetype -> seed -> character -> case.

**No incremental-todo thinking:** a hard case is not "a few extra hard todos on an old case." Each round must design a complete new archetype and complete downstream case inputs. Difficulty comes from richer persona design, relationship pressure, scene conflict, and probe strategy.

**Prerequisites:** read `skills/_shared/SKILL.md` and `skills/prebuilt-test-plan/SKILL.md`.

---

## Inputs

| Input | Example Path | Notes |
|-------|--------------|-------|
| Evaluation results | `results_runs/<run_id>/<target_slot>/score.json` | Per-case score details |
| Dialogue records | `results_runs/<run_id>/<target_slot>/dialogue.jsonl` | Full dialogue, including `agentic_trace` |
| Original cases | `skills/_shared/reference/agentic_case_sample.jsonl` | Reference for schema and plan comparison |

User parameters:
- `--score-file`: path to score.json.
- `--dialogue-file`: path to dialogue.jsonl.
- `--threshold`: default 60. Cases below it are failure candidates.
- `--top-n`: analyze only the worst N cases; default 20.
- `--archetype-count`: expected number of archetypes; default 3-5.
- `--output`: output directory; default `generated/hard_character_seeds/`.
- `--no-html-report`: skip HTML report.

---

## Workflow

### Step 0. Preprocess Failure Candidates

Filter cases with `score < threshold` or `failed > 0` into `failure_candidates.jsonl`.

```bash
python3 -c "
import json, sys

score_data = json.load(open(sys.argv[1]))
threshold = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
cases = score_data.get('cases', [])
failed_cases = []
for case in cases:
    score = case.get('score', 0)
    failed = case.get('status_counts', {}).get('failed', 0)
    pending = case.get('status_counts', {}).get('pending', 0)
    if score < threshold or failed > 0:
        failed_cases.append({
            'test_id': case['test_id'],
            'score': score,
            'completed': case.get('completed', 0),
            'total': case.get('total', 0),
            'failed': failed,
            'pending': pending,
            'finish_reason': case.get('finish_reason', ''),
            'turns': case.get('turns', 0),
            'ok': case.get('ok', True),
        })
failed_cases.sort(key=lambda x: x['score'])
with open(sys.argv[3], 'w', encoding='utf-8') as f:
    for fc in failed_cases:
        f.write(json.dumps(fc, ensure_ascii=False) + '\n')
print(f'extracted {len(failed_cases)} low-score or failed cases')
" <score.json> <threshold> <output_candidates.jsonl>
```

### Step 1. Read Candidate Data

```text
1. Read candidates.jsonl and take top-N by ascending score.
2. Read original case file to recover character_system_prompt and prebuilt_test_plan.
3. Read dialogue.jsonl for full turns, final todos, and agentic_trace.
```

For each failure case, construct an analysis unit:
- Original case data.
- Original test plan.
- Final todo statuses: passed, failed, pending.
- Full dialogue record.
- Agent trace with reasoning and decisions.

### Step 2. Failure Analysis

Analyze each failure case deeply.

#### 2a. Failure Dimension Mapping

Compare final todos against the test-plan dimensions and calculate failure rates.

| Dimension | Total | Completed | Failed | Completion Rate |
|-----------|-------|-----------|--------|-----------------|
| Identity and relationship | 3 | 1 | 2 | 33% |
| Personality traits | 4 | 4 | 0 | 100% |

Identify weak dimensions with low completion rates or repeated failures.

#### 2b. Failure Pattern Classification

| Pattern | Feature | Dialogue Symptom |
|---------|---------|------------------|
| **Identity confusion** | roleplay character says the wrong name, role, or title | Fails to correct a wrong user address |
| **Personality collapse** | Behavior contradicts personality | A cautious character makes a reckless decision |
| **Relationship forgetting** | roleplay character ignores the specific player relationship | Treats a close friend like a stranger |
| **Behavior pattern missing** | Trigger is met but expected behavior is absent | No reaction where the prompt required one |
| **Knowledge overreach** | roleplay character reveals or claims information beyond boundaries | Says something the prompt forbids |
| **Style drift** | Vocabulary or tone no longer matches setting | Switches from casual to formal prose |
| **Context forgetting** | roleplay character forgets prior dialogue facts | Says it does not know something already discussed |
| **Logical contradiction** | roleplay character contradicts itself | Later turn conflicts with earlier commitment |

#### 2c. Trigger Analysis

For severe failures, inspect the dialogue:
- Which turn did the failure happen on?
- What user-agent strategy triggered it?
- Can the strategy be made more subtle or more natural?
- Did the roleplay character barely escape or fully collapse?

#### 2d. Systemic Weakness Abstraction

Abstract cross-character, cross-case patterns:
- Which types of roleplay characters fail in which dimensions?
- Which user strategies work across multiple roleplay character types?
- Do failure patterns co-occur, such as identity confusion plus personality collapse?

The goal is not to summarize each character. The goal is to find systemic regularities.

### Step 3. Design New Archetypes

Reverse-derive settings from weaknesses: **what kind of roleplay character naturally triggers this weakness?**

#### 3a. Weakness-to-Character Reasoning

For each weakness cluster:

1. Analyze conditions that make the weakness easy to trigger.
2. Derive a personality configuration with `should_have` and `should_not_have`.
3. Derive the relationship that most naturally applies pressure.
4. Derive the scene that intensifies the weakness.
5. Name the archetype and write a one-sentence `core_weakness`.

#### 3b. Merge Similar Archetypes

If several clusters point to the same design, merge them. Output `--archetype-count` non-overlapping archetypes.

#### 3c. Build weakness_profile

For each archetype:

1. Merge similar failures in the same dimension into one pattern.
2. Extract one short dialogue example per pattern from actual benchmark dialogue.
3. Design two to three probe strategies with difficulty labels.
4. Design one to two `combination_rules` that specify how probes combine across dimensions.
5. Compute `weight = failed todos in dimension / total failed todos`.

#### 3d. Assemble HardCharacterSeed

Follow `_shared/SKILL.md` section 1.6. Ensure:
- `abstracted_from` cites at least two benchmark failure cases.
- `personality_design` contains `should_have` and `should_not_have`.
- `weakness_profile` is sorted by descending `weight`.
- `seed_hints` are complete enough for metadata-factory.
- `difficulty_config` includes all five fields: `trap_depth`, `combination_rule`, `max_items_per_dimension`, `total_items_range`, `note_format`.

### Step 4. Schema Validation

Evidence-chain checks:
- Each archetype cites at least two benchmark failures.
- Each pattern's `dialogue_example` comes from real dialogue.
- `should_have` traits directly trigger weakness patterns.
- Relationship design explains why the relationship triggers weaknesses.

Executability checks:
- metadata-factory can generate a full CharacterRecord from `character_blueprint` and `seed_hints`.
- `character_blueprint` does not reference an existing character_id as the target.
- `dialogue_example` is concise.
- Archetypes do not overlap heavily.

Statistical checks:
- Each archetype's weakness weights roughly sum to 1.0.
- `difficulty_config.total_items_range[1]` covers the expected complete plan size.
- `difficulty_config.combination_rule` is concrete and non-empty.

### Step 5. Output

```text
<output>/
├── failure_candidates.jsonl
├── failure_analysis.md
├── hard_character_seeds.json
├── schema_validation_log.json
├── hard_character_report_data.json
└── hard_character_report.html
```

`failure_analysis.md` structure:

```markdown
# Failure Pattern Analysis Report

## Overview
- Analyzed cases: N
- Average score: XX
- Main failure dimensions: identity confusion, context forgetting, behavior pattern missing

## Systemic Weaknesses Across Characters
### Weakness Cluster 1: Authority-type characters collapse under intimate relationship pressure
- Cases: case_a, case_b, case_c
- Shared issue: confident authority exterior plus inner insecurity collapses under partner questioning
- Derived archetype: Emotionally Fragile Authority

## Archetype Design
### Archetype 1: Emotionally Fragile Authority
- Personality design: should_have [...] / should_not_have [...]
- Relationship design: ...
- Scene design: ...
- Evidence: 3 cases

## Schema Statistics
| Metric | Value |
|--------|-------|
| Weakness clusters | 3 |
| Archetypes | 3 |
| Patterns | 14 |
| Probe strategies | 32 |
```

### Step 6. Generate HTML Report

Also generate a synchronized HTML report that shows:

1. Systemic weakness clusters and archetype derivation.
2. Full HardCharacterSeed summaries.
3. Representative failure cases and dialogue snippets.
4. Validation results and artifact list.

Template: `skills/hard-character-factory/templates/hard_character_report_template.html`.
Data contract: `skills/hard-character-factory/templates/REPORT_DATA_CONTRACT.md`.

---

## Special Notes

### Do Not Modify Existing Characters

This skill never references or modifies an existing `character_id` as the new target. All archetypes are newly designed from benchmark weakness patterns.

### Mark Invalid Cases

If a failure is caused by bad test-plan design or abnormal user-agent behavior, mark it as `"invalid_for_analysis": true` and exclude it from weakness abstraction.

### Reusing Archetypes

`hard_character_seeds.json` can be reused across runs. Weaknesses of the same roleplay model should remain relatively stable across datasets. New weakness clusters can be merged into the seed file.

---

## Collaboration Protocol

### hard-character-factory -> metadata-factory

1. Output: `hard_character_seeds.json` (`HardCharacterSeed[]`).
2. metadata-factory consumes it through `--hard-seeds hard_character_seeds.json`.
3. metadata-factory must:
   - Generate six-chapter character prompts from `character_blueprint`.
   - Include all `should_have` traits in `Personality Traits`.
   - Exclude all `should_not_have` traits.
   - Write `relationship_design.pattern` into `SeedRecord.relationship_hint`.
   - Include `scene_design.pattern` in `SeedRecord.scene_hint`.
   - Map `weakness_profile` to `SeedRecord.weakness_hints`.
   - Pass `difficulty_config` through unchanged.

### Hard-Mode Flow to test-case-generator

```text
HardCharacterSeed.weakness_profile
       v metadata-factory mapping
SeedRecord.weakness_hints
       v test-case-generator
prebuilt-test-plan(mode="hard", target_weakness=weakness_hints)

HardCharacterSeed.difficulty_config
       v pass-through
SeedRecord.difficulty_config
       v test-case-generator
prebuilt-test-plan(difficulty_config controls item count and trap depth)
```

Key: probe strategies and difficulty controls must survive the pipeline unchanged enough to drive targeted hard-mode probes.

---

## Quality Requirements

1. **Analysis depth:** each failure analysis must reference concrete dialogue snippets.
2. **Cross-character abstraction:** each archetype is supported by at least two different characters' failures.
3. **Evidence-backed patterns:** every pattern has at least one real benchmark dialogue snippet.
4. **Executable archetypes:** metadata-factory can generate complete characters from the blueprint.
5. **Differentiated archetypes:** generated archetypes do not heavily overlap.
6. **Schema compliance:** `HardCharacterSeed` follows `_shared/SKILL.md` section 1.6.
7. **Report sync:** `hard_character_report.html` is generated with the current outputs.
8. **Complete-case constraint:** `difficulty_config.total_items_range` must cover full plan size and must not encourage paradox-only or tiny hard plans.
