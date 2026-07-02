# Data Format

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
