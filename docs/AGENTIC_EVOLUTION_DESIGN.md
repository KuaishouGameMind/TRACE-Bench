# Agentic Evolution Design

Agentic evolution refines how existing checklist requirements are verified. It mines failed evaluation traces, extracts effective probes and failure evidence, and updates the corresponding `verification_flow`. It does not create new role profiles or change checklist content.

## Command

```bash
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --run-dir results/run_b \
  --output-dir data/agentic_sets/evolved_001
```

`--cases-file` and `--output-dir` are required. At least one trace source must be supplied through repeated `--run-dir`, `--source-dir`, or repeated `--responses` arguments. The pipeline uses `evolution_model` when configured and otherwise reuses `agentic_user_model`.

## Pipeline

1. **Collect:** resolve dialogue sources and deduplicate them by absolute path.
2. **Mine:** match traces to parent cases and collect failed, abandoned, or missing prebuilt todos. Short-term memory probes are excluded from evolution.
3. **Extract:** use an LLM to identify the effective probe, failure analysis, failure signal, and non-invention constraints for each failed trace.
4. **Aggregate:** combine evidence for the same `(case_id, todo_id)` across runs and models into one stricter verification flow.
5. **Synthesize:** deep-copy parent cases and replace only matched todo `verification_flow` fields.
6. **Publish:** write the evolved cases, lineage, manifest, intermediate trace artifacts, failures, and summary report.

## Invariants

- Case IDs and role/user prompts are preserved.
- Checklist IDs and checklist content are preserved.
- Only a todo with a valid extracted update receives a new `verification_flow`.
- Updated todo runtime notes are reset to an empty string.
- Each updated `(case_id, todo_id)` receives lineage containing source runs and models.
- Evolution metadata identifies the parent dataset and lineage file.

These constraints keep the scoring denominator stable: verification can improve without changing what the benchmark asks models to satisfy.

## Outputs

| File | Purpose |
|------|---------|
| `cases.jsonl` | Evolved copy of the parent cases |
| `manifest.json` | Evolution ID, parent dataset, source runs, prompt hash, and summary |
| `lineage.jsonl` | Source lineage for each updated checklist item |
| `trace_bundles.jsonl` | Failed-item evidence mined from completed traces |
| `trace_summaries.jsonl` | Per-trace LLM extraction results |
| `verification_flow_updates.jsonl` | Aggregated updates selected for synthesis |
| `evolution_failures.jsonl` | Extraction or aggregation failures |
| `evolution_report.json` | Run-level counts and source summary |

## Dry Run

`--dry-run` performs source collection and failure mining without model calls or dataset publication. It writes trace bundles and a report, making it suitable for checking source paths and signal volume before a paid evolution run.

```bash
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --output-dir data/agentic_sets/dry_run \
  --dry-run
```

Use a new output directory for each final publication so intermediate stage files cannot be confused with a different evolution run.

## Validation

```bash
python main.py --config config.yaml validate-evolved-data \
  --cases-file data/agentic_sets/evolved_001/cases.jsonl \
  --manifest data/agentic_sets/evolved_001/manifest.json
```

Validation checks JSONL structure, required case fields, non-empty prebuilt plans, todo IDs and enums, duplicate case IDs, and manifest existence. It does not measure whether a new verification flow is empirically harder; that requires a separate benchmark comparison.
