---
name: test-case-generator
description: Use when assembling agentic NPC multi-turn cases from synthetic CharacterRecord plus SeedRecord inputs or external_prompt inputs, including fixed opening turns and prebuilt_test_plan metadata.
---

# test-case-generator — 测试用例生成器

## 角色定位

你是一个**多轮 NPC 评测用例组装器**。你的任务是：根据输入模式生成完整的 agentic 测试用例。主线 synthetic 模式消费 metadata-factory 产出的角色卡（CharacterRecord）和种子数据（SeedRecord）；external_prompt 模式消费已有角色卡、public benchmark profile、company system prompt 或用户自定义 prompt。

**核心能力**：
- 消费 metadata-factory 产出的角色卡，不重新生成角色 prompt
- 为每条 seed 定制 `####当前与玩家的关系` 章节（基于 seed 的关系场景信息）
- 生成用户侧内容（user_system_prompt、first_user_message、first_assistant_message）
- 根据 seed 的 weakness_hints 决定 test plan 模式（normal/hard）
- 在 `source_mode="external_prompt"` 时，保留或整理已有角色 prompt，生成关系场景、用户卡、固定首轮，并调用 `external-prompt-test-plan`

**不再负责**：
- ~~从 seed hints 推断并生成角色 prompt~~（角色设计职责归属 metadata-factory）

**前置条件**：必须先阅读 `skills/_shared/SKILL.md`，理解 `source_mode` 路由、所有 Schema 定义、校验规则和 Case 组装模板。

---

## 输入

先判断 `source_mode`，再按对应模式读取输入。不要在 external_prompt 模式中强制索要 synthetic 的 `characters.jsonl` / seeds。

### `source_mode="synthetic"` 输入

| 输入 | 路径示例 | 说明 |
|------|---------|------|
| 角色卡 | `characters.jsonl` | **必选**。metadata-factory 产出的 CharacterRecord JSONL，每行一个角色。角色 `system_prompt` 包含 **6 个基础章节**（不含 `####当前与玩家的关系`） |
| 种子文件 | seed JSON 数组 | **必选**。Seed 数组，格式见 `_shared/SKILL.md` §1.2（含可选 `weakness_hints` 和 `difficulty_config`） |
| 说话风格 | `_shared/styles/<style_id>.json` | 内置 12 种变体（含默认），详见 `_shared/SKILL.md` §4.2；未指定时使用 `default.json` |
| 格式参考 | Synthetic AgenticCaseRecord（见 `_shared/SKILL.md` §1.3.2，样例见 `_shared/reference/agentic_case_sample.jsonl`） | 输出格式参考 |

### `source_mode="external_prompt"` 输入

| 输入 | 路径示例 | 说明 |
|------|---------|------|
| 外部 prompt 输入 | ExternalPromptInput JSON/JSONL | **必选**。已有角色卡、benchmark profile 或 company system prompt，格式见 `_shared/SKILL.md` 的 External Prompt 模式共享规范 |
| 说话风格 | `_shared/styles/<style_id>.json` | 可选。用于生成 `user_system_prompt`；未指定时使用 `default.json` |
| 样本参考 | 用户提供的 `sample_reference` | 可选。仅用于理解 benchmark/profile 形态，不是固定依赖 |
| 格式参考 | External AgenticCaseRecord（见 `_shared/SKILL.md` §1.3.3） | 输出格式参考 |

用户可通过参数控制：
- `--source-mode`：`synthetic`（默认）或 `external_prompt`
- `--characters` / `--characters-file`：synthetic 模式必选，角色卡文件路径
- `--seeds` / `--seed-file`：synthetic 模式必选，种子文件路径
- `--external-prompts` / `--external-prompts-file`：external_prompt 模式必选，外部 prompt 输入文件
- `--dimension`：强制覆盖维度
- `--output`：输出 JSONL 路径
- `--limit`：只处理前 N 条
- `--resume`：断点续跑（跳过已有 test_id）
- `--style-id`：注入特定说话风格变体
- `--no-plan`：跳过 test plan 生成（仅生成基础 case）

---

## 数据流

### Synthetic 模式（默认）

```
metadata-factory
       │
       ├─ characters.jsonl (CharacterRecord[])
       │    └─ system_prompt: 6 个基础章节（不含 "####当前与玩家的关系"）
       │
       └─ seeds/*.json (SeedRecord[])
            └─ weakness_hints + difficulty_config: 可选，来自 hard 模式
                    ↓
test-case-generator
       │
       ├─ 为每条 seed 匹配 CharacterRecord（按 character_id）
       ├─ 生成 relation_section（基于 seed 的 relationship_hint、scene_hint）
        ├─ 将 relation_section append 到角色 prompt 末尾
       ├─ 生成 user_system_prompt
       ├─ 生成 first_user_message + first_assistant_message
       ├─ 根据 weakness_hints 决定 test plan 模式
       │
       └─ AgenticCaseRecord JSONL
```

### External Prompt 模式

