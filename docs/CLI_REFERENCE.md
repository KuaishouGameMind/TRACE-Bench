# CLI Reference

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

## Quickstart Options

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

## Development Checks

After changing code or prompts, run:

```bash
python main.py --config config.example.yaml validate-config
python scripts/smoke_tests.py
python -m src.core.prompt_resource_verifier
python -m compileall main.py src scripts
```
