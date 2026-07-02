# Scoring

## Primary Metric

```text
agentic_todo_completion = completed_prebuilt_todos / total_prebuilt_todos * 100
```

`score.json` includes micro / macro scores, case-level scores, completion breakdowns, and auxiliary language-quality summaries.

## Language Quality

Language quality includes:

- **length**: English is counted by words; Chinese/CJK or mixed text is counted by characters.
- **diversity**: detects overly similar dialogue replies.
- **LQ verdict**: reuses `agentic_user_model` for structured language-quality judgment.

The primary ranking remains todo completion.

## Outputs

- `target/dialogue.jsonl`: full dialogue, agent trace, final todos, and metadata per case.
- `target/score.json`: deterministic scores and language-quality summary.
- `target/html_view/index.html`: static browsable dialogue report.
- `leaderboard.md` / `leaderboard.json`: run-level summary table.

`dialogue.jsonl` is append-only. Rerunning with the same output path skips existing `test_id` rows, which makes interrupted runs resumable.

For large runs, the framework buffers `dialogue.jsonl` writes and uses `jsonlines` / `orjson` for JSONL/JSON handling to reduce IO overhead. Model calls are retried with exponential backoff according to `concurrency.retry` and `concurrency.retry_delay`, reducing the impact of transient network or provider failures on individual cases.
