# <img src="asset/logo.png" alt="Logo" height="40"> TRACE BENCH: Task-driven Roleplay Agentic Checklist Evaluation

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![arXiv](https://img.shields.io/badge/arXiv-coming_soon-b31b1b.svg)]()

**TRACE BENCH** is an agentic benchmark for evaluating roleplay models. Instead of static single-turn prompts or ordinary multi-turn Judge scoring, it uses an **Agentic User** to actively converse with the target roleplay character, maintain a structured todo list, decide when the interaction is complete, and score whether the model completed the expected roleplay tasks. The framework also includes built-in **Agentic data evolution** — feed completed benchmark runs back into `evolve-agentic` to extract trace-grounded verification strategies and publish a new version of the dataset.

[中文文档](docs/README_zh.md)

## Architecture

<p align="center">
  <img src="asset/cartoon.png" alt="TRACE BENCH Framework" width="700">
</p>



## Key Features

- **Agentic evaluation**: an active User Agent drives multi-turn dialogue with tool calls, not static prompts
- **Deterministic scoring**: primary metric is `agentic_todo_completion` against a prebuilt test plan
- **Built-in data evolution**: `evolve-agentic` extracts failure signals from completed runs and publishes harder datasets
- **Resumable generation**: existing `test_id` rows in `dialogue.jsonl` are skipped on rerun
- **Unbounded turns**: dialogue ends only when the User Agent calls `finish_conversation` (optional max-turns cap)
- **LiteLLM-first**: model calls routed through LiteLLM; OpenAI-compatible endpoints work by default
- **Stable high-throughput IO**: buffered JSONL writes, `orjson`, `jsonlines`, and `tenacity` retry/backoff
- **Bilingual**: bundled prompts support `en` / `zh`; user speaking styles per language

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure
cp config.example.yaml config.yaml
cp .env.example .env
# Fill in OPENAI_BASE_URL, OPENAI_API_KEY, TARGET_MODEL, AGENTIC_USER_MODEL in .env

# 3. Validate
python main.py --config config.yaml validate-config
python scripts/smoke_tests.py

# 4. Run benchmark
python main.py --config config.yaml run-agentic

# 5. Evolve data from completed runs
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --output-dir data/agentic_sets/evolved_001
```

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Set model endpoints and API keys in `.env`:

```bash
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_API_KEY=YOUR_API_KEY_HERE
TARGET_MODEL=your-roleplay-model-name
AGENTIC_USER_MODEL=your-agentic-user-model-name
```

- `TARGET_MODEL` — the roleplay model under evaluation
- `AGENTIC_USER_MODEL` — the active User Agent (also reused for language-quality evaluation)

For Anthropic, Gemini, Bedrock, or other LiteLLM-supported providers, set the provider-native environment variables documented by LiteLLM. See [Model Requirements](docs/MODEL_REQUIREMENTS.md) for details.

## Basic Usage

```bash
# Full benchmark run
python main.py --config config.yaml run-agentic

# With fixed run id
python main.py --config config.yaml run-agentic --run-id qwen3_eval

# With custom case file
python main.py --config config.yaml run-agentic --cases-file data/agentic/my_cases.jsonl

# Evolve benchmark data
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --run-dir results/run_b \
  --output-dir data/agentic_sets/evolved_001
```

For the full CLI reference, see [docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md).

## Output Structure

```text
results/<RUN_ID>/
├── leaderboard.md
├── leaderboard.json
└── target/
    ├── dialogue.jsonl       # Full dialogue, agent trace, final todos
    ├── score.json           # Deterministic scores + language-quality summary
    └── html_view/
        ├── index.html       # Static browsable dialogue report
        └── *.html
```

## Screenshot

<!-- TODO: add HTML report screenshot -->
![HTML Report](docs/assets/report_screenshot.png)

## Documentation

| Document | Description |
|----------|-------------|
| [CLI Reference](docs/CLI_REFERENCE.md) | All commands and options |
| [Data Format](docs/DATA_FORMAT.md) | Case schema and field definitions |
| [Scoring](docs/SCORING.md) | Primary metric, language quality, outputs |
| [Prompts & Tools](docs/PROMPTS_AND_TOOLS.md) | Bundled prompts and Agentic User tool schemas |
| [Model Requirements](docs/MODEL_REQUIREMENTS.md) | Model capabilities and turn cap |
| [Agentic Evolution Design](docs/AGENTIC_EVOLUTION_DESIGN.md) | Data evolution framework design |
| [Codebase Overview](docs/CODEBASE.md) | Architecture and module guide |

## Project Layout

```text
.
├── main.py                         # CLI entry point
├── config.example.yaml             # Config template
├── .env.example                    # Environment template
├── data/agentic/agentic_200.jsonl  # Default Agentic cases
├── docs/                           # Documentation
├── scripts/smoke_tests.py          # Local no-API validation
├── skills/                         # English case/skill assets
└── src/
    ├── runner.py                   # Generation, scoring, HTML, leaderboard orchestration
    ├── core/                       # Config, schema, prompt, loader, IO, progress utilities
    ├── generators/                 # Agentic User loop and tool validation
    ├── evaluators/                 # Language-quality evaluation
    ├── models/                     # LiteLLM model adapter
    └── reporters/                  # Scoring, HTML, leaderboard writers
```

## Citation

If you use TRACE BENCH in your research, please cite:

```bibtex
@misc{tracebench,
  title = {{TRACE BENCH}: Task-driven Roleplay Agentic Checklist Evaluation},
  author = {},
  year = {2026},
  howpublished = {\\url{https://github.com/...}},
}
```

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for the full text.
