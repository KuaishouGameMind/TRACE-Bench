# TRACE BENCH: Task-driven Roleplay Agentic Checklist Evaluation

TRACE BENCH is an agentic benchmark for evaluating roleplay models. Instead of static single-turn prompts or ordinary multi-turn Judge scoring, it uses an Agentic User to actively converse with the target roleplay character, maintain a structured todo list, decide when the interaction is complete, and score whether the model completed the expected roleplay tasks.

The framework now also includes built-in Agentic data evolution. You can feed one or more completed benchmark runs back into `evolve-agentic` to extract trace-grounded verification strategies, aggregate them by `case_id + todo_id`, and publish a new version of the dataset for the next benchmark round.

中文文档: [docs/README_zh.md](docs/README_zh.md)

## Framework Overview

A full benchmark run follows five steps:

1. Load Agentic cases from `data/agentic/agentic_200.jsonl`.
2. Run the target roleplay model as `target_model` and the active user model as `agentic_user_model`.
3. Let the Agentic User update test progress with `todo_list` and end the dialogue with `finish_conversation`.
4. Score deterministic task completion against `metadata.prebuilt_test_plan`.
5. Write `dialogue.jsonl`, `score.json`, HTML views, and leaderboard summaries.

Key properties:

- Agentic-only: the open-source version focuses on Agentic User multi-turn evaluation. Legacy single-turn and ordinary multi-turn Judge flows have been removed.
- Single target: each run evaluates one roleplay model through `target_model`.
- Resumable generation: existing `test_id` rows in `dialogue.jsonl` are skipped on rerun.
- Unbounded by default: agentic dialogue normally ends only when the User Agent calls `finish_conversation`; max turns are used only when `--agentic-max-turns` is passed explicitly.
- Deterministic primary metric: the main score is `agentic_todo_completion`; language quality is auxiliary metadata.
- LiteLLM-first: model calls are routed through LiteLLM. OpenAI-compatible endpoints work by default, and other providers can be configured according to LiteLLM docs.
- Stable high-throughput IO: generation, scoring, and resume paths use buffered JSONL writes, fast `orjson` JSON handling, `jsonlines` JSONL IO, and `tenacity` retry/backoff.
- Bundled prompts: default prompts live in `src/core/bundled_prompts.py` and support `en` / `zh`.
- Built-in data evolution: `evolve-agentic` consumes one or more completed runs and publishes a new dataset version with lineage metadata.

## Installation

Using a project-local virtual environment is recommended:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

If you already have a suitable Python environment, install dependencies directly:

```bash
pip install -r requirements.txt
```

## Configuration

Copy the templates:

```bash
cp config.example.yaml config.yaml
cp .env.example .env
```

Fill in endpoint, API key, and model names in `.env`. OpenAI-compatible endpoints can use:

```bash
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_API_KEY=YOUR_API_KEY_HERE
TARGET_MODEL=your-roleplay-model-name
AGENTIC_USER_MODEL=your-agentic-user-model-name
```

For Anthropic, Gemini, Bedrock, or other LiteLLM-supported providers, set the provider-native environment variables documented by LiteLLM. TRACE BENCH only requires `TARGET_MODEL` and `AGENTIC_USER_MODEL` to be model names LiteLLM can resolve.

`TARGET_MODEL` is the roleplay model under evaluation. `AGENTIC_USER_MODEL` is the active User Agent model and is also reused for LLM-based language-quality evaluation.

Common `config.yaml` fields:

```yaml
target_model:
  litellm_provider: openai
  params:
    temperature: 0.8
    max_tokens: 512
    extra_body:
      chat_template_kwargs:
        enable_thinking: false

agentic_user_model:
  litellm_provider: openai
  params:
    temperature: 0.6
    max_tokens: 4096
    extra_body:
      chat_template_kwargs:
        enable_thinking: true

prompts:
  language: en

paths:
  agentic_cases: data/agentic/agentic_200.jsonl

concurrency:
  agentic_multi_turn_workers: 32
  lq_workers: 32
  evolution_workers: 96
  retry: 3
  retry_delay: 2.0
  timeout: 120
```

