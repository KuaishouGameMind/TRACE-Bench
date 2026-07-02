# Agentic Benchmark 数据自进化设计

## 目标

把实验中的 `verification_flow` 自进化能力沉淀为 TRACE BENCH 的框架功能。用户先用现有 `run-agentic` 跑出一批结果，再用 `evolve-agentic` 从这些结果中提取失败信号，生成下一版 benchmark 数据，最后继续用同一套框架评测。

核心原则：评测执行与数据进化解耦。`run-agentic` 不隐式改数据，`evolve-agentic` 不跑目标模型评测。

## 使用场景

1. 用户准备一份 agentic cases，例如 200 个无固定首轮的新数据。
2. 用户用多个 target model 跑 `run-agentic`，得到多个 `dialogue.jsonl` 和 `score.json`。
3. 用户调用 `evolve-agentic`，输入原始 cases 和这些历史 run。
4. 第一阶段按 `case_id + todo_id` 从每个 source run 的失败 trace 中抽取有效验证方式，保留来源证据和上下文。
  5. 第二阶段把多个 source run 对同一 `case_id + todo_id` 的结果做聚合，合成新的 `verification_flow` 更新，写回到 case。
6. 框架输出新一版 cases、manifest、lineage 和 report。
7. 用户继续用 `run-agentic --cases-file <new_cases>` 跑下一轮。

## 数据边界

### 老数据

当前已完成的 50-case 和 200-case 实验都属于老数据。老数据带固定首轮设计：NPC 角色描述里包含固定开场白，对话第一轮由系统预设。

老数据实验结果只用于验证方法有效性，不作为正式功能命名或接口设计的一部分。

### 新数据

后续正式自进化基于新的 200-case 数据。新数据去掉固定首轮设计，不再预设开场白，由 User Agent 自由起话。

正式框架只表达稳定能力，不暴露实验版本名。实验脚本中已经验证有效的自由分析提示词作为固定内置提示词使用，但代码和 CLI 不出现实验版本编号。

## CLI 设计

### `evolve-agentic`

新增主入口：

```bash
python main.py --config config.yaml evolve-agentic \
  --cases-file data/agentic_sets/free_start_200/base/cases.jsonl \
  --run-dir results/model_a_run \
  --run-dir results/model_b_run \
  --output-dir data/agentic_sets/free_start_200/evolved_001 \
  --evolution-id free_start_200_evolved_001
```

参数建议：

| 参数 | 必填 | 说明 |
|------|------|------|
| `--cases-file` | 是 | 原始 cases JSONL，用于读取角色、计划和原始 `verification_flow` |
| `--run-dir` | 否 | 一个或多个 benchmark run 目录，目录下应有 `target/dialogue.jsonl` 和 `target/score.json` |
| `--source-dir` | 否 | 一个包含多个 run 目录的上级目录，适合批量进化 |
| `--responses` | 否 | 直接指定一个或多个 `dialogue.jsonl`，用于非标准目录 |
| `--score` | 否 | 直接指定一个或多个 `score.json`，用于非标准目录 |
| `--output-dir` | 是 | 新数据集输出目录 |
| `--evolution-id` | 否 | 本次进化 ID，默认按时间生成 |
| `--sample-cases` | 否 | 调试时只处理部分 case |
| `--dry-run` | 否 | 只输出统计和候选策略，不写 cases |
| `--workers` | 否 | 策略提取并发（默认可由 `concurrency.evolution_workers` 提供） |

输入模式建议只保留两种常用形态：

1. **单个结果进化**：`--run-dir results/qwen3_8b_base`
2. **多个结果进化**：`--run-dir results/qwen3_8b_base --run-dir results/her32b_base --run-dir results/qwen35_27b_base`

如果用户已经把多个 run 放在同一个父目录下，再用 `--source-dir results/` 也是可以的。默认不提供 glob 风格入口，避免来源收集规则分散。

模型配置采用独立优先、默认回退策略：优先读取 `evolution_model`，未配置时复用 `agentic_user_model`。这样普通用户不需要新增配置也能跑；需要把数据进化和评测 User Agent 隔离时，可以单独指定更强或更稳的提取模型。

```yaml
evolution_model:
  litellm_provider: openai
  params:
    temperature: 0.2
    max_tokens: 8192
```

也支持环境变量覆盖：`EVOLUTION_MODEL`、`EVOLUTION_BASE_URL`、`EVOLUTION_API_KEY`。

并发建议：`evolve-agentic` 的策略提取阶段支持并发；优先使用 CLI 的 `--workers`，未显式指定时读取 `config.concurrency.evolution_workers`，默认 1。

