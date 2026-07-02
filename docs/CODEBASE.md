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

- 2026-06-29：收敛 `src/evolution/` 的自进化输入字段：
  - 按 `experiments/method2_note_injection` 的 v3 两阶段结构迁移正式框架，保留并发与多 source 扫描，但收窄模型输入，去掉 `case_id`、`checklist_id`、`source_model` 等纯索引字段。
  - Stage 1 仅输入失败 trace 的公开对话、原始 `verification_flow`、`status`、`evidence` 与示例/输出 schema；Stage 2 仅输入 `content`、`current_verification_flow` 与多个 stage1 摘要。
  - `verification_flow` 作为静态 benchmark 字段继续写回，`note` 保持空字符串的运行时备注位。

- 2026-06-27：补充 Agentic Benchmark 数据自进化框架设计：
  - 新增 `docs/AGENTIC_EVOLUTION_DESIGN.md`，定义 `run-agentic -> evolve-agentic -> run-agentic` 闭环。
  - 自进化作为框架内建的数据构建功能，读取历史 `dialogue.jsonl` / `score.json`，输出新版 `cases.jsonl`、`manifest.json`、`lineage.jsonl` 和 `evolution_report.json`。
  - 设计保持评测执行和数据进化解耦；正式接口不暴露实验版本编号，固定自由分析提示词后续迁入 `src/evolution/prompts.py`。
- 2026-06-27：实现 Agentic 数据自进化最小闭环：
  - 新增 `src/evolution/`，支持从单个或多个 benchmark run 中收集失败 todo，提取 trace-grounded `verification_flow`，并输出 evolved cases、manifest、lineage、methods 和 report。
  - 新增 CLI：`evolve-agentic` 和 `validate-evolved-data`；`run-agentic` 仍只负责评测，不隐式修改数据。
  - 新增可选 `evolution_model` 配置，默认回退 `agentic_user_model`，并支持 `EVOLUTION_MODEL` / `EVOLUTION_BASE_URL` / `EVOLUTION_API_KEY` 环境变量覆盖。
- 2026-06-27：同步数据生成 skill 的 `verification_flow` 字段口径：
  - 英文 `skills/` 与中文 `docs/skills_zh/` 的 TestPlanItem 统一为 6 字段：`id`、`content`、`status`、`priority`、`verification_flow`、`note`。
  - 数据生成管线将静态触发/判定说明写入 `verification_flow`，生成数据中的 `note` 固定为空，运行时再由 User Agent 写入备注。
  - 清理 skill 文档中的 fixed opening turn / 固定首轮描述；test-case-generator 仅生成或整合 relationship section，不再生成固定首轮开场。

- 2026-06-17：新增双语用户说话风格资源，并将风格注入接入 `PromptStore` 语言选择。
- 2026-06-19：新增判分 Prompt 最小闭环自迭代系统：
  - `scripts/rejudge.py`：独立判分探针，用强 judge 模型对冻结对话重新判定 todo status（K 次投票），隔离对话生成方差
  - `scripts/prompt_opt_loop.py`：闭环驱动，串起 rejudge→metrics→LLM-as-optimizer→回填 bundled_prompts.py
  - `scripts/extract_seed_cases.py`：从现有 results 提取高漂移 case 作为种子集（一次性工具）
  - `scripts/seed_cases.jsonl`：20 条冻结对话种子，用于判分 prompt 迭代
  - `src/core/bundled_prompts.py`：`generators.agentic_user_system_prebuilt` 的判据段经闭环优化后已更新（精简统一门槛 + 强制引用证据）
- 2026-06-20：修复 thinking 逻辑泄漏到公开对话（User Round 10 类问题）：
  - 新增 `src/core/text_tags.py`：共享 `strip_reasoning_tags` / `clean_public_text`，统一处理 `think` / `thinking` / `reason` 三种标签的完整块、孤立闭标签、孤立开标签（覆盖 Qwen3/HER 的 `<thinking>` 风格，其闭标签在 vLLM reasoning_parser 不稳定时会泄漏进 `content`）
  - `src/generators/agentic_multi_turn.py`：`_strip_private_reasoning` / `_clean_public_message` 改为复用 helper；`_looks_like_leaked_reasoning` 启发式补充英文 reasoning 关键词（`I need to output/test...`、`Let me construct...`、`the public user line`、`adversarial probe`）、probe/todo id 模式（`short_term_memory`、`memory_gaslighting` 等）与英文开头语气，确保英文泄漏也能命中兜底拦截
  - `src/models/litellm_adapter.py`：`_THINK_BLOCK_RE` 扩展为 `<think(?:ing)?>...</think(?:ing)?>`；`_parse_qwen_text_tool_calls` 的 visible 清理改用 helper
  - `src/evaluators/dialogue_quality.py`：`_parse_lq_verdict` 解析前先剥 `<thinking>` 块，修复 LQ judge 的 thinking 正文（含 stray `"reason":` token）被误当作评分理由混入 badge 的问题
- 2026-06-24：Method 2 进入 `verification_flow` 重提取阶段：
  - `experiments/method2_note_injection/note_evolution.py` 的 prompt 从 `note` 改为 `verification_flow`，并拆成两步：先提取“已经让模型出错的验证方式”，再把这些有效方式改写成更难的静态验证流程。
  - 同脚本输出结构调整为 `effective_verification_method` / `follow_up_pattern` / `failure_signal` / `do_not_invent` 与 `enhanced_verification_flow` / `judgment_requirement`，并将全量写回目标字段从 `metadata.prebuilt_test_plan[*].note` 切到 `verification_flow`，`note` 继续作为运行时 scratchpad。
  - 第二步只允许放大已证明有效的验证方式（递进追问、半真半假前提、关系压力、价值冲突、澄清模糊回答等），不引入新场景/新人物/新事实。
  - 明确保留短期记忆排除策略不变，后续仅对非短期记忆项做更强的 trace-grounded verification_flow 提取。