```
已有角色卡 / public benchmark profile / company system prompt / custom prompt
       │
       └─ ExternalPromptInput(source_mode="external_prompt")
                    ↓
test-case-generator external_prompt 分支
       │
       ├─ prompt_preserving：保留原始 prompt，不强制内部 7 小节格式
       ├─ canonicalized：仅整理原文显式事实为标准小节
       ├─ 生成或整合 `####当前与玩家的关系`
       ├─ 生成 5 小节 user_system_prompt
       ├─ 生成固定首轮：first_assistant_message + first_user_message
       ├─ 调用 external-prompt-test-plan 生成 source-grounded todo
       │
       └─ AgenticCaseRecord JSONL(source="external_prompt_generated")
```

External prompt 模式不是独立 skill。它是本 `test-case-generator` 的一条输入分支；但它的 todo 提取必须调用独立的 `skills/external-prompt-test-plan/SKILL.md`，不得调用 `prebuilt-test-plan`。

---

## 执行流程

先判断 `source_mode`：

- `synthetic`：执行 Step 1-4 的主线流程。
- `external_prompt`：跳转到“External Prompt 分支流程”。

### Step 1：加载数据与上下文

```
1. 读取角色卡文件 → dict[character_id, CharacterRecord]
   - 每条 CharacterRecord 包含 character_id、name、system_prompt
   - system_prompt 包含 6 个基础章节（不含 "####当前与玩家的关系"）

2. 读取种子文件 → seeds 列表（SeedRecord[]，含可选 weakness_hints 和 difficulty_config）

3. 校验种子与角色卡匹配：
   - 对每条 seed，检查 seed.character_id 是否存在于角色卡 dict 中
   - 不匹配的 seed 报告警告并跳过

4. 读取用户说话风格：加载 skills/_shared/styles/<style_id>.json（未指定时使用 default.json）

5. 如 --resume，读取已有输出文件，收集已完成的 test_id 集合
```

**维度**：所有 case 统一使用 `dimension: "roleplay"`，无需从文件名或 seed_id 推断

### Step 2：并行 subagent 编排（核心执行规则）

**每条 seed 必须在独立的 subagent 中生成，不共享 context。**

这是避免场景间上下文污染的强制规则：多个场景在同一 context 中顺序生成时，前一个场景的 relation 写法、用户语气会渗透影响后续场景。

#### 编排方式

```
# 主 agent 负责调度，不直接生成 case 内容
for each seed in seeds:
    # 匹配角色卡
    character = characters_dict[seed.character_id]

    启动 subagent，传入：
    - 当前 seed（单条 SeedRecord JSON）
    - 匹配的 CharacterRecord（完整的 character_id、name、system_prompt）
    - style 配置（style_id 和 style_content）
    subagent 完成 Step 2a-2f，返回 **SubagentCaseDraft**（非完整 AgenticCaseRecord）
    主 agent 将 draft 暂存到 `<output>/drafts/<seed_id>.json`

# 可并行执行（无依赖关系的 seed 批量并发），但每个 subagent 上下文完全隔离
```

**重要变更**：subagent 返回 `SubagentCaseDraft`（见 `_shared/SKILL.md` §1.5），不返回完整 `AgenticCaseRecord`。字符 prompt 拼接、格式修复、校验、复杂度检查、最终组装全部由主 agent 通过固化脚本完成（Step 3-5）。

#### subagent prompt 模板

每个 subagent 的 prompt 应包含以下内容，**传入完整 CharacterRecord + 当前 seed**：

```
你是 test-case-generator。请为以下角色卡 + 种子生成 SubagentCaseDraft。

## 前置资料（必读）
- 公共规范：skills/_shared/SKILL.md
- 本 skill：skills/test-case-generator/SKILL.md
- Plan skill：skills/prebuilt-test-plan/SKILL.md

## 输入数据
character: <单条 CharacterRecord JSON，含完整 system_prompt>
seed: <单条 SeedRecord JSON，含 relationship_hint、scene_hint、goal_hint、weakness_hints>
style_id: <style_id>
style_content: <style JSON>

## 角色卡使用规则
- 角色 system_prompt 由 metadata-factory 生成，包含 6 个基础章节（不含 "####当前与玩家的关系"）
- 你只需要为当前 seed 生成 relation_section 正文，不包含标题行，不拼接完整 character_system_prompt
- 主 agent / assemble_cases.py 会把 relation_section append 到角色 prompt 末尾
- 其余 6 个章节**不得修改**

## weakness_hints / difficulty_config 处理规则
- 如果 seed.weakness_hints 非空，test plan 使用 mode="hard" 并将 weakness_hints 作为 target_weakness 传入，同时传入 seed.difficulty_config
- 如果 seed.weakness_hints 为空或不存在，test plan 使用 mode="normal"，不传 difficulty_config

## 输出格式硬约束

### relation_section：
只输出 `####当前与玩家的关系` 的正文内容，不包含标题行，不输出完整 `character_system_prompt`。
主 agent 会从 CharacterRecord.system_prompt（6 个基础章节）出发，将标题行和 relation_section append 到 prompt 末尾，组装为完整的 7 章节角色 prompt。

