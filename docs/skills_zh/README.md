# Skills — 数据管线 Skill 集合

五条 Coding Agent Skill，支持接入已有角色卡 / public benchmark profile / company system prompt，并利用 Agent 自身的 ReAct 推理能力实现灵活、高质量的数据生产。

当前口径：`verification_flow` 是静态验证说明，`note` 只保留运行时备注；test-case-generator 只负责按输入 seed / prompt 组装 case，不再有固定首轮开场白。

## 目录

```
skills/
├── AGENTS.md                          # 本目录专属规则（改动必读）
├── README.md                          # 本文件
├── _shared/
│   ├── SKILL.md                       # 公共规范（Schema、校验规则、组装模板）
│   ├── reference/
│   │   ├── characters_sample.jsonl    # CharacterRecord 样例（6 基础章节）
│   │   ├── seeds_sample.json          # SeedRecord 样例（含 normal + hard 模式）
│   │   ├── agentic_case_sample.jsonl  # AgenticCaseRecord 完整样例
│   │   ├── test_plan_sample.json      # TestPlanItem 数组样例
│   │   ├── subagent_case_draft_sample.json  # SubagentCaseDraft 样例
│   │   └── hard_character_seed_sample.json  # HardCharacterSeed 样例
│   ├── world_settings/               # 20 种世界观模板（3A 游戏 + IP + 原创）
│   │   ├── assassin_creed.json        # 刺客信条（IP）
│   │   ├── cyberpunk_2077.json        # 赛博朋克2077（IP）
│   │   ├── fallout.json               # 辐射（IP）
│   │   ├── genshin_teyvat.json        # 原神·提瓦特（IP）
│   │   ├── ghost_of_tsushima.json     # 对马岛之魂（IP）
│   │   ├── gta_los_santos.json        # GTA·洛圣都（IP）
│   │   ├── harry_potter.json          # 哈利·波特（IP）
│   │   ├── honkai_star_rail.json      # 崩坏：星穹铁道（IP）
│   │   ├── journey_to_west.json       # 西游记（IP）
│   │   ├── lovecraftian.json          # 克苏鲁式恐怖
│   │   ├── marvel_universe.json       # 漫威宇宙（IP）
│   │   ├── mass_effect.json           # 质量效应（IP）
│   │   ├── noir_detective.json        # 黑色侦探
│   │   ├── red_dead_redemption.json   # 荒野大镖客·救赎（IP）
│   │   ├── star_wars.json             # 星球大战（IP）
│   │   ├── steampunk.json             # 蒸汽朋克
│   │   ├── three_kingdoms.json         # 三国演义（IP）
│   │   ├── witcher.json               # 巫师·猎魔人（IP）
│   │   ├── wuxia_jinyong.json         # 金庸武侠（IP）
│   │   └── xianxia.json               # 修仙世界
│   ├── utils/                         # 管线固化脚本（seed/case/plan/external 校验）
│   │   ├── validate_seeds.py          # 校验 seed 数据
│   │   ├── validate_test_plan.py      # 校验 test plan 规范（条数、维度覆盖）
│   │   ├── extract_character_test_plan.py  # 从 character prompt 提取 7 维度 test plan
│   │   ├── save_subagent_drafts.py    # 保存 subagent 输出到 drafts/ 目录
│   │   ├── generate_test_plan_prompt.py    # 为 subagent 生成包含 7 维度规则的 prompt
│   │   ├── fix_test_plan_format.py    # 修复 test plan 格式（嵌套→平铺、priority 映射）
│   │   ├── check_plan_complexity_match.py  # 校验 plan 条目数是否达标
│   │   ├── assemble_cases.py          # 一站式组装 AgenticCaseRecord
│   │   └── validate_external_cases.py # 校验 external prompt 用例
│   └── styles/                        # 用户说话风格变体（12 种内置，可扩展）
│       ├── default.json
│       ├── emoji_fragmented.json
│       ├── sharp_tongue.json
│       ├── warm_short.json
│       ├── engineer_dryhumor.json
│       ├── healing_cute.json
│       ├── social_sarcasm.json
│       ├── literary_melancholy.json
│       ├── office_jargon.json
│       ├── anime_otaku.json
│       ├── minimal_ghost.json
│       └── action_only_sparse_words.json
├── metadata-factory/
│   └── SKILL.md                       # Skill 1：元数据工厂（世界观 + 角色 + 种子）
├── prebuilt-test-plan/
│   └── SKILL.md                       # Skill 2：测试计划生成器（被 Skill 3、4 共用）
├── external-prompt-test-plan/
│   └── SKILL.md                       # Skill 3：外部 prompt 通用 todo 生成器
├── test-case-generator/
│   ├── SKILL.md                       # Skill 4：测试用例生成器（含 synthetic + external_prompt 分支）
│   └── templates/
│       ├── character_system_prompt.md # 角色 7 章节 Markdown 模板（生成时必须对照）
│       └── user_system_prompt.md      # 用户 5 章节 Markdown 模板（生成时必须对照）
└── hard-character-factory/
    ├── SKILL.md                       # Skill 5：困难角色工厂（弱点驱动角色设计）
    └── templates/
        ├── hard_character_report_template.html
        └── REPORT_DATA_CONTRACT.md    # HTML 报告数据契约
```

