# 代码库概览

TRACE BENCH 是面向角色扮演模型的 Agentic Benchmark。一次运行会加载 Agentic 用例，用 Agentic User 驱动目标模型对话，记录工具调用进度，按 todo 完成度打分，并生成报告。

## 架构

- `main.py`：CLI 入口。
- `src/runner.py`：编排生成、评分、HTML 渲染和 leaderboard 输出。
- `src/core/`：配置加载、PromptStore、schema、数据加载、IO、进度、校验和用户说话风格注入。
- `src/generators/`：Agentic User 对话循环和工具调用校验。
- `src/evaluators/`：辅助语言质量评估。
- `src/models/`：LiteLLM 适配器。
- `src/reporters/`：确定性评分、HTML 视图和 leaderboard 写入。
- `data/agentic/`：默认 benchmark 用例。
- `data/user/user_speaking_styles/`：用户说话风格注入资源，按语言分目录。

## 语言资源

运行时语言由配置中的 `prompts.language` 选择。`src/core/prompt_store.py` 持有当前语言，并通过 `get_prompt_store().language` 暴露。

- Bundled prompts 位于 `src/core/bundled_prompts.py`，按 `en` 和 `zh` 两层 key 组织。
- 外部 prompt root 使用 `<root>/en/` 和 `<root>/zh/` 目录。
- 用户说话风格使用 `data/user/user_speaking_styles/en/` 和 `data/user/user_speaking_styles/zh/` 目录。
- `src/core/style_injector.py` 复用 `get_prompt_store().language`，因此 `prompts.language: en` 选择英文说话风格，`prompts.language: zh` 选择中文说话风格。

## 验证

修改代码、prompt 或风格资源后运行：

```bash
python main.py --config config.example.yaml validate-config
python scripts/smoke_tests.py
python -m src.core.prompt_resource_verifier
python -m compileall main.py src scripts
```

## 变更记录

- 2026-06-17：新增双语用户说话风格资源，并将风格注入接入 `PromptStore` 语言选择。
