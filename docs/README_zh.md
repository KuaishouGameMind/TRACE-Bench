# TRACE BENCH: Task-driven Roleplay Agentic Checklist Evaluation

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](../LICENSE)
[![arXiv](https://img.shields.io/badge/arXiv-coming_soon-b31b1b.svg)]()

**TRACE BENCH** 是一个面向角色扮演模型的 agentic benchmark。它不再依赖静态单轮问题或普通多轮 Judge 打分，而是让一个 **Agentic User** 主动和被测角色对话、维护结构化 todo、判断何时结束，并用确定性的任务完成率评估模型是否真正完成了角色扮演场景中的目标。框架还内置了 **Agentic 数据自进化**能力——把已完成的 benchmark 结果喂回 `evolve-agentic`，基于 trace 提取失败信号，生成下一版可继续评测的数据集。

[English Documentation](../README.md)

## 架构

```
┌──────────┐    ┌──────────────┐    ┌───────────┐    ┌──────────┐    ┌──────────────┐
│ 1. 加载  │───▶│ 2. 生成      │───▶│ 3. 评分    │───▶│ 4. HTML  │───▶│ 5. 排行榜    │
│  Cases   │    │  多轮对话     │    │  Todo      │    │  报告     │    │  汇总         │
│  JSONL   │    │              │    │  完成率     │    │  视图     │    │  .md / .json  │
└──────────┘    └──────────────┘    └───────────┘    └──────────┘    └──────────────┘
                      │
                      ▼
              ┌──────────────┐
              │ Agentic User  │
              │ • todo_list   │
              │ • finish_conv │
              └──────────────┘
```

## 核心特性

- **Agentic 评测**：主动 User Agent 通过工具调用驱动多轮对话，而非静态 prompt
- **确定性评分**：主指标 `agentic_todo_completion` 基于 prebuilt test plan 计算
- **内置数据自进化**：`evolve-agentic` 从历史 run 中提取失败信号，生成更难的数据集
- **可续跑**：生成阶段按 `test_id` 跳过已有 `dialogue.jsonl` 记录
- **默认不限轮数**：对话由 `finish_conversation` 结束（可选 max-turns 上限）
- **LiteLLM-first**：模型调用通过 LiteLLM，默认支持 OpenAI-compatible endpoint
- **稳定高吞吐**：buffered JSONL 写入、`orjson`、`jsonlines`、`tenacity` retry/backoff
- **双语支持**：内置 prompt 支持 `en` / `zh`，用户说话风格按语言分目录

## 快速开始

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置
cp config.example.yaml config.yaml
cp .env.example .env
# 在 .env 中填写 OPENAI_BASE_URL, OPENAI_API_KEY, TARGET_MODEL, AGENTIC_USER_MODEL

# 3. 验证
python main.py --config config.yaml validate-config
python scripts/smoke_tests.py

# 4. 运行评测
python main.py --config config.yaml run-agentic

# 5. 数据自进化
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --output-dir data/agentic_sets/evolved_001
```

## 安装

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 配置

在 `.env` 中设置模型 endpoint 和 API key：

```bash
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_API_KEY=YOUR_API_KEY_HERE
TARGET_MODEL=your-roleplay-model-name
AGENTIC_USER_MODEL=your-agentic-user-model-name
```

- `TARGET_MODEL` — 被测角色扮演模型
- `AGENTIC_USER_MODEL` — 主动对话的 User Agent（也复用为语言质量评估器）

使用 Anthropic、Gemini、Bedrock 等 LiteLLM 支持的 provider 时，按 LiteLLM 文档设置 provider-native 环境变量。详见 [模型要求](MODEL_REQUIREMENTS.md)。

## 基本用法

```bash
# 完整评测
python main.py --config config.yaml run-agentic

# 指定 run id
python main.py --config config.yaml run-agentic --run-id qwen3_eval

# 自定义 case 文件
python main.py --config config.yaml run-agentic --cases-file data/agentic/my_cases.jsonl

# 数据自进化
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --run-dir results/run_b \
  --output-dir data/agentic_sets/evolved_001
```

完整 CLI 参考见 [CLI_REFERENCE.md](CLI_REFERENCE.md)。

## 输出结构

```text
results/<RUN_ID>/
├── leaderboard.md
├── leaderboard.json
└── target/
    ├── dialogue.jsonl       # 完整对话、agent trace、final todos
    ├── score.json           # 确定性评分 + 语言质量汇总
    └── html_view/
        ├── index.html       # 可浏览的静态对话报告
        └── *.html
```

## 截图

<!-- TODO: 添加 HTML 报告截图 -->
![HTML Report](assets/report_screenshot.png)

## 文档

| 文档 | 说明 |
|------|------|
| [CLI 参考](CLI_REFERENCE.md) | 所有命令和选项 |
| [数据格式](DATA_FORMAT.md) | Case schema 和字段定义 |
| [评分说明](SCORING.md) | 主指标、语言质量、输出文件 |
| [Prompt 与工具](PROMPTS_AND_TOOLS.md) | 内置 prompt 和 Agentic User 工具 schema |
| [模型要求](MODEL_REQUIREMENTS.md) | 模型能力要求和轮数上限 |
| [自进化设计](AGENTIC_EVOLUTION_DESIGN.md) | 数据自进化框架设计 |
| [代码库概览](CODEBASE.md) | 架构和模块指南 |

## 项目结构

```text
.
├── main.py                         # CLI 入口
├── config.example.yaml             # 配置模板
├── .env.example                    # 环境变量模板
├── data/agentic/agentic_200.jsonl  # 默认 Agentic cases
├── docs/                           # 文档
├── scripts/smoke_tests.py          # 无 API 本地验证
├── skills/                         # 英文 case/skill 资产
└── src/
    ├── runner.py                   # 编排生成、评分、HTML、leaderboard
    ├── core/                       # 配置、schema、prompt、loader、IO、progress
    ├── generators/                 # Agentic User 多轮 loop 和工具校验
    ├── evaluators/                 # 语言质量评估
    ├── models/                     # LiteLLM model adapter
    └── reporters/                  # scoring、HTML、leaderboard
```

## 引用

如果你在研究中使用了 TRACE BENCH，请引用：

```bibtex
@misc{tracebench,
  title = {{TRACE BENCH}: Task-driven Roleplay Agentic Checklist Evaluation},
  author = {},
  year = {2026},
  howpublished = {\\url{https://github.com/...}},
}
```

## 许可证

本项目采用 MIT 许可证。详见 [LICENSE](../LICENSE)。
