# Prompts and Tool Schemas

## Bundled Prompts

Default prompts are bundled in `src/core/bundled_prompts.py`. Switch language with `prompts.language`:

```yaml
prompts:
  language: en
```

To use an external prompt directory, set `prompts.root` in `config.yaml`. After editing prompt definitions or tool descriptions, run:

```bash
python -m src.core.prompt_resource_verifier
```

## Agentic User Tools

The Agentic User can call two tools:

- `todo_list`: update current todo state.
- `finish_conversation`: end the conversation and provide the reason.

Tool parameter schemas are generated from Pydantic models in `src/generators/agentic_tools.py`. Runtime validation rejects invalid tool arguments before they mutate todo state or affect scoring.