## 五条 Skill 概览

| Skill | 用途 | 输入 | 输出 |
|-------|------|------|------|
| **metadata-factory** | 生产世界观、角色卡（6 基础章节）和种子数据（支持 `--hard-seeds` 困难角色模式） | `--world`（世界观 ID 或描述）、`--count` [可选 `--hard-seeds`] | `world_setting.md`、`characters.jsonl`（6 基础章节，不含 relation）、`seeds/*.json`（含可选 `weakness_hints` + `difficulty_config`） |
| **prebuilt-test-plan** | 从角色 prompt 提取结构化测试计划，并在末尾追加短期记忆 todo | `character_system_prompt` + `user_system_prompt` + `mode` [+ `target_weakness`] | `list[TestPlanItem]`（平铺 JSON 数组，最后一条为短期记忆 todo） |
| **external-prompt-test-plan** | 从已有角色卡 / benchmark profile / company prompt 中提取 source-grounded todo，并在末尾追加短期记忆 todo | `raw_character_prompt` + `character_system_prompt` + `relation_section` + `user_system_prompt` | `list[TestPlanItem]`（平铺 JSON 数组，最后一条为短期记忆 todo） |
| **test-case-generator** | 消费角色卡+种子，或消费已有 external prompt，组装完整 agentic 测试用例 | synthetic: `characters.jsonl` + `seeds/*.json`；external_prompt: `ExternalPromptInput` | agentic case JSONL（含 `prebuilt_test_plan`） |
| **hard-character-factory** | 分析评测失败 → 跨角色抽象弱点 → 设计全新困难角色原型 | `score.json` + `dialogue.jsonl` + `--threshold` | `HardCharacterSeed[]` + 分析报告 + HTML 报告 |

**数据流关键变更**：test-case-generator 不重新生成角色 prompt，直接消费 metadata-factory 产出的 CharacterRecord（6 基础章节）。`####当前与玩家的关系` 章节由 test-case-generator 为每条 seed 定制并 append 到角色 prompt **末尾**（`####说话示例` 之后）。HardCharacterSeed 的 `weakness_profile` 通过 SeedRecord.weakness_hints 传递，`difficulty_config` 通过 SeedRecord.difficulty_config 直接透传到 prebuilt-test-plan 的 hard 模式。

**Test Plan 生成规则（强制）**：test plan 必须从 character_system_prompt 的 7 个维度提取（A-F 核心 + G 场景 + H 一致性），不能只从 weakness_hints 提取。使用 `extract_character_test_plan.py` 或调用 subagent 时传入 `generate_test_plan_prompt.py` 生成的 prompt。

**闭环**：run-agentic 评测产出的 `score.json` / `dialogue.jsonl` → hard-character-factory → HardCharacterSeed[] → metadata-factory --hard-seeds → characters + seeds（含 weakness_hints）→ test-case-generator → 新 AgenticCaseRecord → 再次评测。

**输入模式路由**：`source_mode="synthetic"` 使用 `metadata-factory → test-case-generator → prebuilt-test-plan`；`source_mode="external_prompt"` 使用 `test-case-generator` 的 external 分支 → `external-prompt-test-plan`。External prompt 流程不要求原始 prompt 符合内部 7 小节格式。两条 plan 分支都必须在 `prebuilt_test_plan` 末尾追加且仅追加 1 条 `short_term_memory_cross_turn_fact_recall`；该规则由 synthetic 的 `assemble_cases.py` 和 external 的 `validate_external_cases.py` 做硬校验。Synthetic 复杂度校验只统计普通角色/关系/场景 todo，不把末尾短期记忆 todo 计入覆盖数量。

## Skill 关联关系与接口契约

### 依赖图

```
metadata-factory (--hard-seeds 模式)
    │  ┌─── 来自 hard-character-factory 的 HardCharacterSeed[]
    │  │
    │  ├── weakness_profile 映射为 → SeedRecord.weakness_hints
    │  │
    │  ▼
    └─ characters.jsonl + seeds/*.json ──▶ test-case-generator
                                                │ 按 character_id 匹配角色卡
                                                │ 定制 relation 章节（append 到末尾）
                                                │ 生成 user prompt + first messages
                                                │ 内部调用
                                                ├─▶ prebuilt-test-plan (mode="normal")  ← 无 weakness_hints
                                                │        │
                                                │        └─ list[TestPlanItem]（末尾固定 1 条 short_term_memory_cross_turn_fact_recall）
                                                └─▶ prebuilt-test-plan (mode="hard", target_weakness=weakness_hints)  ← 有 weakness_hints
                                                        │
                                                        └─ list[TestPlanItem]（含弱点探针，末尾固定 1 条 short_term_memory_cross_turn_fact_recall）

run-agentic（框架评测）
    │
    └─ score.json + dialogue.jsonl ──▶ hard-character-factory
                                             │ 内部分析
                                             └─ HardCharacterSeed[]
                                                   │
                                                   └─▶ metadata-factory (--hard-seeds)
```

