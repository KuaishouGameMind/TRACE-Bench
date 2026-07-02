# TRACE BENCH: Task-driven Roleplay Agentic Checklist Evaluation

TRACE BENCH 是一个面向角色扮演模型的 agentic benchmark。它不再依赖静态单轮问题或普通多轮 Judge 打分，而是让一个 Agentic User 主动和被测角色对话、维护结构化 todo、判断何时结束，并用确定性的任务完成率评估模型是否真正完成了角色扮演场景中的目标。

框架还内置了 Agentic 数据自进化能力：你可以把一个或多个已经跑完的 benchmark 结果喂回 `evolve-agentic`，它会基于 trace 提取失败信号，按 `case_id + todo_id` 做两阶段聚合，生成下一版可继续评测的数据集。

English documentation: [../README.md](../README.md)

## 框架概览

一次完整评测包含五步：

1. 从 `data/agentic/agentic_200.jsonl` 加载 Agentic cases。
2. 用 `target_model` 作为被测角色扮演模型，用 `agentic_user_model` 作为主动对话用户。
3. Agentic User 在多轮对话中调用 `todo_list` 更新测试状态，并在完成后调用 `finish_conversation`。
4. 框架根据 case 中的 `metadata.prebuilt_test_plan` 计算确定性完成率。
5. 输出 `dialogue.jsonl`、`score.json`、HTML 可视化和 leaderboard 汇总。

核心特性：

- Agentic-only：开源版本聚焦 Agentic User 多轮评测，旧 single-turn 和普通 multi-turn Judge 流程已移除。
- 单 target：一次运行评测一个角色扮演模型，配置入口是 `target_model`。
- 可续跑：生成阶段按 `test_id` 跳过已有 `dialogue.jsonl` 记录。
- 默认不限轮数：agentic 对话默认由 `finish_conversation` 结束；只有显式传 `--agentic-max-turns` 才启用 max turns。
- 确定性主指标：主分数是 `agentic_todo_completion`，语言质量只作为辅助 metadata。
- LiteLLM-first：模型调用通过 LiteLLM，默认支持 OpenAI-compatible endpoint，也可按 LiteLLM 文档配置其他 provider。
- 稳定高吞吐：生成、评分和续跑路径使用 buffered JSONL 写入、`orjson` 快速 JSON 处理、`jsonlines` JSONL 读写，以及 `tenacity` retry/backoff。
- 内置 prompt：默认 prompt 位于 `src/core/bundled_prompts.py`，支持 `en` / `zh`。
- 内置数据自进化：`evolve-agentic` 支持单个 run 和多个 run 聚合输入，输出带 lineage 的新数据集版本。

## 安装

建议使用项目内虚拟环境：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

如果你已经有自己的 Python 环境，也可以直接安装依赖：

```bash
pip install -r requirements.txt
```

## 配置

复制配置模板：

```bash
cp config.example.yaml config.yaml
cp .env.example .env
```

在 `.env` 中填写 endpoint、API key 和模型名。OpenAI-compatible endpoint 可直接使用：

```bash
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_API_KEY=YOUR_API_KEY_HERE
TARGET_MODEL=your-roleplay-model-name
AGENTIC_USER_MODEL=your-agentic-user-model-name
```

如果使用 Anthropic、Gemini、Bedrock 等 LiteLLM 支持的 provider，可以按 LiteLLM 官方文档设置 provider-native 环境变量；TRACE BENCH 只要求 `TARGET_MODEL` 和 `AGENTIC_USER_MODEL` 能被 LiteLLM 识别。

`TARGET_MODEL` 是被测角色扮演模型。`AGENTIC_USER_MODEL` 是主动对话的 User Agent，也会复用为语言质量 LLM evaluator。

`config.yaml` 中最常改的字段：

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

`params` 会原样透传给 LiteLLM。不同模型的 thinking / reasoning 参数不在框架里硬编码映射，而是按 provider 文档配置，例如 Qwen/vLLM 常用 `extra_body.chat_template_kwargs.enable_thinking`，GPT-OSS 或其他 reasoning 模型可使用它们在 LiteLLM 中支持的 `reasoning_effort` / `reasoning_*` 参数。