`params` are passed through to LiteLLM unchanged. TRACE BENCH does not maintain its own provider-specific mapping for thinking / reasoning options. Configure those parameters according to provider and LiteLLM documentation. For example, Qwen/vLLM often uses `extra_body.chat_template_kwargs.enable_thinking`, while GPT-OSS or other reasoning models may use their LiteLLM-supported `reasoning_effort` / `reasoning_*` parameters.

### Model Requirements

- `target_model`: the roleplay model under evaluation; regular chat completion is enough.
- `agentic_user_model`: the active test user; must support tool calling, or produce `<tool_call>...</tool_call>` text that the framework can parse.
- LQ evaluator: reuses `agentic_user_model`; should reliably output JSON in the form `{ "verdict": "good|bad", "reason": "..." }`.
- Third-party gateways: OpenAI-compatible endpoints are supported; the practical requirement is that LiteLLM can call the model and the Agentic User tool-calling path works.

If a provider/model does not support tools, generation may fail to update todos or call `finish_conversation`. Run `python scripts/smoke_tests.py` for local logic first, then do a small API smoke run before large evaluations.

Agentic runs do not use `max_turns` by default. To enforce a turn cap, add this to `config.yaml`:

```yaml
agentic:
  max_turns: 20
```

Then pass `--agentic-max-turns` at runtime.

## Quickstart

Validate the configuration and run the local smoke test first:

`validate-config` checks local structure and resource availability only. It does not probe model endpoints. Missing model names fail fast instead of falling back to a default.

```bash
python main.py --config config.yaml validate-config
python scripts/smoke_tests.py
```

Run the full benchmark:

```bash
python main.py --config config.yaml run-agentic
```

By default, outputs are written to `results/<UTC timestamp>/`:

```text
results/<RUN_ID>/
├── leaderboard.md
├── leaderboard.json
└── target/
    ├── dialogue.jsonl
    ├── score.json
    └── html_view/
        ├── index.html
        └── *.html
```

Use a fixed run id:

```bash
python main.py --config config.yaml run-agentic --run-id qwen3_eval
```

Use a custom case file:

```bash
python main.py --config config.yaml run-agentic \
  --cases-file data/agentic/my_cases.jsonl
```

Enable a turn cap:

```bash
python main.py --config config.yaml run-agentic \
  --agentic-max-turns \
  --max-turns 20
```

## Main Commands

```bash
# Validate config, data, and bundled prompt resources
python main.py --config config.yaml validate-config

# Local no-API smoke test
python scripts/smoke_tests.py

# Full generation, scoring, HTML, and leaderboard run
python main.py --config config.yaml run-agentic

# Generate dialogue.jsonl only
python main.py --config config.yaml generate-agentic-multi-turn \
  --output results/dev/target/dialogue.jsonl

# Score an existing dialogue file
python main.py --config config.yaml evaluate-agentic \
  --responses results/dev/target/dialogue.jsonl \
  --output results/dev/target/score.json

# Recompute language-quality metadata only
python main.py --config config.yaml evaluate-language-quality \
  --responses results/dev/target/dialogue.jsonl

# If you pass --rebuild, also rebuild score / HTML / leaderboard and keep
# --cases-file aligned with the dialogue file you are rebuilding.

# Render HTML
python main.py --config config.yaml render-agentic-html \
  --responses results/dev/target/dialogue.jsonl \
  --output-dir results/dev/target/html_view

# Build leaderboard output
python main.py --config config.yaml agentic-leaderboard \
  --run-dir results/dev \
  --output results/dev/leaderboard.md

# Evolve benchmark data from one or more completed runs
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --run-dir results/run_b \
  --output-dir data/agentic_sets/free_start_200/evolved_001

# Validate evolved dataset files
python main.py --config config.yaml validate-evolved-data \
  --cases-file data/agentic_sets/free_start_200/evolved_001/cases.jsonl \
  --manifest data/agentic_sets/free_start_200/evolved_001/manifest.json
```

