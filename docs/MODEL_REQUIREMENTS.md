# Model Requirements

- `target_model`: the roleplay model under evaluation; regular chat completion is enough.
- `agentic_user_model`: the active test user; must support tool calling, or produce `<tool_call>...</tool_call>` text that the framework can parse.
- LQ evaluator: reuses `agentic_user_model`; should reliably output JSON in the form `{ "verdict": "good|bad", "reason": "..." }`.
- Third-party gateways: OpenAI-compatible endpoints are supported; the practical requirement is that LiteLLM can call the model and the Agentic User tool-calling path works.

If a provider/model does not support tools, generation may fail to update todos or call `finish_conversation`. Run `python scripts/smoke_tests.py` for local logic first, then do a small API smoke run before large evaluations.

## Turn Cap

Agentic runs do not use `max_turns` by default. To enforce a turn cap, add this to `config.yaml`:

```yaml
agentic:
  max_turns: 20
```

Then pass `--agentic-max-turns` at runtime.