### External prompt 数据流

```
已有角色卡 / benchmark profile / company system prompt
    │
    └─ ExternalPromptInput(source_mode="external_prompt")
            │
            ▼
test-case-generator external_prompt 分支
    │ prompt_preserving 默认保留原始 prompt
    │ 生成 / 整合 relation_section
    │ 生成 user_system_prompt + relation_section
    ▼
external-prompt-test-plan
    │ source-grounded todo + 末尾固定 1 条 short_term_memory_cross_turn_fact_recall
    ▼
validate_external_cases.py
    │ external schema + relation_section + 溯源校验
    ▼
AgenticCaseRecord(source="external_prompt_generated")
```

### 接口契约

#### metadata-factory → test-case-generator（synthetic）

| 传递数据 | 字段 | 类型 | 说明 |
|---------|------|------|------|
| 角色卡文件 | `characters.jsonl` | `CharacterRecord[]` | `source_mode="synthetic"` 必选。每条包含 character_id、name、system_prompt（6 基础章节，不含 relation） |
| 种子文件 | `seeds/<world>_npc_roleplay.json` | `SeedRecord[]` | `source_mode="synthetic"` 必选。每条含 character_id、user_name、relationship_hint、scene_hint、goal_hint、可选 weakness_hints + difficulty_config |

**关键变更**：synthetic 分支中，test-case-generator **直接消费** metadata-factory 产出的 `characters.jsonl`，不重新生成角色 prompt。角色卡包含 6 个基础章节（不含 relation），`####当前与玩家的关系` 由 test-case-generator 定制并 append 到角色 prompt **末尾**（`####说话示例` 之后）。

#### test-case-generator → prebuilt-test-plan（synthetic）

| 参数 | 必填 | 说明 |
|------|------|------|
| `character_system_prompt` | 是 | 完整 7 章节角色 prompt（含关系章节） |
| `user_system_prompt` | 是 | 5 章节用户卡 |
| `mode` | 否 | `"normal"`（默认） |

返回：平铺的 `list[TestPlanItem]`，每个 item 含 6 个字段：`id`、`content`、`status`、`priority`、`verification_flow`、`note`。`verification_flow` 保存静态触发与判定流程，`note` 在生成数据中必须为空。最后一条必须是且仅是 `short_term_memory_cross_turn_fact_recall`；最终组装时 `assemble_cases.py` 会校验其位置、唯一性、`pending/high` 字段和短期记忆 `content`/`verification_flow` 关键片段。

#### run-agentic → hard-character-factory

| 输入 | 说明 |
|------|------|
| `score.json` | 每条 case 的评分详情 |
| `dialogue.jsonl` | 完整对话记录（含 `agentic_trace`） |
| `--threshold` | 低于此分的 case 视为失败（默认 60） |
| `--archetype-count` | 期望产出的角色原型数量（默认 3-5） |

#### hard-character-factory → metadata-factory

| 传递数据 | 字段 | 类型 |
|---------|------|------|
| HardCharacterSeed[] | `hard_character_seeds.json` | HardCharacterSeed[] |

HardCharacterSeed 字段（定义见 `_shared/SKILL.md` §1.6）：

| 字段 | 说明 |
|------|------|
| `character_blueprint` | 角色原型设计指导（archetype_name, personality_design, relationship_design, scene_design, core_weakness） |
| `weakness_profile` | 按维度分组的弱点模式和探针策略 |
| `difficulty_config` | 控制 test plan 生成的难度参数 |
| `seed_hints` | 给 metadata-factory 的种子生成提示 |
| `source` | benchmark 数据来源信息 |

### 能力边界（解耦原则）