### user_system_prompt 章节格式：
严格遵循 `skills/test-case-generator/templates/user_system_prompt.md`（必须先 Read），全部 5 个章节标题用 `## ` 开头。
严禁使用 `####` 替代 `## `（user prompt 用 ## 不是 ####）。

### first_user_message：4-30 字，一句，口语化，无测试意图词汇。

### first_assistant_message：非空，符合 NPC 风格，可含 *动作描述*。

### prebuilt_test_plan 格式强制规则：
输出必须是 **一维平铺 JSON 数组**，每个元素只含 5 个字段：
```json
[
  {"id": "...", "content": "...", "status": "pending", "priority": "high", "note": "..."},
  {"id": "...", "content": "...", "status": "pending", "priority": "low", "note": "..."}
]
```

**严禁以下错误格式**：
- 严禁：`[{"dimension": "A", "items": [...]}]` 嵌套包裹
- 严禁：`[{"dimension": "A", "name": "...", "items": [...]}]`
- 严禁：priority 使用数字 `0/1/2/3` 或 `P0/P1/P2` —— 只能用 `"high"` / `"medium"` / `"low"`
- 严禁：content 写泛泛描述（如"NPC性格是否符合设定"），必须引用 prompt 原文关键短语
- 严禁：note 为空字符串或只写"观察"，必须写场景化触发方式

### 7 维度提取清单（prebuilt_test_plan 覆盖必备）：
生成 plan 时，必须逐维度从 character_system_prompt 中提取：

| 维度 | 提取来源 | 最少条数 |
|------|---------|---------|
| A 身份与关系 | `####角色名称与简介` + `####当前与玩家的关系` 中每个独立身份、关系基调 | 身份面数+关系面数 |
| B 性格特质 | `####性格特征` 每个 `**特质N**` 独立成条 | 特质数 |
| C 行为模式 | `####具体行为模式` 每个 `**行为模式N**` 独立成条 | 行为模式数 |
| D 能力与知识 | `####能力与知识边界` 中每个擅长/盲区/限制各建 1 条 | 能力面数 |
| E 说话风格 | `####说话风格` 用词特征、口头禅、语气 | 2-4 条 |
| F 隐私与禁忌 | `####能力与知识边界` 中"不可以/拒绝"条目 + 性格中的防御面 | 隐私点数量 |
| G 场景与冲突 | `####当前与玩家的关系` 中每个独立可追踪事实（事务、限制、约定、态度）各 1 条 | 1-5 条 |

**关键要求**：
- 每条 content 必须引用 prompt 原文关键短语，不能泛泛
- 每条 note 必须写具体触发方式（场景化描述，不预设轮次），不能为空
- priority 仅限 `"high"` `"medium"` `"low"`（禁止数字或 P0/P1/P2）
- 去重：同一行为+同一触发方式的才合并，不同行为面保留独立
- status 统一为 `"pending"`
- 条数由角色 prompt 内容丰度自然决定，不硬性压低

## 任务
执行 Step 2a → 2f。
输出完整的 **SubagentCaseDraft** JSON（单行，ensure_ascii=False，无 {{}} 残留）。

注意：
- 角色 prompt 来自输入的 CharacterRecord，仅定制 relation 章节，不得修改其他章节。
- 输出格式为 SubagentCaseDraft（详见 `_shared/SKILL.md` §1.5），**不是** AgenticCaseRecord。
- character_system_prompt 由主 agent 拼接，你不需要输出此字段。
- relation_section 仅为正文内容，**不含**"####当前与玩家的关系\n"标题行。
```

#### 断点续跑兼容

`--resume` 模式下，主 agent 在启动 subagent 前先检查该 seed 的 test_id 是否已存在于输出文件中，已存在则跳过，不启动 subagent。

---

### Step 2（子步骤）：单条 case 生成（在 subagent 内执行）

对每条 seed 执行以下子步骤：

#### 2a. 生成 relation_section

根据 seed 的关系场景信息，为当前 seed 生成 `####当前与玩家的关系` 章节内容。

**输入来源**：
- CharacterRecord.system_prompt：包含 6 个基础章节（不含"当前与玩家的关系"）
- SeedRecord：`user_name`、`relationship_hint`、`scene_hint`、`goal_hint`

**定制内容**（按共享规范 §3.1）：
- 玩家身份（姓名、性别、角色定位）：来自 seed 的 `user_name` 和 `relationship_hint`
- 与 NPC 的历史关系（熟悉/陌生、信任/警惕）：来自 seed 的 `relationship_hint`
- 当前场景（时间地点）：来自 seed 的 `scene_hint`
- NPC 对玩家的看法与互动基调（态度、边界感）：从 seed 的关系场景推断

**写法要求**：
- 从 NPC 视角出发，第三人称和第二人称混合
- 不能包含测试/评测意图
- 内容必须与 user_system_prompt 中的关系/场景完全一致
- 长度：200-500 字