### `validate-evolved-data`

新增校验入口：

```bash
python main.py --config config.yaml validate-evolved-data \
  --cases-file data/agentic_sets/free_start_200/evolved_001/cases.jsonl \
  --manifest data/agentic_sets/free_start_200/evolved_001/manifest.json
```

校验内容：schema、case 数、todo 数、`verification_flow` 覆盖率、lineage 完整性、重复 ID、空字段。

## 输出目录

推荐正式数据目录：

```text
data/agentic_sets/
└── free_start_200/
    ├── base/
    │   ├── cases.jsonl
    │   └── manifest.json
    └── evolved_001/
        ├── cases.jsonl
        ├── manifest.json
        ├── lineage.jsonl
        ├── verification_flow_updates.jsonl
        └── evolution_report.json
```

文件职责：

| 文件 | 说明 |
|------|------|
| `cases.jsonl` | 可直接传给 `run-agentic --cases-file` 的新 benchmark 数据 |
| `manifest.json` | 数据集级元信息，包括父版本、输入 run、模型列表、生成时间、提示词版本 hash |
| `lineage.jsonl` | 每条 case / todo 的来源链路 |
| `verification_flow_updates.jsonl` | 从失败 trace 中聚合出的 `verification_flow` 更新 |
| `evolution_report.json` | 覆盖率、失败分布、写回统计、跳过原因 |

## Case 写回约定

只写回 `metadata.prebuilt_test_plan[*].verification_flow`。`note` 继续作为运行时 scratchpad，不在数据进化阶段写入。

todo 级 lineage 建议写入：

```json
{
  "case_id": "case_001",
  "todo_id": "identity_consistency",
  "parent_case_id": "case_001",
  "source_runs": ["qwen3_8b_base", "her32b_base"],
  "source_models": ["Qwen3-8B", "HER-32B"],
  "source_statuses": ["failed", "abandoned"],
  "evolution_id": "free_start_200_evolved_001",
  "prompt_hash": "sha256:...",
  "method_ids": ["method_000123"]
}
```

case 原文中可保留轻量血缘：

```json
{
  "metadata": {
    "evolution": {
      "id": "free_start_200_evolved_001",
      "parent_dataset": "free_start_200/base",
      "lineage_file": "lineage.jsonl"
    }
  }
}
```

## 模块设计

```text
src/evolution/
├── __init__.py
├── types.py             # 输入、提取结果、lineage、report 的类型定义
├── collector.py         # 收集 cases、dialogue、score
├── miner.py             # 发现 failed / abandoned / incomplete checklist trace
├── prompts.py           # 固定内置提示词
├── extractor.py         # LLM 提取有效验证方式
├── synthesizer.py       # 聚合并写回 verification_flow
├── validator.py         # evolved data 校验
└── publisher.py         # 输出 cases / manifest / lineage / report
```

职责边界：

| 模块 | 职责 | 不做什么 |
|------|------|----------|
| `collector.py` | 读取输入并按 `case_id/todo_id/model` 对齐 | 不调用 LLM |
| `miner.py` | 从 trace 中筛出失败信号和上下文证据 | 不改写 case |
| `prompts.py` | 存放固定提取提示词和输出 JSON schema 描述 | 不暴露实验版本名 |
| `extractor.py` | 调用 evolution model，输出结构化验证方式 | 不直接落盘最终 cases |
| `synthesizer.py` | 聚合多模型证据，生成新的 `verification_flow` | 不读取原始 run 目录 |
| `validator.py` | 对新数据做结构化检查 | 不修复业务内容 |
| `publisher.py` | 原子写入输出文件 | 不做策略推理 |

两阶段职责再拆一层：

- `miner.py` 负责第一阶段，聚焦 trace 证据提取。
- `extractor.py` 负责第二阶段，基于第一阶段结果调用模型产出结构化策略。
- `synthesizer.py` 负责第三步的 case 回写和来源聚合。

## 提取提示词策略

正式框架使用一套固定的自由分析提示词：

- 不要求预设策略分类。
- 只总结已经在 trace 中证明有效的验证方式。
- 不引入新人物、新事实、新场景。
- 输出结构化字段：有效验证方式、追问模式、失败信号、禁止扩写点、增强后的 `verification_flow`、判定要求。
- 短期记忆类 checklist 默认不做强制增强，避免把记忆窗口问题误写成角色设定攻击。

提示词放在 `src/evolution/prompts.py`，通过内容 hash 写入 `manifest.json`。后续如果提示词变更，只更新 hash 和 manifest，不在 CLI 使用实验版本名。

