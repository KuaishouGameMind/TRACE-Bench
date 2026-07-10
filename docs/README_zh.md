<h1 align="center">
  <img src="../asset/logo.png" alt="TRACE BENCH 标志" height="32" style="vertical-align: middle;">
  TRACE BENCH：任务驱动的角色扮演智能体清单评测
</h1>

<p align="center"><strong>快手 GameMind 实验室</strong></p>

<p align="center">
  <a href="https://kuaishou-gamemind.github.io/projects/trace_bench/">项目主页</a> ·
  <a href="https://kuaishou-gamemind.github.io/projects/trace_bench/paper/main.pdf">论文</a> ·
  <a href="../data/agentic/agentic_200.jsonl">数据集</a> ·
  <a href="../README.md">English</a>
</p>

<p align="center">
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.10+-blue.svg" alt="Python 3.10+"></a>
  <a href="../LICENSE"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/arXiv-coming_soon-b31b1b.svg" alt="arXiv 即将上线">
</p>

**TRACE BENCH** 用于评估角色扮演模型能否在自然多轮交互中满足固定的角色要求。一个 **Agentic User** 会主动验证每个清单项，在私有 todo 状态中记录证据，并在评测达到终态、显式轮数限制或运行错误时结束对话。因此，每个分数都能追溯到固定评测目标及其对话证据。

<p align="center">
  <img src="../asset/cartoon.png" alt="TRACE BENCH 框架" width="100%">
</p>

## 工作流程

1. 从角色设定与交互场景构建固定清单。
2. Agentic User 与被测角色扮演模型进行自适应多轮对话。
3. 在公开对话之外维护清单状态和支持证据。
4. 基于不变的预构建清单计算任务完成率。
5. 导出对话 trace、确定性分数、HTML 报告和排行榜。

Agentic User 使用两个工具：`todo_list` 更新私有清单状态，`finish_conversation` 在所有必要项目完成评估后请求结束对话。

## 快速开始

```bash
# 1. 创建环境并安装依赖
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. 创建本地配置
cp config.example.yaml config.yaml
cp .env.example .env
# 在 .env 中填写 OPENAI_BASE_URL、OPENAI_API_KEY、
# TARGET_MODEL 和 AGENTIC_USER_MODEL

# 3. 验证本地资源并运行无 API 检查
python main.py --config config.yaml validate-config
python scripts/smoke_tests.py

# 4. 完整评测前先运行小规模 API smoke test
python main.py --config config.yaml run-agentic \
  --sample 2 \
  --run-id smoke_test

# 5. 运行全部配置样例
python main.py --config config.yaml run-agentic
```

`TARGET_MODEL` 是被测角色扮演模型。`AGENTIC_USER_MODEL` 驱动主动评测，并复用于语言质量判断；该模型应支持工具调用，或能稳定输出框架支持的 `<tool_call>...</tool_call>` 格式。

模型调用统一通过 LiteLLM。OpenAI-compatible endpoint 可直接使用示例配置；Anthropic、Gemini、Bedrock 等 provider 可使用 LiteLLM 原生环境变量。详见[模型要求](MODEL_REQUIREMENTS.md)。

## 常用命令

```bash
# 指定 run id
python main.py --config config.yaml run-agentic --run-id qwen3_eval

# 使用自定义样例文件
python main.py --config config.yaml run-agentic \
  --cases-file data/agentic/my_cases.jsonl

# 显式启用轮数上限
python main.py --config config.yaml run-agentic \
  --agentic-max-turns \
  --max-turns 20
```

所有命令和参数见 [CLI 参考](CLI_REFERENCE.md)。

## Agentic 数据演进

已完成的 trace 可用于优化失败清单项的 `verification_flow`，同时保持 case ID、角色 prompt 和清单内容不变。

```bash
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic/agentic_200.jsonl \
  --run-dir results/run_a \
  --run-dir results/run_b \
  --output-dir data/agentic_sets/evolved_001

python main.py --config config.yaml validate-evolved-data \
  --cases-file data/agentic_sets/evolved_001/cases.jsonl \
  --manifest data/agentic_sets/evolved_001/manifest.json
```

输入、处理阶段、输出和不变量见 [Agentic 演进设计](AGENTIC_EVOLUTION_DESIGN.md)。

## 输出结构

```text
results/<RUN_ID>/
├── leaderboard.md
├── leaderboard.json
└── target/
    ├── dialogue.jsonl       # 公开对话、私有 trace、最终 todos
    ├── score.json           # 确定性分数和质量拆分
    └── html_view/
        ├── index.html       # 可浏览的静态对话报告
        └── *.html
```

生成过程支持续跑：使用同一输出路径重新运行时，会跳过 `dialogue.jsonl` 中已有的 `test_id`。

## 文档

| 文档 | 说明 |
|------|------|
| [CLI 参考](CLI_REFERENCE.md) | 命令和参数 |
| [数据格式](DATA_FORMAT.md) | Case schema 和字段定义 |
| [评分说明](SCORING.md) | 主指标和输出约定 |
| [Prompt 与工具](PROMPTS_AND_TOOLS.md) | Agentic User prompt 和工具 schema |
| [模型要求](MODEL_REQUIREMENTS.md) | 模型能力和轮数限制 |
| [Agentic 演进设计](AGENTIC_EVOLUTION_DESIGN.md) | 基于 trace 的验证流程优化 |
| [代码库概览](CODEBASE.md) | 架构和模块职责 |

## 项目结构

```text
.
├── main.py                         # CLI 入口
├── config.example.yaml             # 配置模板
├── .env.example                    # 环境变量模板
├── data/agentic/agentic_200.jsonl  # 默认 200 条评测样例
├── docs/                           # 用户与架构文档
├── scripts/smoke_tests.py          # 本地无 API 验证
├── skills/                         # 英文 case 构建资产
└── src/
    ├── runner.py                   # 评测与演进编排
    ├── core/                       # 配置、schema、prompt、IO、并发
    ├── generators/                 # Agentic User 对话循环与工具
    ├── evaluators/                 # 回复质量评估
    ├── evolution/                  # Trace 挖掘与验证流程优化
    ├── models/                     # LiteLLM 模型适配
    └── reporters/                  # 评分、HTML 与排行榜
```

## 引用

如果你在研究中使用 TRACE BENCH，请引用：

```bibtex
@misc{tracebench2026,
  title  = {{TRACE BENCH}: Task-driven Roleplay Agentic Checklist Evaluation},
  author = {{Kuaishou GameMind Lab}},
  year   = {2026},
  url    = {https://kuaishou-gamemind.github.io/projects/trace_bench/}
}
```

arXiv 页面上线后，本条目将替换为官方 BibTeX。

## 许可证

本项目采用 MIT 许可证。详见 [LICENSE](../LICENSE)。