### 模型能力要求

- `target_model`：被测角色扮演模型，只需要支持普通 chat completion。
- `agentic_user_model`：主动测试用户，必须支持 tool calling，或能输出框架可解析的 `<tool_call>...</tool_call>` 文本。
- LQ evaluator：复用 `agentic_user_model`，需要能稳定输出 `{ "verdict": "good|bad", "reason": "..." }` 形式的 JSON。
- 第三方网关：可以使用 OpenAI-compatible endpoint；只要 LiteLLM 能调用且 Agentic User 的 tool calling 能跑通即可。

如果某个 provider/model 不支持 tools，生成阶段可能无法更新 todo 或调用 `finish_conversation`。建议先用 `python scripts/smoke_tests.py` 验证本地逻辑，再用少量 cases 做 API smoke。

Agentic 默认不设置 `max_turns`。需要强制轮数上限时，在 `config.yaml` 中加入：

```yaml
agentic:
  max_turns: 20
```

运行时再显式加 `--agentic-max-turns`。

## 快速开始

先验证配置和本地 smoke：

`validate-config` 只做本地结构与资源检查，不会探测模型端点。模型名缺失会直接报错，不再回退到默认值。

```bash
python main.py --config config.yaml validate-config
python scripts/smoke_tests.py
```

启动一次完整评测：

```bash
python main.py --config config.yaml run-agentic
```

默认输出到 `results/<UTC timestamp>/`：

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

使用指定 run id：

```bash
python main.py --config config.yaml run-agentic --run-id qwen3_eval
```

使用自定义 case 文件：

```bash
python main.py --config config.yaml run-agentic \
  --cases-file data/agentic/my_cases.jsonl
```

启用轮数上限：

```bash
python main.py --config config.yaml run-agentic \
  --agentic-max-turns \
  --max-turns 20
```

## 常用命令

```bash
# 校验配置、数据和内置 prompt
python main.py --config config.yaml validate-config

# 无 API 本地 smoke test
python scripts/smoke_tests.py

# 完整生成、评分、HTML、leaderboard
python main.py --config config.yaml run-agentic

# 只生成 dialogue.jsonl
python main.py --config config.yaml generate-agentic-multi-turn \
  --output results/dev/target/dialogue.jsonl

# 对已有 dialogue.jsonl 评分
python main.py --config config.yaml evaluate-agentic \
  --responses results/dev/target/dialogue.jsonl \
  --output results/dev/target/score.json

# 单独重算语言质量 metadata
python main.py --config config.yaml evaluate-language-quality \
  --responses results/dev/target/dialogue.jsonl

# 如果传入 --rebuild，还会重建 score / HTML / leaderboard；此时请确保
# --cases-file 与被重建的 dialogue 文件一致。

# 渲染 HTML
python main.py --config config.yaml render-agentic-html \
  --responses results/dev/target/dialogue.jsonl \
  --output-dir results/dev/target/html_view

# 生成 leaderboard
python main.py --config config.yaml agentic-leaderboard \
  --run-dir results/dev \
  --output results/dev/leaderboard.md

# 从一个或多个已完成 run 生成新的 benchmark 数据
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --run-dir results/run_b \
  --output-dir data/agentic_sets/free_start_200/evolved_001

# 校验自进化后的数据文件
python main.py --config config.yaml validate-evolved-data \
  --cases-file data/agentic_sets/free_start_200/evolved_001/cases.jsonl \
  --manifest data/agentic_sets/free_start_200/evolved_001/manifest.json
```

## 数据格式

默认 benchmark 数据：

```text
data/agentic/agentic_200.jsonl
```

每行是一个 Agentic case，核心字段包括：

- `id`
- `dimension`
- `character_id`
- `character_system_prompt`
- `user_system_prompt`
- `metadata.prebuilt_test_plan`