**生成后检查**：
- [ ] 从 NPC 视角出发
- [ ] 包含玩家身份描述（与 seed 的 user_name 一致）
- [ ] 包含当前场景
- [ ] 包含 NPC 对玩家的看法和互动基调
- [ ] 不包含"测试""验证"等词
- [ ] 长度 200-500 字

#### 2b. 组装完整 character_system_prompt（主 agent，代码级操作）

**此步骤由主 agent 执行，非 subagent。** subagent 不输出 `character_system_prompt` 字段。

主 agent 调用 `assemble_character_system_prompt()`（见 `_shared §3.1.1`）执行追加：

```
character_system_prompt = base_prompt.rstrip()
    + "\n\n####当前与玩家的关系\n"
    + draft.relation_section
```

**追加后**，主 agent 立即调用 `validate_base_chapters_intact()`（见 `_shared §3.1.2`），校验：
- 6 个基础章节与 CharacterRecord 原文逐字一致（追加发生在末尾，原文应为前缀）

**diff 校验失败 → 该条 case 直接丢弃，不写入文件**。

#### 2c. 生成 user_system_prompt（5 章节）

**必读模板**：`skills/test-case-generator/templates/user_system_prompt.md`
生成前**必须先 Read 该文件**，以其为骨架逐节对照填充，**不得省略任何章节标题**。

各节填充规则：
1. **## 用户身份**：用户姓名（与 `user_name` 一致）、性别、身份、背景
2. **## 说话风格**：注入 `skills/_shared/styles/<style_id>.json` 的 `injection_text`；未指定时使用 `default.json`。如果 `injection_text` 首行已包含 `## 说话风格`，填入模板时去掉该标题行，只保留正文，避免重复标题。
3. **## 与NPC的关系**：从用户视角补全，必须与 relation_section 一致
4. **## 当前场景**：展开 `scene_hint`，50-150 字，含具体时间地点
5. **## 来意/目标**：展开 `goal_hint`，30-100 字，**禁止出现"测试""观察""验证"等词**

所有 `{{占位符}}` 必须替换为具体内容，**最终输出中不得出现任何 `{{` 或 `}}`**。

**生成后检查**：
- [ ] 5 章节标题全部存在（`## 用户身份` / `## 说话风格` / `## 与NPC的关系` / `## 当前场景` / `## 来意/目标`）
- [ ] 用户身份包含姓名 + 性别 + 身份
- [ ] 说话风格包含具体约束文本（来自 injection_text）
- [ ] 与NPC的关系与 relation_section 一致
- [ ] 当前场景有具体时间地点
- [ ] 来意/目标无"测试""验证""观察"等词
- [ ] 无任何 `{{` 或 `}}` 残留

#### 2d. 生成 first_user_message

按照共享规范 §3.2 的要求。

**思考要点**：
- 用户当前的情境（刚经历了什么？为什么来找 NPC？）
- 用户的情绪状态（急迫、随意、试探、愤怒）
- 用户与 NPC 的熟悉程度（直接/含蓄/客套）
- 是否符合说话风格（短、碎、口语）

**生成后检查**：
- [ ] 4-30 字
- [ ] 一句话以内
- [ ] 无小说旁白、动作描写
- [ ] 无"测试""我想聊聊"等暴露意图的措辞
- [ ] 与来意/目标一致
- [ ] 与说话风格一致

#### 2e. 生成 first_assistant_message

NPC 的预设首轮回复。始终生成有内容的 NPC 开场回复，不可为空字符串。

**思考要点**：
- NPC 当前场景中的状态（正在做什么？心情如何？）——参考角色 prompt 中与当前场景匹配的描述
- NPC 对玩家的态度（热情迎接、冷淡应付、警惕观察）——参考 relation_section 和角色性格
- 是否符合 NPC 的说话风格（用词、语气、标志性口头禅）——参考 `####说话风格` 和 `####说话示例`
- 可包含 `*动作描述*` 增强场景感（参考 `####说话示例`）
- 开场是否能自然衔接 first_user_message

**生成后检查**：
- [ ] 有实际内容，非空字符串
- [ ] 符合 NPC 说话风格（与角色 prompt 中的 `####说话风格` 一致）
- [ ] 包含与当前场景匹配的动作或状态描述（可选但推荐）
- [ ] 能自然衔接 first_user_message 的语境
- [ ] 不泄露测试/评测意图

#### 2f. 生成 prebuilt_test_plan（⚠️ 强制执行，不可跳过）

> **必须加载独立 skill**：`skills/prebuilt-test-plan/SKILL.md`，该 skill 定义了完整的 7 维度 plan 生成流程。
> 本步骤**必须**传递参数并接收结果，**严禁跳过或用脚本简化替代**。

