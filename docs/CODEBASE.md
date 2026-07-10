# Codebase Overview

This document is the entry point for reading and modifying TRACE BENCH. User-facing commands and formats remain documented in the linked guides under `docs/`.

## Overview

TRACE BENCH is a Python 3.10+ CLI for active, checklist-based roleplay evaluation. It runs an Agentic User against one target model, records public dialogue and private evaluation state, scores a fixed prebuilt checklist, and produces JSON, Markdown, and static HTML reports.

## Technology

- LiteLLM for model-provider routing
- Pydantic 2 for case, tool, dialogue, score, and leaderboard validation
- YAML and `.env` for configuration
- `ThreadPoolExecutor`, Tenacity, and optional RPM limiting for concurrent model calls
- `orjson` and `jsonlines` for JSON/JSONL IO
- Rich and tqdm for terminal progress

## Directory Structure

```text
.
├── main.py                 # argparse CLI and top-level command flow
├── config.example.yaml     # Runtime configuration template
├── data/                   # Default cases and user speaking styles
├── docs/                   # User, format, architecture, and design docs
├── scripts/                # Smoke tests and experiment helpers
├── skills/                 # Case-construction assets
└── src/
    ├── runner.py           # Shared benchmark/evolution orchestration
    ├── core/               # Config, schemas, prompts, IO, concurrency
    ├── generators/         # Agentic User loop and tool validation
    ├── evaluators/         # Length, diversity, and language quality
    ├── evolution/          # Failure mining and verification refinement
    ├── models/             # LiteLLM adapter
    └── reporters/          # Deterministic scoring, HTML, leaderboard
```

## Runtime Flow

1. `main.py` loads configuration and dispatches a CLI command.
2. `BenchmarkRunner` loads and filters cases, constructs model adapters, and schedules case generation.
3. `agentic_multi_turn.py` initializes todos from `metadata.prebuilt_test_plan`, runs the Agentic User/target dialogue, and records state transitions and evidence.
4. `dialogue_quality.py` adds response length, diversity, and LLM language-quality metadata.
5. `agentic_scoring.py` scores only IDs from the fixed prebuilt checklist; runtime-added todos do not change the denominator.
6. Reporters write `score.json`, static HTML, and Markdown/JSON leaderboards.

## Module Boundaries

- `core` has no benchmark-policy dependency; it owns reusable configuration, validation, prompt, IO, and concurrency primitives.
- `models` translates provider responses into the internal content/tool/token contract.
- `generators` owns dialogue and todo state transitions, but not final aggregate scoring.
- `evaluators` annotates response quality without changing checklist completion.
- `reporters` converts completed records into stable user-facing artifacts.
- `evolution` consumes completed artifacts and produces a versioned dataset copy; it does not participate in normal generation.

## Key Decisions

- **Fixed denominator:** prebuilt todo IDs define comparable scoring across target models.
- **Private evaluation state:** Agentic User reasoning, tool results, and todo state do not enter the public roleplay dialogue.
- **Evidence-gated termination:** normal completion uses `finish_conversation`; explicit turn limits and runtime errors remain possible terminal paths.
- **Resumable generation:** existing `test_id` rows are skipped when appending to the same `dialogue.jsonl`.
- **Provider-neutral calls:** provider-specific parameters pass through LiteLLM rather than being reimplemented in TRACE BENCH.
- **Trace-grounded evolution:** evolution updates verification flows for existing failed checklist items without rewriting role profiles or checklist content.

## Development Checks

```bash
TARGET_MODEL=smoke-target \
AGENTIC_USER_MODEL=smoke-agent \
python main.py --config config.example.yaml \
  validate-config --skip-endpoint-check

python scripts/smoke_tests.py
python -m src.core.prompt_resource_verifier
python -m compileall main.py src scripts
```

The repository currently uses a self-contained smoke test rather than a separate pytest suite.

## Related Documents

- [CLI Reference](CLI_REFERENCE.md)
- [Data Format](DATA_FORMAT.md)
- [Scoring](SCORING.md)
- [Prompts and Tools](PROMPTS_AND_TOOLS.md)
- [Model Requirements](MODEL_REQUIREMENTS.md)
- [Agentic Evolution Design](AGENTIC_EVOLUTION_DESIGN.md)

## Change Record

- 2026-07-10: Added the architecture entry point and documented the benchmark and evolution boundaries.