默认数据集的 `id` 使用稳定匿名编号：`case_001` 到 `case_200`，`dimension` 统一为 `roleplay`。生成输出中的 `test_id` 直接来自输入 `id`，用于断点续跑和评分对齐。

对于 `evaluate-language-quality --rebuild`，请确保 `--cases-file` 与要重建的 dialogue 文件一致。该命令会先重算语言质量 metadata，再用同一份响应文件重建 score / HTML / leaderboard。

`metadata.prebuilt_test_plan` 是评分分母。Agentic User 对话过程中维护 `metadata.agentic_final_todos`，评分时只统计 prebuilt plan 中对应 id 的完成状态。

字段定义见上文数据格式说明。

## 评分

主指标：

```text
agentic_todo_completion = completed_prebuilt_todos / total_prebuilt_todos * 100
```

`score.json` 会包含 micro / macro score、case-level 分数、completion breakdown 和语言质量辅助统计。语言质量包括：

- length：英文按单词数，中文/CJK 或混合文本按字符数。
- diversity：检测对话回复相似度。
- LQ verdict：复用 `agentic_user_model` 做结构化语言质量判断。

主排名仍以 todo completion 为准。

## 输出说明

- `target/dialogue.jsonl`：逐条 case 的完整对话、agent trace、final todos 和 metadata。
- `target/score.json`：确定性评分和语言质量汇总。
- `target/html_view/index.html`：可浏览的静态对话报告。
- `leaderboard.md` / `leaderboard.json`：本次 run 的汇总表。

`dialogue.jsonl` 是 append-only，重复运行同一个输出路径时会跳过已存在的 `test_id`，适合中断后续跑。

大规模运行时，框架会缓冲写入 `dialogue.jsonl`，并使用 `jsonlines` / `orjson` 处理 JSONL/JSON，降低 IO 开销。模型调用失败会按 `concurrency.retry` 和 `concurrency.retry_delay` 做指数退避重试，以减少偶发网络或 provider 抖动对整条 case 的影响。

## Prompt 和工具 Schema

默认 prompt 内置在 `src/core/bundled_prompts.py`，通过 `prompts.language` 切换语言：

```yaml
prompts:
  language: en
```

如需使用外部 prompt 目录，可在 `config.yaml` 中设置 `prompts.root`。编辑 prompt 或工具描述后建议运行：

```bash
python -m src.core.prompt_resource_verifier
```

Agentic User 可调用两个工具：

- `todo_list`：更新当前 todo 状态。
- `finish_conversation`：结束对话并说明原因。

工具参数 schema 由 `src/generators/agentic_tools.py` 中的 Pydantic model 生成，运行时会校验非法 tool args，避免脏数据直接进入评分状态。

## 项目结构

```text
.
├── main.py                         # CLI 入口
├── config.example.yaml             # 配置模板
├── .env.example                    # 环境变量模板
├── data/agentic/agentic_200.jsonl   # 默认 Agentic cases
├── docs/                           # 中文 README 和中文 skills 文档
├── scripts/smoke_tests.py           # 无 API 本地验证
├── skills/                          # 英文 case/skill 资产
└── src/
    ├── runner.py                    # 编排生成、评分、HTML、leaderboard
    ├── core/                        # 配置、schema、prompt、loader、IO、progress
    ├── generators/                  # Agentic User 多轮 loop 和工具校验
    ├── evaluators/                  # 语言质量评估
    ├── models/                      # LiteLLM model adapter
    └── reporters/                   # scoring、HTML、leaderboard
```

## 开发检查

修改代码或 prompt 后建议运行：

```bash
python main.py --config config.example.yaml validate-config
python scripts/smoke_tests.py
python -m src.core.prompt_resource_verifier
python -m compileall main.py src scripts
```

## 许可证

本项目采用 MIT 许可证。详见 [LICENSE](../LICENSE)。

生成文件默认已 gitignore，包括 `results/`、`responses/`、`results_runs/`、`logs/`、`*.cache.jsonl`、`.env` 和 `config.yaml`。