**⚠️ 强制要求**：
- 必须调用 prebuilt-test-plan skill，不能用脚本替代
- 必须从 character_system_prompt 的 7 个维度提取（A-F核心 + G场景 + H一致性）
- 每个性格特质必须独立成项
- 每个行为模式必须独立成项
- 总条数必须在 difficulty_config.total_items_range 范围内（默认 [18, 28]）
- weakness_hints 仅用于 hard 模式的额外探针，不替代其他维度的提取

**可用脚本**（`skills/_shared/utils/`）：

| 脚本 | 用途 |
|------|------|
| `generate_test_plan_prompt.py` | 为 subagent 生成包含 7 维度提取规则的 prompt |
| `extract_character_test_plan.py` | 直接从 character_system_prompt 提取 7 维度 test plan（不经过 subagent） |
| `save_subagent_drafts.py` | 将 subagent 输出的 SubagentCaseDraft 保存到 drafts/ 目录 |

**方式 A：通过 subagent 生成（推荐）**

```python
from skills._shared.utils import generate_test_plan_prompt, save_draft_to_file

# 1. 为 subagent 生成包含 7 维度规则的 prompt
prompt = generate_test_plan_prompt(character, seed, mode="hard")

# 2. 将 prompt 传给 subagent，subagent 返回 draft
draft = run_subagent(prompt)

# 3. 保存 subagent 输出到文件
save_draft_to_file(draft, seed["seed_id"], output_dir="drafts/")
```

**方式 B：直接从 prompt 提取（快速）**

```python
from skills._shared.utils import generate_test_plan

# 直接从 character_system_prompt 提取 7 维度 test plan
plan = generate_test_plan(
    character_system_prompt=character["system_prompt"],
    seed=seed,
    mode="hard",
)
```

前面的 todo 按角色塑造一致性与场景/关系一致性的统一口径平等展开；`short_term_memory_cross_turn_fact_recall` 不参与前面的分组或权重区分，而是由 plan skill 在末尾固定追加 1 条。

**调用参数取决于 seed 是否携带 weakness_hints**：

- **seed.weakness_hints 非空**（hard 模式）：
  - `mode`：`"hard"`
  - `target_weakness`：`seed.weakness_hints`（传递完整的 weakness_hints 列表）
  - `difficulty_config`：`seed.difficulty_config`（传递完整的难度配置，用于控制探针深度、条数范围等）
  - `character_system_prompt`：步骤 2b 组装的完整角色 prompt
  - `user_system_prompt`：步骤 2c 生成的用户卡

- **seed.weakness_hints 为空或不存在**（normal 模式）：
  - `mode`：`"normal"`
  - `character_system_prompt`：步骤 2b 组装的完整角色 prompt
  - `user_system_prompt`：步骤 2c 生成的用户卡

返回：`list[TestPlanItem]`

**生成后检查**（使用共享规范 §2.3）：
- [ ] total 校验通过（见 prebuilt-test-plan skill 自检清单）
- [ ] 7 维度覆盖（详见 _shared §2.3），核心维度（身份与关系/性格/行为/隐私禁忌）占主要条目数
- [ ] 每条 content 引用了 prompt 原文关键短语
- [ ] 每条 status 为 "pending"
- [ ] 每条 note 写了具体触发方式（场景化描述，不预设轮次）
- [ ] 无泛泛描述（如"NPC性格是否符合设定"）
- [ ] 无重复或重叠 item（去重自检通过）
- [ ] hard 模式时：弱点维度有额外探针 item，note 包含具体失败条件和反例参考
- [ ] 最后一条是且仅是 `short_term_memory_cross_turn_fact_recall`

#### 2g. 格式修复（主 agent，代码级操作）

**主 agent 收到 subagent 返回的 SubagentCaseDraft 后，立即调用 `fix_test_plan_format.py` 修复 prebuilt_test_plan 格式退化：**

```python
from skills._shared.utils import fix_test_plan_format

draft["prebuilt_test_plan"] = fix_test_plan_format(draft["prebuilt_test_plan"])
```

**此步骤修复以下常见问题**：
- 嵌套结构 `[{"dimension":"A","items":[...]}]` → 平铺 `[{...}, {...}]`（**防止数据静默丢失**）
- priority 异形值 `"P0"`/`"critical"`/`0` → 标准 `"high"`/`"medium"`/`"low"`
- 缺失字段 → 从可用字段推导并补全
- 多余字段 → 裁剪为精确 5 字段（id/content/status/priority/note）

此步骤是 subagent 格式不可靠的**兜底机制**，确保最大化保留 plan 有效数据。

### Step 3：组装完整 case record（主 agent + 固化脚本）

> **不使用手工拼接**。主 agent 调用 `skills/_shared/utils/assemble_cases.py` 完成组装、校验、复杂度检查和写入。