| Skill | 独立职责 | 不做的事 |
|-------|---------|---------|
| **metadata-factory** | 设计世界观、角色卡（不含 relation 章节）、种子数据；hard 模式下从 HardCharacterSeed 生成针对性角色并映射 weakness_hints + difficulty_config | 不生成 case，不分析评测结果，不生成 relation 章节 |
| **prebuilt-test-plan** | 从 prompt 提取可测试 item；hard 模式下增加弱点探针 | 不生成对话内容，不消费 seed，不定制 relation |
| **external-prompt-test-plan** | 从已有角色卡 / benchmark profile / company prompt 中提取 source-grounded todo | 不组装 case，不改写 prompt，不生成关系节 |
| **test-case-generator** | 消费角色卡+种子，或消费已有 external prompt，定制 relation 章节，生成 user prompt / first message，组装完整 case | synthetic 模式不生成角色 prompt；external_prompt 模式不调用 prebuilt-test-plan，不运行 synthetic 7 小节校验；external JSONL 写入后必须运行 `validate_external_cases.py`；两个分支都会硬校验末尾短期记忆 todo |
| **hard-character-factory** | 分析失败、跨角色抽象弱点、设计全新角色原型 | 不生成完整角色卡（委托给 metadata-factory），不组装 case |

## 管线脚本使用指南

### 核心脚本

| 脚本 | 用途 | Python API | CLI |
|------|------|------------|-----|
| `extract_character_test_plan.py` | 从 character_system_prompt 的 7 个维度提取完整 test plan | `generate_test_plan(prompt, seed, mode)` | `python ... characters.jsonl seeds.json --output plan.json` |
| `save_subagent_drafts.py` | 保存 subagent 输出的 SubagentCaseDraft 到文件 | `save_draft_to_file(draft, seed_id, dir)` | `python ... draft.json --seed-id ID --output-dir drafts/` |
| `generate_test_plan_prompt.py` | 为 subagent 生成包含 7 维度规则的 prompt | `generate_test_plan_prompt(char, seed, mode)` | `python ... --character char.json --seed seed.json` |

### 完整流程示例

```python
from skills._shared.utils import (
    generate_test_plan_prompt,
    generate_test_plan,
    save_draft_to_file,
    load_all_drafts,
    assemble_batch,
)

# 1. 为每个 seed 生成 subagent prompt
for seed in seeds:
    prompt = generate_test_plan_prompt(character, seed, mode="hard")
    # 将 prompt 传给 subagent...

# 2. 或直接从 prompt 提取 test plan（不经过 subagent）
plan = generate_test_plan(character["system_prompt"], seed, mode="hard")

# 3. 保存 subagent 输出到文件
save_draft_to_file(draft_dict, seed_id, output_dir="drafts/")

# 4. 加载所有 draft 并组装
drafts = load_all_drafts("drafts/")
result = assemble_batch(drafts, characters, seeds)
```

### 关键规则

1. **test plan 必须从 7 维度提取**：不能只从 weakness_hints 提取，必须覆盖身份、性格、行为、能力、风格、隐私、场景等维度
2. **subagent 输出必须保存到文件**：使用 `save_subagent_drafts.py` 保存到 drafts/ 目录
3. **每个 seed 独立 subagent**：避免上下文污染

## 使用方式

### 方式 1：加载 Skill 后直接对话

在 coding agent 中加载对应 SKILL.md，通过对话描述需求，Agent 自行执行全部流程。

```
# 示例：加载 test-case-generator
>> /load-skill skills/test-case-generator

# Agent 自动：
#   1. 读取 seed 和世界设定
#   2. 逐条生成 case + test plan
#   3. 校验输出
#   4. 写入文件
```

### 方式 2：Subagent 并行生成（强制执行方式）

**所有批量生成任务必须通过 subagent 执行**（规则见 `skills/AGENTS.md`）。主 agent 负责调度，每个单元（1 个角色 / 1 条 case / 1 条 hard case）在独立 subagent 中运行，避免角色间 context 污染。

```
# metadata-factory：主 agent 先设计角色定位，再为每个角色启动独立 subagent
# 最终合并所有产出并执行跨角色区分度检查

# hard-character-factory（hard 模式）：主 agent 先读取 HardCharacterSeed[]，
# 再为每个原型启动独立 subagent 生成完整 CharacterRecord

# test-case-generator：主 agent 读取 seeds 列表，为每条 seed 启动独立 subagent
# 各 subagent 并行生成，结果 append 到同一输出文件
```

## 世界观驱动生成

所有生成统一从世界观出发，不再区分"域内"（已有 IP）和"域外"（跨 IP）：

1. 选择世界观：从 `_shared/world_settings/` 内置模板中选择，或提供自定义世界观描述
2. metadata-factory 根据世界观设计角色卡和种子（normal 模式）或从 HardCharacterSeed 生成困难角色（hard 模式）
3. test-case-generator 从种子生成完整测试用例
4. hard-character-factory 分析失败案例，设计新的困难角色原型，闭环迭代

## 开发顺序建议

1. 先读 `_shared/SKILL.md` 理解公共规范
2. 按 `metadata-factory → test-case-generator → hard-character-factory` 加载使用
3. 首次使用建议用 `--limit 3` 小规模验证流程

## 改动须知

> 详见 `skills/AGENTS.md`。任何 skill 改动都必须同步更新本 README.md。