## Data Format

Default benchmark data:

```text
data/agentic/agentic_200.jsonl
```

Each line is an Agentic case. Core fields include:

- `id`
- `dimension`
- `character_id`
- `character_system_prompt`
- `user_system_prompt`
- `metadata.prebuilt_test_plan`

The default dataset uses stable anonymized ids from `case_001` to `case_200` and a unified `dimension` value of `roleplay`. Output `test_id` values are copied from input `id` and are used for resume and score alignment.

`metadata.prebuilt_test_plan` is the scoring denominator. During dialogue, the Agentic User maintains `metadata.agentic_final_todos`; scoring only counts matching todo ids from the prebuilt plan.

For `evaluate-language-quality --rebuild`, keep `--cases-file` aligned with the dialogue file being rebuilt. The command recomputes language-quality metadata first, then optionally rebuilds score / HTML / leaderboard from the same response file.

The data format and field definitions are described in the section above.

## Scoring

Primary metric:

```text
agentic_todo_completion = completed_prebuilt_todos / total_prebuilt_todos * 100
```

`score.json` includes micro / macro scores, case-level scores, completion breakdowns, and auxiliary language-quality summaries. Language quality includes:

- length: English is counted by words; Chinese/CJK or mixed text is counted by characters.
- diversity: detects overly similar dialogue replies.
- LQ verdict: reuses `agentic_user_model` for structured language-quality judgment.

The primary ranking remains todo completion.

## Outputs

- `target/dialogue.jsonl`: full dialogue, agent trace, final todos, and metadata per case.
- `target/score.json`: deterministic scores and language-quality summary.
- `target/html_view/index.html`: static browsable dialogue report.
- `leaderboard.md` / `leaderboard.json`: run-level summary table.

`dialogue.jsonl` is append-only. Rerunning with the same output path skips existing `test_id` rows, which makes interrupted runs resumable.

For large runs, the framework buffers `dialogue.jsonl` writes and uses `jsonlines` / `orjson` for JSONL/JSON handling to reduce IO overhead. Model calls are retried with exponential backoff according to `concurrency.retry` and `concurrency.retry_delay`, reducing the impact of transient network or provider failures on individual cases.

## Prompts And Tool Schemas

Default prompts are bundled in `src/core/bundled_prompts.py`. Switch language with `prompts.language`:

```yaml
prompts:
  language: en
```

To use an external prompt directory, set `prompts.root` in `config.yaml`. After editing prompt definitions or tool descriptions, run:

```bash
python -m src.core.prompt_resource_verifier
```

The Agentic User can call two tools:

- `todo_list`: update current todo state.
- `finish_conversation`: end the conversation and provide the reason.

Tool parameter schemas are generated from Pydantic models in `src/generators/agentic_tools.py`. Runtime validation rejects invalid tool arguments before they mutate todo state or affect scoring.

## Project Layout

```text
.
├── main.py                         # CLI entry point
├── config.example.yaml             # Config template
├── .env.example                    # Environment template
├── data/agentic/agentic_200.jsonl   # Default Agentic cases
├── docs/                           # Chinese README and Chinese skill docs
├── scripts/smoke_tests.py           # Local no-API validation
├── skills/                          # English case/skill assets
└── src/
    ├── runner.py                    # Generation, scoring, HTML, leaderboard orchestration
    ├── core/                        # Config, schema, prompt, loader, IO, progress utilities
    ├── generators/                  # Agentic User loop and tool validation
    ├── evaluators/                  # Language-quality evaluation
    ├── models/                      # LiteLLM model adapter
    └── reporters/                   # Scoring, HTML, leaderboard writers
```

## Development Checks

After changing code or prompts, run:

```bash
python main.py --config config.example.yaml validate-config
python scripts/smoke_tests.py
python -m src.core.prompt_resource_verifier
python -m compileall main.py src scripts
```

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for the full text.

Generated outputs are gitignored by default, including `results/`, `responses/`, `results_runs/`, `logs/`, `*.cache.jsonl`, `.env`, and `config.yaml`.