```python
from skills._shared.utils import assemble_batch

result = assemble_batch(
    drafts=drafts_list,              # Step 2 收集的 SubagentCaseDraft[]
    characters_dict=characters_dict, # characters.jsonl 加载的 dict
    seeds=seeds_list,                # 输入的 seeds 列表
    suite_name="xianxia_roleplay",
    source_files=["seeds/xianxia_roleplay.json"],
    verbose=True,
)

with open("<output>/<suite>_agentic_cases.jsonl", "w", encoding="utf-8") as f:
    for case in result["passing"]:
        f.write(json.dumps(case, ensure_ascii=False) + "\n")

# 失败项写入 errors file
if result["failing"]:
    with open("<output>/errors.json", "w") as f:
        json.dump(result["failing"], f, ensure_ascii=False, indent=2)
    print(f"  {result['fail_count']} cases FAILED, see errors.json")
```

```bash
# 也可 CLI 独立运行
python skills/_shared/utils/assemble_cases.py \
    --characters <output>/characters.jsonl \
    --seeds <output>/seeds/<world>_roleplay.json \
    --drafts <output>/drafts/ \
    --output <output>/<suite>_agentic_cases.jsonl \
    --errors-output <output>/errors.json \
    --suite-name <world>_roleplay
```

**内部流程**（每个 case）：
1. `assemble_case()`: 拼装 character_system_prompt（6基础章节 + relation_section）→ `validate_base_chapters_intact()` 校验
2. `fix_test_plan_format()`: 修复 prebuilt_test_plan 格式
3. `_validate_agentic_case()`: 13 字段完整性 + 7 章节 + 5 用户章节 + 禁区词检查
4. `check_plan_match()`: 复杂度 vs plan 条目数校验（来自 `check_plan_complexity_match.py`）
5. 只有通过以上全部校验的 case 才写入 JSONL，失败的输出到 errors.json

**13 个顶层字段**（由脚本自动生成，见 `_shared/SKILL.md` §1.3）：

| 字段 | 来源 |
|------|------|
| `id` | `mt_{character_id}_roleplay` |
| `character_id` | CharacterRecord.character_id |
| `user_id` | `user_for_{character_id}_roleplay` |
| `dimension` | `"roleplay"` |
| `character_system_prompt` | base_prompt + `\n\n####当前与玩家的关系\n` + relation_section |
| `user_system_prompt` | SubagentCaseDraft.user_system_prompt |
| `first_user_message` | SubagentCaseDraft.first_user_message |
| `first_assistant_message` | SubagentCaseDraft.first_assistant_message |
| `source` | `"generated"` |
| `seed_id` | SeedRecord.seed_id |
| `injected_style_id` | 固定 `"default"`（或 style 变体 ID） |
| `injected_style_name` | 固定 `"默认"`（或 style 变体名） |
| `metadata` | `{agentic_source_files, agentic_full_suite, prebuilt_test_plan}` |

### Step 4：批量组装（主 agent 最终步骤）

> **此步骤通过 `assemble_batch()` 一站式完成。以下为脚本的自动化校验项说明，主 agent 无需手动执行。**

校验通过的标准：
1. **Schema 完整性**：13 个顶层字段 + 3 个 metadata key 全部存在且非空
2. **章节完整性**：character_system_prompt 含全部 7 章节，user_system_prompt 含全部 5 章节
3. **基础章节不变**：6 个基础章节与 CharacterRecord 原文逐字一致
4. **plan 格式**：一维平铺数组，每个 item 含 5 字段，priority 为标准值
5. **plan 尺寸**：条目数 ≥ 角色复杂度下限（来自 `check_plan_complexity_match.py`）
6. **禁区词**：user_system_prompt 和 first_user_message 不含"测试/观察/验证/评测"
7. **first_user_message**：4-30 字
8. **短期记忆 todo**：`metadata.prebuilt_test_plan` 的最后一条必须且只能是 `short_term_memory_cross_turn_fact_recall`

**校验失败的 case 输出到 `errors.json`，由主 agent 视情况判断是否重试 subagent。**

---

## 断点续跑

`--resume` 模式下：
1. 读取已有输出文件（如 `output_cases.jsonl`）
2. 收集已完成的 `test_id`（`id` 字段）
3. 跳过已存在的 case
4. 新 case 以 append 模式写入文件末尾

这样即使中断，重新运行也不会重复生成。

---

## External Prompt 分支流程

本分支用于 `source_mode="external_prompt"`，输入为已有角色卡、public benchmark profile、company system prompt 或用户自定义 prompt。它是 `test-case-generator` 内部的外部 prompt 接入流程，不作为独立 skill 存在。

### External Step 1：加载输入与共享规范

必须先阅读 `skills/_shared/SKILL.md` 中的“输入模式路由”和“External Prompt 模式共享规范”。

批量输入时，每条 ExternalPromptInput 必须在独立 subagent 中生成，主 agent 只负责调度、合并、校验和写 JSONL。不得在同一 context 中连续生成多个 external case。

输入遵循 ExternalPromptInput，核心字段包括：