## 输入对齐规则

`collector.py` 使用以下 key 对齐：

1. `case.id` 对齐 `dialogue.test_id`
2. `metadata.prebuilt_test_plan[*].id` 对齐 `metadata.agentic_final_todos[*].id`
3. `dialogue.model` 或 run manifest 推断 source model

聚合规则是按 `case_id + todo_id` 收敛的。多个 source run 命中同一个 todo 时，不会互相覆盖，而是先保留各自的失败证据，再在第二阶段合成单条新的 `verification_flow`。因此 `lineage.jsonl` 中同一 todo 出现多条 source 记录是预期结果，不是重复写错。

只处理这些状态：

- `failed`
- `abandoned`
- 未出现在 final todos 中但属于 prebuilt plan 的 checklist

默认跳过：

- case 级生成错误
- 无 trace 或无 turns 的记录
- 已完成且无明显反复失败信号的 checklist

## Manifest 格式

```json
{
  "dataset_name": "free_start_200",
  "dataset_version": "evolved_001",
  "parent_dataset": "free_start_200/base",
  "created_at": "2026-06-27T00:00:00Z",
  "evolution_id": "free_start_200_evolved_001",
  "cases_file": "cases.jsonl",
  "lineage_file": "lineage.jsonl",
  "source_runs": [
    {
      "run_id": "qwen3_8b_base",
      "model": "Qwen3-8B",
      "dialogue": "results/qwen3_8b_base/target/dialogue.jsonl",
      "score": "results/qwen3_8b_base/target/score.json"
    }
  ],
  "prompt_hash": "sha256:...",
  "summary": {
    "cases": 200,
    "todos": 5498,
    "todos_with_evolved_flow": 1234,
    "source_models": 24
  }
}
```

## Evolution Report

`evolution_report.json` 用于解释本轮进化效果：

```json
{
  "summary": {
    "cases_total": 200,
    "todos_total": 5498,
    "failed_todos_seen": 1800,
    "methods_extracted": 1300,
    "todos_updated": 1200,
    "todos_skipped": 300
  },
  "skip_reasons": {
    "no_trace": 120,
    "short_term_memory": 80,
    "low_signal": 100
  }
}
```

## 与现有代码的最小改动

### `main.py`

新增两个 subcommand：

- `evolve-agentic`
- `validate-evolved-data`

`run-agentic`、`evaluate-agentic` 不改变行为。

### `src/runner.py`

不把自进化逻辑塞进 `BenchmarkRunner` 主流程。最多新增薄封装方法：

- `evolve_agentic(...)`
- `validate_evolved_data(...)`

这两个方法只调用 `src/evolution`，不影响生成和评分路径。

### `src/core/schemas.py`

新增可选 schema，不破坏现有 case：

- `EvolutionMetadata`
- `EvolutionLineageRecord`
- `EvolutionManifest`

现有 `AgenticCaseRecord` 继续允许 `extra="allow"`，所以老数据和新数据都兼容。

### `src/core/loaders.py`

不需要为自进化加特殊逻辑。只要输出的 `cases.jsonl` 仍符合现有 Agentic case schema，就能直接复用加载器。

## 实现阶段

### 阶段 1：框架骨架

- 新增 `src/evolution/` 模块。
- 新增 `evolve-agentic` / `validate-evolved-data` CLI。
- 支持读取多 run、输出 manifest/report，但 extractor 可先 mock 或 dry-run。

### 阶段 2：迁移实验逻辑

- 把实验脚本中的固定自由分析提示词迁入 `src/evolution/prompts.py`。
- 把 trace bundle 构建、失败筛选、两阶段提取迁入 `miner.py` 和 `extractor.py`。
- 保持正式接口不出现实验版本编号。

### 阶段 3：正式数据闭环

- 等新 200-case 无固定首轮数据到位。
- 先跑 baseline 多模型结果。
- 用 `evolve-agentic` 生成 `free_start_200/evolved_001`。
- 再跑 Qwen3-8B / HER-32B / Qwen3.5-27B 的新旧对比。

## 风险与约束

- 不要让 `run-agentic` 自动触发进化，否则 benchmark 结果不可复现。
- 不要覆盖原始 cases，只能生成新版本。
- 不要在正式接口暴露实验版本号。
- 不要把模型失败时的幻觉内容当作新事实写进 case。
- 不要增强短期记忆类 checklist，除非后续单独设计记忆压力测试。
- 多模型 source 越多，进化数据越难，但也更可能引入噪声，需要 report 记录跳过原因。
