#!/bin/bash
# Agentic loop evaluation script for already configured model endpoints.
#
# Usage:
#   MODELS="model-a model-b" bash scripts/loop_eval.sh
#   bash scripts/loop_eval.sh --max-turns 15 model-a model-b
set -euo pipefail

MODELS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --max-turns)
      MAX_TURNS="$2"
      if ! [[ "$MAX_TURNS" =~ ^[0-9]+$ ]] || [ "$MAX_TURNS" -lt 1 ]; then
        echo "Invalid --max-turns: $MAX_TURNS (must be a positive integer)" >&2; exit 1
      fi
      shift 2
      ;;
    *)
      MODELS+=("$1")
      shift
      ;;
  esac
done

if [ "${#MODELS[@]}" -eq 0 ] && [ -n "${MODELS:-}" ]; then
  read -r -a MODELS <<< "${MODELS:-}"
fi

if [ "${#MODELS[@]}" -eq 0 ]; then
  echo "No models specified. Pass model names as arguments or set MODELS=\"model-a model-b\"." >&2
  exit 1
fi

if [ -n "${MAX_TURNS:-}" ]; then
  echo "agentic, max_turns=${MAX_TURNS}"
else
  echo "agentic, unlimited turns"
fi

for model_name in "${MODELS[@]}"; do
  run_id=$(basename "$model_name")
  if [ -n "${MAX_TURNS:-}" ]; then
    run_id="${run_id}_turns${MAX_TURNS}"
  fi

  echo "=== [$(date '+%H:%M:%S')] start: $run_id ==="
  CMD="python main.py --config config.yaml run-agentic --cases-file data/agentic/agentic_200.jsonl --run-id $run_id"
  if [ -n "${MAX_TURNS:-}" ]; then
    CMD="$CMD --agentic-max-turns --max-turns ${MAX_TURNS}"
  fi
  TARGET_MODEL="$model_name" $CMD

  echo "=== [$(date '+%H:%M:%S')] done: $run_id ==="
  echo ""
done

echo "All model evaluations completed."