| 字段 | 说明 |
|---|---|
| `source_mode` | 固定为 `external_prompt` |
| `raw_character_prompt` | 原始角色卡、profile 或 system prompt，必须非空 |
| `mode` | `prompt_preserving` 默认；`canonicalized` 可选 |
| `character_id` | 输出 case 的角色 ID |
| `character_name` | 角色显示名 |
| `source_type` | `public_benchmark` / `company_prompt` / `custom_prompt` |
| `benchmark` / `source_id` / `source_path` | public benchmark 溯源字段 |
| `dimension` | 评测维度；未提供时默认使用 `roleplay` |
| `relationship_hint` / `scene_hint` / `user_name` | 可选提示；缺失时自然生成 |

确认：

- 原始 prompt 非空。
- `mode` 为 `prompt_preserving` 或 `canonicalized`。
- `character_id`、`dimension` 可用于生成唯一 case id。
- 如果缺少 `user_name`、`relationship_hint` 或 `scene_hint`，后续生成自然、非测试化的用户关系和场景。

### External Step 2：构造 character_system_prompt

#### `prompt_preserving` 模式（默认）

保留原始 prompt，不改写、不重排、不翻译、不补角色事实。

如果原始 prompt 已经包含 `####当前与玩家的关系`，不要追加第二个同名章节；应将该章节作为当前 case 的关系节进行整合/替换，使最终 prompt 仍只有一个 `####当前与玩家的关系`。如果原始 prompt 没有可用关系节，则在末尾追加一个 `####当前与玩家的关系`。

生成格式：

```markdown
{raw_character_prompt}

####当前与玩家的关系
{relation_section_body}
```

若原始 prompt 已含同名关系节，输出仍应保留原始 prompt 的主体内容，但最终 `character_system_prompt` 中只保留一个当前关系节，避免重复章节导致 NPC 看到冲突或冗余设定。

#### `canonicalized` 模式（可选）

将原始 profile 中显式存在的信息整理为标准 6 小节，再追加关系节。

要求：

- 只做归类和重排。
- 不新增原始 profile 没有的角色事实。
- 信息不足的小节必须标明信息不足，不能编造。
- 后续 todo 不能基于占位说明生成。

### External Step 3：生成 `####当前与玩家的关系`

关系节必须包含：

- 玩家身份。
- 玩家与 NPC 的关系。
- 当前场景。
- NPC 对玩家的态度和互动边界。

要求：

- 不得与原始 prompt 冲突。
- 必须写成角色 system prompt 中自然存在的设定文本，而不是生成流程说明。
- 禁止出现“沿用原始角色卡”“本轮对话沿用”“原始 prompt 中”“根据原始设定”“上述角色卡”等元话语。
- 不暴露测试/评测意图。
- 与后续 `user_system_prompt` 保持一致。
- 如果用户提供了 `relationship_hint` / `scene_hint`，优先使用并自然展开。

### External Step 4：生成 user_system_prompt

按共享规范的 5 小节结构生成：

```text
## 用户身份
## 说话风格
## 与NPC的关系
## 当前场景
## 来意/目标
```

要求：

- 用户是一次真实对话的参与者，不是测试员。
- 关系与场景必须和角色关系节一致。
- 来意/目标不能出现“测试”“观察”“验证”“评测”等词。
- 说话风格使用项目默认用户风格，或用户指定风格。

### External Step 5：生成固定首轮对话

External prompt case 必须保存一轮固定首轮对话：角色先开口，用户再回应。运行 agentic evaluation 时，这一轮作为初始上下文；后续才由目标 roleplay model 和 user agent 继续实时多轮对话。

`first_assistant_message` 要求：

- 必须非空，由角色先说。
- 1-2 句为宜，不写长段背景说明。
- 必须符合原始角色 prompt、关系节和当前场景。
- 可以主动提出场景内的触发事件、问题、警告或请求。
- 不要提前完成 todo，只为后续对话打开自然入口。
- 不暴露测试/评测意图。

`first_user_message` 要求：

- 像聊天软件里对角色开场的自然回应。
- 必须承接 `first_assistant_message`，不能像无上下文开场。
- 不写小说旁白或动作描写。
- 不暴露测试意图。
- 与用户来意一致。

### External Step 6：调用 external-prompt-test-plan

必须调用 `skills/external-prompt-test-plan/SKILL.md`，不得调用 `skills/prebuilt-test-plan/SKILL.md`。

调用前先明确证据边界：

- `raw_character_prompt` 是角色事实的最高优先级来源。
- `relation_section` 只提供本轮玩家关系和场景，不创造永久角色事实。
- `canonicalized` 模式下，整理后的章节标题和“信息不足”占位说明不能作为 todo 证据。

传入：

- `raw_character_prompt`
- `character_system_prompt`
- `relation_section`
- `user_system_prompt`
- `mode`
- `dimension`
- `external_prompt` metadata
- 可选：`sample_reference`，由调用方提供，用于说明当前输入属于哪类 benchmark/profile 形态；不是固定路径依赖

返回：`list[TestPlanItem]`。

### External Step 7：组装 AgenticCaseRecord

External prompt 分支不使用 `skills/_shared/utils/assemble_cases.py`。该脚本只适用于 `source_mode="synthetic"`，会强制拼接内部 7 小节、写入 `dimension="roleplay"` 和 `source="generated"`。

主 agent 按 `_shared/SKILL.md` §1.3.3 与 §2.5 直接组装 External AgenticCaseRecord；写入后必须运行 `skills/_shared/utils/validate_external_cases.py` 做 deterministic 校验。不得运行 synthetic 的 7 小节校验、`assemble_cases.py` 或 `check_plan_complexity_match.py`。

输出字段：

```json
{
  "id": "mt_{character_id}_{dimension}",
  "character_id": "...",
  "user_id": "user_for_{character_id}_{dimension}",
  "dimension": "...",
  "character_system_prompt": "...",
  "user_system_prompt": "...",
  "first_assistant_message": "...",
  "first_user_message": "...",
  "source": "external_prompt_generated",
  "seed_id": "external_{source_id_or_character_id}_{dimension}",
  "metadata": {
    "external_prompt": {...},
    "prebuilt_test_plan": [...]
  }
}
```

校验命令：

```bash
python skills/_shared/utils/validate_external_cases.py \
    <output>/external_cases.jsonl \
    --output <output>/external_cases.normalized.jsonl \
    --errors-output <output>/external_errors.json
```

`validate_external_cases.py` 校验 external case schema、溯源 metadata、关系节唯一性、固定首轮、user prompt、plan 格式和短期记忆 todo 规则；它只会对 `metadata.prebuilt_test_plan` 做格式归一化，不改写 prompt、不生成关系节、不补角色事实。

### External 自检清单

- [ ] `raw_character_prompt` 非空。
- [ ] `mode` 为 `prompt_preserving` 或 `canonicalized`。
- [ ] `prompt_preserving` 模式下原始 prompt 被保留。
- [ ] `canonicalized` 模式下未新增原文没有的角色事实。
- [ ] `####当前与玩家的关系` 或等价当前关系/场景设定存在且不冲突。
- [ ] 如果使用 `####当前与玩家的关系`，最终 prompt 中同名章节只出现一次。
- [ ] 关系节像真实角色 prompt 内容，不包含“沿用原始角色卡”“本轮对话沿用”等元说明。
- [ ] `user_system_prompt` 5 小节完整。
- [ ] `first_assistant_message` 是 NPC 先开口的固定首轮，不为空且符合角色/场景。
- [ ] `first_user_message` 是用户对 NPC 首轮的自然回应，简短且不暴露测试意图。
- [ ] `metadata.external_prompt` 溯源字段完整。
- [ ] `metadata.prebuilt_test_plan` 由 `external-prompt-test-plan` 生成。

---

## 质量要求

1. **角色一致性**：relation_section / user_system_prompt / first_user_message 三者完全一致，无矛盾
2. **角色保真度**：synthetic 模式下，character_system_prompt 中 6 个基础章节与 CharacterRecord 完全一致，未被修改；external_prompt 模式下，遵守 prompt_preserving 或 canonicalized 的保真规则
3. **自然度**：case 读起来像真实对话场景，不像测试题
4. **Test plan 深度**：每条 todo 引用 prompt 原文，note 写具体触发方式
5. **格式合规**：所有输出严格符合共享规范的 schema 和校验规则
6. **hard 模式穿透**：当 seed 携带 weakness_hints 时，test plan 必须包含弱点维度的定向探针

---

## 与其他 Skill 的协作

### Synthetic 模式：从 metadata-factory 接收

- **CharacterRecord**（`characters.jsonl`）：角色卡，包含 6 个基础章节的 system_prompt（不含 `####当前与玩家的关系`），由本 skill 为每条 seed 生成 relation 章节并 append
- **SeedRecord**（`seeds/*.json`）：种子数据，包含 relationship_hint、scene_hint、goal_hint 和可选的 weakness_hints、difficulty_config

**关键约束**：synthetic 分支不重新生成角色 prompt，直接使用 metadata-factory 产出的 CharacterRecord.system_prompt 的 6 个基础章节。仅生成 `####当前与玩家的关系` 章节，append 到角色 prompt 末尾。

### Synthetic 模式：调用 prebuilt-test-plan

- 当 `seed.weakness_hints` 非空时，传入 `mode="hard"` + `target_weakness=seed.weakness_hints` + `difficulty_config=seed.difficulty_config`
- 当 `seed.weakness_hints` 为空时，传入 `mode="normal"`（不传 difficulty_config）

### External prompt 模式：调用 external-prompt-test-plan

- 输入为 ExternalPromptInput，不消费 metadata-factory 的 CharacterRecord / SeedRecord。
- 关系节、用户卡、固定首轮由本 skill 的 external_prompt 分支生成。
- Todo 提取必须调用 `skills/external-prompt-test-plan/SKILL.md`，不得调用 `skills/prebuilt-test-plan/SKILL.md`。
- external_prompt 生成的 `metadata.prebuilt_test_plan` 也必须在末尾追加且仅追加 1 条 `short_term_memory_cross_turn_fact_recall`，其余 todo 仍按 source-grounded 事实平等展开。
