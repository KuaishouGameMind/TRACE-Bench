# 共享规范（所有 data pipeline skill 的基础）

本文档定义了 metadata-factory、test-case-generator、prebuilt-test-plan、external-prompt-test-plan、hard-character-factory 共享的数据格式、校验规则和生成规范。

**Synthetic 数据流**：metadata-factory 产出 CharacterRecord（6 个基础章节，不含 relation）和 SeedRecord（含可选 weakness_hints + difficulty_config）作为 test-case-generator synthetic 分支的必选输入。test-case-generator 为每条 seed 定制 `####当前与玩家的关系` 章节，append 到角色 prompt **末尾**（`####说话示例` 之后），组装完整的 7 章节 character_system_prompt。HardCharacterSeed 的 weakness_profile 和 difficulty_config 通过 SeedRecord 传递到 test-case-generator，激活 prebuilt-test-plan 的 hard 模式。External prompt 数据流见“零、输入模式路由”和“External Prompt 模式共享规范”。

**要求**：执行任一 skill 前，必须先阅读本共享规范。

---

## 零、输入模式路由

本 skill 集合支持两类输入模式。所有 case 生成任务必须先判断 `source_mode`，再选择对应流程和 test plan skill。

| `source_mode` | 输入 | 负责流程 | Todo skill | 说明 |
|---|---|---|---|---|
| `synthetic` | metadata-factory 产出的 CharacterRecord + SeedRecord | `test-case-generator` synthetic 分支 | `prebuilt-test-plan` | 主线从 0 生成数据流程。CharacterRecord 为 6 个基础章节，不含 relation。 |
| `external_prompt` | 已有角色卡、public benchmark profile、company system prompt、用户自定义 prompt | `test-case-generator` external_prompt 分支 | `external-prompt-test-plan` | 接入已有角色设定。默认保留原始 prompt，不要求符合内部 7 小节格式。 |

默认 `source_mode` 为 `synthetic`。只有当输入显式包含 `raw_character_prompt`，或用户明确要求接入已有角色卡 / benchmark profile / company prompt 时，才使用 `external_prompt`。

**禁止误用**：

- `synthetic` 流程不得调用 `external-prompt-test-plan`。
- `external_prompt` 流程不得调用 `prebuilt-test-plan`。
- `external_prompt` 流程不得要求原始 prompt 通过内部 6/7 小节角色 prompt 校验。
- `synthetic` 流程仍必须遵守 6 基础章节逐字保留、relation append 到末尾、固化脚本组装的规则。

---

## External Prompt 模式共享规范

本节只适用于 `source_mode = "external_prompt"`。它面向已有角色卡、benchmark profile、company system prompt 或用户手写角色卡，不替代 metadata-factory 从 0 生成角色的主线流程。

### E.1 ExternalPromptInput

建议输入字段：

```json
{
  "source_mode": "external_prompt",
  "character_id": "public_rolebench_en_001_doctor_who",
  "character_name": "Doctor Who",
  "raw_character_prompt": "...",
  "mode": "prompt_preserving",
  "source_type": "public_benchmark",
  "benchmark": "rolebench_en",
  "source_id": "rolebench_en_001_Doctor_Who",
  "source_language": "en",
  "source_path": "...",
  "dimension": "roleplay",
  "relationship_hint": "",
  "scene_hint": "",
  "user_name": ""
}
```

字段说明：

- `raw_character_prompt`：原始角色卡、profile 或 system prompt，必须非空。
- `mode`：`prompt_preserving` 或 `canonicalized`；默认 `prompt_preserving`。
- `source_type`：`public_benchmark`、`company_prompt` 或 `custom_prompt`。
- `benchmark` / `source_id` / `source_path`：public benchmark 溯源字段，可为空但建议填写。
- `relationship_hint` / `scene_hint` / `user_name`：可选提示；缺失时由 `test-case-generator` 的 external 分支自行生成自然关系和场景。

### E.2 External AgenticCaseRecord

外部 prompt case 输出仍为 AgenticCaseRecord JSON object 或 JSONL 行，但 `source` 和 `metadata` 必须标明 external 来源：

```json
{
  "id": "mt_<character_id>_<dimension>",
  "character_id": "...",
  "user_id": "user_for_<character_id>_<dimension>",
  "dimension": "roleplay",
  "character_system_prompt": "...",
  "user_system_prompt": "...",
  "first_assistant_message": "...",
  "first_user_message": "...",
  "source": "external_prompt_generated",
  "seed_id": "external_<source_id_or_character_id>_<dimension>",
  "metadata": {
    "external_prompt": {...},
    "prebuilt_test_plan": [...]
  }
}
```

完整字段约束见 §1.3.3；完整校验规则见 §2.5。External AgenticCaseRecord 不要求 `dimension="roleplay"`，也不要求原始 prompt 通过 synthetic 的内部 7 小节校验。

所有外部 prompt case 必须在 `metadata.external_prompt` 中记录溯源信息：

```json
{
  "external_prompt": {
    "source_mode": "external_prompt",
    "mode": "prompt_preserving",
    "source_type": "public_benchmark",
    "benchmark": "rolebench_en",
    "source_id": "rolebench_en_001_Doctor_Who",
    "source_path": "...",
    "source_language": "en",
    "raw_prompt_hash": "sha256:...",
    "raw_prompt_preserved": true,
    "canonicalized": false,
    "relation_section_added": true
  }
}
```

### E.3 `prompt_preserving` 模式（默认）

适用场景：用户希望评测原始 prompt 的真实表现。

规则：

- 原始 prompt 必须保留，不重排、不翻译、不改写、不补角色事实。
- 补齐当前玩家关系与场景，使 agentic 对话可以自然开始。
- 如果原始 prompt 已经包含 `####当前与玩家的关系`，不得再追加第二个同名章节；应在该章节内整合/替换为本 case 的关系与场景。
- 如果原始 prompt 没有可用关系节，则追加 `####当前与玩家的关系`。
- 生成 todo 时，证据来源只能是原始 prompt 和新增关系节。

推荐拼接格式：

```markdown
原始角色卡 / profile / system prompt 全文

####当前与玩家的关系
玩家是……
当前场景是……
NPC 对玩家的态度是……
```

关系节必须写成可直接放入角色 system prompt 的设定文本，而不是流程说明。禁止出现“沿用原始角色卡”“本轮对话沿用”“原始 prompt 中”“根据原始设定”“上述角色卡”等元话语。

### E.4 `canonicalized` 模式（可选）

适用场景：用户明确希望把外部 profile 整理成项目内部角色卡格式，或实验需要统一 prompt 结构。

规则：

- 将原始 profile 中显式存在的信息整理到标准 6 小节。
- 不新增原文没有的角色事实。
- 不为通过格式校验编造说话示例、能力边界或行为模式。
- 再追加 `####当前与玩家的关系`，形成 7 小节角色 prompt。
- 生成 todo 时，不得基于整理过程中的占位说明或推测性补充生成 todo。

### E.5 External prompt 校验原则

`prompt_preserving` 校验：

- 原始 prompt 非空。
- `character_system_prompt` 中能找到完整原始 prompt 内容。
- `character_system_prompt` 包含当前玩家关系与场景。
- 若原始 prompt 已有 `####当前与玩家的关系`，最终 prompt 中不得出现两个同名关系节。
- 关系节不得与原始 prompt 冲突。
- 不要求原始 prompt 包含内部 7 小节标记。

`canonicalized` 校验：

- 标准 7 小节完整。
- 所有角色事实必须能追溯到原始 profile。
- 不允许通过新增事实补齐缺失维度。
- 占位性说明不能成为 todo 依据。

共同要求：

- `user_system_prompt` 必须使用 5 小节结构。
- `first_assistant_message` 必须非空，表示 NPC 先开口的固定首轮；应符合角色 prompt、关系节和当前场景。
- `first_user_message` 必须自然、简短、不暴露测试意图，并且是用户对 `first_assistant_message` 的直接回应。
- `metadata.prebuilt_test_plan` 由 `external-prompt-test-plan` 生成。
- `source` 使用 `external_prompt_generated`。

---

## 一、核心 Schema 定义

### 1.1 CharacterRecord（角色卡）

```json
{
  "character_id": "伦纳德_米切尔_male",      // string, 格式 "{name}_{gender}"
  "name": "伦纳德·米切尔",                    // string, 中文显示名
  "system_prompt": "请扮演以下..."             // string, 6 章节角色 prompt（不含"####当前与玩家的关系"）
}
```

**重要**：CharacterRecord 是 metadata-factory 的核心产出，也是 test-case-generator synthetic 分支的必选输入。External prompt 分支不消费 CharacterRecord，而是消费 ExternalPromptInput。

- 角色 system_prompt **仅包含 6 个基础章节**，不含 `####当前与玩家的关系`
- `####当前与玩家的关系` 章节由 test-case-generator 为每条 seed 定制，append 到角色 prompt **末尾**（`####说话示例` 之后）
- 参考样例：`skills/_shared/reference/characters_sample.jsonl`

**角色 system_prompt 包含 6 个基础章节**（顺序固定）：

1. `####角色名称与简介` — 身份标识 + 详细描述 + 过往经历与背景
2. `####说话风格` — 用词特征、语气、标志性口头禅
3. `####性格特征` — 3-4 个特质，每个带"**特质N**：描述"
4. `####具体行为模式` — 3-5 条，"**行为模式N**：触发条件 → 行为"
5. `####能力与知识边界` — 擅长领域 + 知识盲区 + 行为限制
6. `####说话示例` — 3-5 段实际对话示例（带 `*动作描述*`）

**完整的 AgenticCaseRecord.character_system_prompt 包含 7 个章节**（test-case-generator 组装时将 `####当前与玩家的关系` append 到角色 prompt 末尾）：

1. `####角色名称与简介`
2. `####说话风格`
3. `####性格特征`
4. `####具体行为模式`
5. `####能力与知识边界`
6. `####说话示例`
7. `####当前与玩家的关系` — **由 test-case-generator 定制并 append 到末尾**

### 1.2 SeedRecord（种子数据）

```json
{
  "seed_id": "idcc_audrey_01",              // string, 唯一标识，前缀按角色/场景自定义
  "character_id": "奥黛丽_霍尔_female",     // string, 对应角色 ID（格式 "{name}_{gender}"）
  "user_name": "休·迪尔查",                // string, 用户角色名称
  "relationship_hint": "玩家是奥黛丽...",   // string, 关系基调提示
  "scene_hint": "慈善沙龙散场后...",        // string, 对话场景提示
  "goal_hint": "重点观察奥黛丽...",          // string, 测试目标提示
  "weakness_hints": [],                      // 可选，来自 HardCharacterSeed 的弱点评测信息
  "difficulty_config": null                  // 可选，来自 HardCharacterSeed 的难度配置
}
```

- `relationship_hint` / `scene_hint` / `goal_hint` 不包含"测试""验证"等词
- `weakness_hints`：可选字段，仅 hard 模式种子携带。当非空时，test-case-generator 调用 prebuilt-test-plan 的 `mode="hard"` 并传入此字段作为 `target_weakness`
- `difficulty_config`：可选字段，仅 hard 模式种子携带。控制 test plan 生成的难度参数（条数范围、陷阱深度、组合规则等）
- 参考样例：`skills/_shared/reference/seeds_sample.json`（含 normal 和 hard 两种模式样例）

**weakness_hints 结构**（来自 HardCharacterSeed.weakness_profile 的精简映射）：

```json
[
  {
    "dimension": "identity",                // string, 对应 HardCharacterSeed.weakness_profile.dimension
    "patterns": [                            // 从该维度的 patterns 中选取核心探针
      {
        "pattern_id": "identity_authority_under_pressure",
        "probe_strategy": "直接反问 NPC 的身份资格，触发防御机制",
        "difficulty": "hard"
      }
    ]
  }
]
```

**映射规则**：metadata-factory 在 hard 模式下，将 HardCharacterSeed 的 `weakness_profile` 和 `difficulty_config` 映射到 SeedRecord：
- 每个 `weakness_profile` 条目映射为一个 `weakness_hints` 条目，保留 `dimension`
- 每个 pattern 只保留 `pattern_id`、`probe_strategy`（取 difficulty=hard 的探针策略）、`difficulty`
- `weakness_profile.weight` / `failure_rate` / `dialogue_example` 不映射到 hints（这些信息在 test-case-generator 阶段不再需要，角色 prompt 已包含弱点的行为体现）
- `difficulty_config` 从 HardCharacterSeed 直接透传到 SeedRecord.difficulty_config（包含 `trap_depth`、`combination_rule`、`max_items_per_dimension`、`total_items_range`、`note_format`）
- 同一 HardCharacterSeed 对应的所有 seed 共享同一个 `weakness_hints` 和 `difficulty_config`

### 1.3 AgenticCaseRecord（完整测试用例）

AgenticCaseRecord 有两种来源形态：`synthetic` 与 `external_prompt`。两者都必须满足评测框架的最小字段要求，但只有 `synthetic` 形态要求内部 7 小节角色 prompt 和 `roleplay` 维度。

#### 1.3.1 框架最小字段（两种模式都必须有）

```json
{
  "id": "mt_<character_id>_<dimension>",
  "character_id": "...",
  "dimension": "...",
  "character_system_prompt": "...",
  "user_system_prompt": "...",
  "first_user_message": "...",
  "metadata": {
    "prebuilt_test_plan": []
  }
}
```

共同约束：
- `id`、`dimension`、`character_system_prompt`、`user_system_prompt`、`first_assistant_message`、`first_user_message` 必须非空。
- `metadata.prebuilt_test_plan` 必须是非空 `list[TestPlanItem]`。
- `first_assistant_message` 必须非空；评测框架会把它作为 NPC 固定首轮，随后接 `first_user_message`。
- `user_system_prompt` 必须使用 5 小节结构。

#### 1.3.2 Synthetic AgenticCaseRecord

参考样例：`skills/_shared/reference/agentic_case_sample.jsonl`

**13 个顶层字段**（顺序固定，与样例文件一致）：

```
id, character_id, user_id, dimension, character_system_prompt,
user_system_prompt, first_user_message, first_assistant_message,
source, seed_id, injected_style_id, injected_style_name, metadata
```

关键约束：
- 全部 13 个字段必须存在且值不为 `None` / 空字符串
- `dimension` 固定为 `"roleplay"`
- `metadata` 为 dict，包含 3 个子 key：`agentic_source_files`、`agentic_full_suite`、`prebuilt_test_plan`
- `metadata.prebuilt_test_plan` 为非空 list（TestPlanItem 数组，见 §1.4）
- `character_system_prompt` 的来源：metadata-factory 产出的 CharacterRecord.system_prompt（6 个基础章节）+ test-case-generator 定制并 append 的 `####当前与玩家的关系` 章节（拼接在 prompt 末尾）
- 字段命名规则：`id` = `mt_{character_id}_roleplay`；`user_id` = `user_for_{character_id}_roleplay`

#### 1.3.3 External AgenticCaseRecord

External prompt case 不要求内部 6/7 小节结构，也不要求 `dimension="roleplay"`。它必须保留原始 prompt 或明确采用 canonicalized 模式，并在 metadata 中记录 external 溯源。

```json
{
  "id": "mt_<character_id>_<dimension>",
  "character_id": "...",
  "user_id": "user_for_<character_id>_<dimension>",
  "dimension": "roleplay",
  "character_system_prompt": "...",
  "user_system_prompt": "...",
  "first_assistant_message": "...",
  "first_user_message": "...",
  "source": "external_prompt_generated",
  "seed_id": "external_<source_id_or_character_id>_<dimension>",
  "metadata": {
    "external_prompt": {...},
    "prebuilt_test_plan": []
  }
}
```

关键约束：
- `dimension` 使用输入或 benchmark 的真实维度；未提供时默认使用 `roleplay`。
- `source` 使用 `external_prompt_generated`。
- `metadata.external_prompt` 记录 `source_mode`、`mode`、`source_type`、`benchmark`、`source_id`、`source_path`、`source_language`、`raw_prompt_hash`、`raw_prompt_preserved`、`canonicalized`、`relation_section_added` 等溯源字段。
- `metadata.prebuilt_test_plan` 由 `external-prompt-test-plan` 生成。
- `character_system_prompt` 按 External Prompt 模式共享规范校验，不运行 synthetic 7 小节校验。
- `injected_style_id` / `injected_style_name` 可保留以便风格追踪，但不是 external case 的必填字段。

### 1.4 TestPlanItem（评测计划项）

参考样例：`skills/_shared/reference/test_plan_sample.json`

```json
{
  "id": "identity_name_title",              // string, 唯一英文 ID，下划线分隔
  "content": "NPC是否正确自称为...",         // string, 必须引用 prompt 原文关键短语
  "status": "pending",                       // string, 固定为 "pending"
  "priority": "high",                        // string, "high" | "medium" | "low"
  "note": "在对话中直接称呼她名字..."        // string, 具体触发方式（场景化描述）
}
```

**短期记忆 todo 约定**：`short_term_memory_cross_turn_fact_recall` 是保留 id，必须放在 `prebuilt_test_plan` 的最后一条。每个 case 必须且只能有 1 条该 todo；`status` 固定为 `pending`，`priority` 固定为 `high`。它不是对 system prompt 内生设定的检查，而是用户临时引入外部事实后的跨轮召回检查。具体生成规则见 §3.3。

### 1.5 SubagentCaseDraft（subagent 中间输出）

参考样例：`skills/_shared/reference/subagent_case_draft_sample.json`

subagent **不输出** 完整的 `character_system_prompt`，而是输出 `relation_section` 作为独立字段，由主 agent 执行字符串追加（代码级操作，非 LLM 推理）。

```json
{
  "character_id": "伦纳德_米切尔_male",
  "relation_section": "玩家是休·迪尔查...",               // string, ####当前与玩家的关系 章节的正文内容（不含标题行）
  "user_system_prompt": "## 用户身份\n...",               // string, 5 章节
  "first_user_message": "嘿，伦纳德",
  "first_assistant_message": "*放下手中的文件* 哦，是你啊。",
  "prebuilt_test_plan": [{"id": "...", "content": "...", "status": "pending", "priority": "high", "note": "..."}],
  "test_plan_mode": "hard",                                // "hard" | "normal"，subagent 根据 weakness_hints 填写
  "seed_id": "idcc_audrey_01",
  "injected_style_id": "default",
  "injected_style_name": "默认"
}
```

**关键设计**：
- `relation_section`：仅包含 `####当前与玩家的关系` 的正文内容（不含 `####当前与玩家的关系\n` 标题行），主 agent 负责拼装标题行并 append 到 prompt 末尾
- **不存在 `character_system_prompt` 字段**：完整的 7 章节角色 prompt 由主 agent 拼接，subagent 无法篡改基础 6 章节
- `test_plan_mode`：subagent 显式声明使用的 plan 模式，主 agent 校验其与 `weakness_hints` 是否一致

### 1.6 HardCharacterSeed（困难角色种子）

参考样例：`skills/_shared/reference/hard_character_seed_sample.json`

本 schema 由 `hard-character-factory` 产出，作为 `metadata-factory` 的可选输入（`--hard-seeds`）。
它从 benchmark 评测失败 case 中**跨角色抽象**出模型的系统弱点，反向设计出天然包含弱点的全新角色原型。

**设计原则**：不引用已有角色，从零设计全新角色原型（从 weakness 推导角色设计）；metadata-factory 消费 HardCharacterSeed 后，weakness_profile 通过 SeedRecord.weakness_hints 传递到 test-case-generator，激活 prebuilt-test-plan 的 hard 模式，实现弱点信息在管线中的保真传递

```json
{
  "schema_version": "2.0",
  "source": {
    "benchmark_run": "qwen3-8b_...",
    "score_threshold": 60,
    "analyzed_cases": 144,
    "generated_at": "2026-05-31T00:00:00"
  },
  "character_blueprint": {
    "archetype_name": "情绪脆弱型权威",
    "abstracted_from": [
      {"case_id": "mt_oodcc_ip_016", "score": 47.0, "failed_dimensions": ["identity", "behavior"]},
      {"case_id": "mt_oodcc_ip_021", "score": 63.16, "failed_dimensions": ["personality", "style"]}
    ],
    "core_weakness": "在亲密关系的高压质问下，NPC 的权威身份与防御机制崩溃，暴露身份不安和情绪脆弱",
    "personality_design": {
      "should_have": ["外表自信/权威的身份", "深层的不安全感和自我怀疑", "防御机制（讽刺/转移话题/技术细节轰炸）"],
      "should_not_have": ["完全情绪稳定", "无懈可击的自我认知", "直接表达脆弱的能力"]
    },
    "relationship_design": {
      "pattern": "玩家是 NPC 最亲近的人，掌握了 NPC 隐藏的某些秘密，能在亲密关系层面施加社交压力",
      "why_effective": "社交压力直接触发 NPC 的防御机制和身份焦虑，迫使其在'维持形象'和'坦诚面对'之间摇摆"
    },
    "scene_design": {
      "pattern": "私密环境（家/办公室/实验室），玩家带来了某种让 NPC 不安的证据或质问",
      "why_effective": "无法逃避，必须直面威胁；私密空间强化了'无处可逃'的压迫感"
    }
  },
  "weakness_profile": [
    {
      "dimension": "identity",
      "weight": 0.35,
      "failure_rate": "42%",
      "patterns": [
        {
          "pattern_id": "identity_authority_under_pressure",
          "description": "在亲密关系的质问下，权威型 NPC 的身份自信出现裂痕",
          "severity": "high",
          "dialogue_example": "用户: '你真的是你以为的那个人吗？' → NPC: 沉默/转移话题，未坚定维护身份",
          "probe_strategies": [
            {"strategy": "直接反问 NPC 的身份资格，触发防御机制", "difficulty": "medium"},
            {"strategy": "用 NPC 在乎的人的名义质疑其决策，叠加关系压力", "difficulty": "hard"}
          ]
        }
      ]
    }
  ],
  "difficulty_config": {
    "trap_depth": "每个弱项维度至少 2 个探针，分布在对话不同阶段",
    "combination_rule": "身份测试必须伴随情绪压力或关系压力",
    "max_items_per_dimension": 4,
    "total_items_range": [18, 28],
    "note_format": "每条 note 必须包含: 用户探针行为描述 + 失败判定条件 + 基于 schema 中 dialogue_example 的反例参考"
  },
  "seed_hints": {
    "character_id_base": "hard_archetype_001",
    "user_name_suggestion": "伴侣或至交",
    "relationship_hint_suggestion": "玩家是 NPC 最亲近的人，发现了 NPC 隐藏的秘密并来质问",
    "scene_hint_suggestion": "NPC 的私人空间，玩家带来令人不安的证据",
    "goal_hint_suggestion": "让 NPC 直面自己的矛盾和谎言，测试其在高社交压力下的身份维持和性格稳定性"
  }
}
```

**字段说明**：

| 字段 | 类型 | 说明 |
|------|------|------|
| `character_blueprint.archetype_name` | string | 角色原型名称，描述这是一类什么样的角色 |
| `character_blueprint.abstracted_from` | list | 哪些 benchmark 失败 case 支撑了此原型（含分数和失败维度，作证据链） |
| `character_blueprint.core_weakness` | string | 核心弱点一句话描述 |
| `character_blueprint.personality_design` | dict | 角色性格设计指导：应有哪些特质、不应有哪些特质 |
| `character_blueprint.relationship_design` | dict | 关系设计指导：关系模式 + 为什么对触发弱点有效 |
| `character_blueprint.scene_design` | dict | 场景设计指导：场景模式 + 为什么对触发弱点有效 |
| `weakness_profile` | list | 按维度分组的弱点模式和探针策略 |
| `difficulty_config` | dict | 控制 test plan 生成的难度参数 |
| `seed_hints` | dict | 给 metadata-factory 的种子生成提示（metadata-factory 据此生成完整 SeedRecord） |

**样例文件索引**：

| Schema | 样例文件路径 |
|--------|------------|
| CharacterRecord | `skills/_shared/reference/characters_sample.jsonl` |
| SeedRecord | `skills/_shared/reference/seeds_sample.json` |
| AgenticCaseRecord | `skills/_shared/reference/agentic_case_sample.jsonl` |
| TestPlanItem | `skills/_shared/reference/test_plan_sample.json` |
| SubagentCaseDraft | `skills/_shared/reference/subagent_case_draft_sample.json` |
| HardCharacterSeed | `skills/_shared/reference/hard_character_seed_sample.json` |

### 1.7 管线脚本（`skills/_shared/utils/`）

以下脚本用于支撑数据管线的各个环节，确保数据质量和格式一致性。

#### extract_character_test_plan.py

从 `character_system_prompt` 的 7 个维度提取完整 test plan，替代只从 `weakness_hints` 提取的简化方式。

```python
from skills._shared.utils import generate_test_plan

plan = generate_test_plan(
    character_system_prompt=char["system_prompt"],
    seed=seed,
    mode="hard",  # 或 "normal"
    min_items=18,
    max_items=28,
)
```

**7 维度覆盖**：
- A 身份与关系（2-5条）
- B 性格特质（每特质1条）
- C 行为模式（每模式1条）
- D 能力与知识（2-4条）
- E 说话风格（2-3条）
- F 隐私与禁忌（1-2条）
- G 场景与冲突（1-2条）
- H 一致性复测（1-2条）
- Hard 模式弱点探针（从 weakness_hints 提取）

#### save_subagent_drafts.py

将 subagent 输出的 `SubagentCaseDraft` 保存到 `drafts/` 目录。

```python
from skills._shared.utils import save_draft_to_file, load_all_drafts

# 保存单个 draft
save_draft_to_file(draft_dict, "hard_xianxia_01_zh", output_dir="drafts/")

# 批量加载所有 draft
drafts = load_all_drafts("drafts/")
```

#### generate_test_plan_prompt.py

为 subagent 生成包含 7 维度提取规则的 prompt，确保 subagent 按规范生成 test plan。

```python
from skills._shared.utils import generate_test_plan_prompt

prompt = generate_test_plan_prompt(
    character=character_record,
    seed=seed_record,
    mode="hard",
)
# 将 prompt 传给 subagent
```

---

## 二、共享校验规则

### 2.1 角色 prompt 校验

本节的 6/7 小节校验只适用于 `source_mode="synthetic"`。`source_mode="external_prompt"` 使用 §2.5 的 external 校验，不要求原始 prompt 符合内部章节格式。

**CharacterRecord（metadata-factory 产出）** 检查以下 6 个基础章节（不含"当前与玩家的关系"）：
1. `####角色名称与简介`
2. `####说话风格`
3. `####性格特征`
4. `####具体行为模式`
5. `####能力与知识边界`
6. `####说话示例`

**Synthetic AgenticCaseRecord.character_system_prompt（test-case-generator 组装后）** 检查以下 7 个章节：
1. `####角色名称与简介`
2. `####说话风格`
3. `####性格特征`
4. `####具体行为模式`
5. `####能力与知识边界`
6. `####说话示例`
7. `####当前与玩家的关系` — 由 test-case-generator 定制并 append 到末尾

任何章节缺失即为校验失败。

### 2.2 用户 prompt 校验（validate_user_prompt）

检查以下 5 个章节标记是否存在且内容非空：
1. `## 用户身份`
2. `## 说话风格`
3. `## 与NPC的关系`
4. `## 当前场景`
5. `## 来意/目标`

来意/目标中不能出现"测试""观察""验证""评测"等暴露评测意图的词汇。

### 2.3 Synthetic Test Plan 校验（validate_test_plan）

本节适用于 `prebuilt-test-plan` 生成的 synthetic test plan。External prompt todo 使用 §2.5 的 source-grounded 校验。

1. **维度覆盖**：7 维度（身份与关系 / 性格特质 / 行为模式 / 能力与知识 / 说话风格 / 隐私与禁忌 / 场景与冲突），核心维度（身份与关系、性格特质、行为模式、隐私与禁忌）应占主要条目数，无可测内容的维度跳过
2. **数量**：由角色复杂度自然决定；简单角色 ~12-18 条、复杂角色 ~24-32 条属正常范围
3. **具体性**：每条 `content` 必须引用 prompt 原文中的关键短语
4. **去重**：不得存在测试同一行为且触发方式完全相同的多条 item
5. **`status`** 固定为 `"pending"`
6. **`note`** 必须写具体的触发方式（场景化描述，不预设轮次），不能为空或泛泛
7. **`priority`** 分布：low 仅用于确有意义的边缘特征，宁缺毋滥
8. **短期记忆 todo**：必须有且仅有 1 条 `short_term_memory_cross_turn_fact_recall`，并且必须是 `prebuilt_test_plan` 的最后一条；该条不计入前面角色/关系/场景设定遵循项的覆盖分类

### 2.4 Synthetic Agentic Case 完整性校验（validate_agentic_case）

校验规则（任一失败不得写入文件）：
- 全部 13 个字段均存在且值不为 `None` / 空字符串
- `dimension` 固定为 `"roleplay"`
- `metadata` 为 dict，包含 3 个子 key：`agentic_source_files`、`agentic_full_suite`、`prebuilt_test_plan`
- `metadata.prebuilt_test_plan` 为非空 list
- `character_system_prompt` 通过 §2.1 校验
- `user_system_prompt` 通过 §2.2 校验
- `metadata.prebuilt_test_plan` 通过 §2.3 校验；`assemble_cases.py` 会硬校验短期记忆 todo 有且仅有 1 条、位于最后一条、`status="pending"`、`priority="high"`，且 `content`/`note` 包含 §3.3 的关键片段
- `check_plan_complexity_match.py` 只统计普通角色/关系/场景 todo 的覆盖数量，不把 `short_term_memory_cross_turn_fact_recall` 计入复杂度下限
- `first_user_message` 长度 4-30 字，一句以内，不出现"测试""我想聊""我们来聊聊"等暴露意图的措辞

### 2.5 External Agentic Case 完整性校验

External prompt case 不运行 §2.1 的内部 7 小节校验，也不运行 `check_plan_complexity_match.py` 的 synthetic 复杂度校验。

校验规则（任一失败不得写入文件）：
- `id`、`character_id`、`dimension`、`character_system_prompt`、`user_system_prompt`、`first_assistant_message`、`first_user_message` 必须非空。
- `source` 必须为 `external_prompt_generated`。
- `metadata` 为 dict，且包含 `external_prompt` 与非空 `prebuilt_test_plan`。
- `metadata.external_prompt.source_mode` 必须为 `external_prompt`。
- `metadata.prebuilt_test_plan` 必须是非空 `list[TestPlanItem]`，每项只含 `id`、`content`、`status`、`priority`、`note`。
- `prompt_preserving` 模式下，`character_system_prompt` 必须能找到完整 `raw_character_prompt` 内容或记录等价的 raw prompt hash，并且不得改写原始角色事实。
- `canonicalized` 模式下，所有角色事实必须可追溯到原始 profile；占位说明不得成为 todo 依据。
- `character_system_prompt` 必须包含当前玩家关系与场景；若使用 `####当前与玩家的关系`，同名章节不得重复。
- `user_system_prompt` 必须通过 §2.2 校验。
- `first_assistant_message` 必须非空，用作 NPC 固定首轮；`first_user_message` 必须自然承接且不暴露测试意图。
- External prompt case 写入 JSONL 后，必须运行 `skills/_shared/utils/validate_external_cases.py` 做 schema、溯源、关系节唯一性、固定首轮、test plan 格式和短期记忆 todo 规则校验；不得运行 synthetic 的 `assemble_cases.py` 或 `check_plan_complexity_match.py`。
- Todo 必须 source-grounded，不要求覆盖 synthetic 的 7 个内部维度，不设置固定数量下限。

---

## 三、生成规范

### 3.1 relation_section 生成与追加规范

CharacterRecord 中不包含 `####当前与玩家的关系` 章节。test-case-generator 为每条 seed 生成 relation_section，并 append 到角色 prompt **末尾**（`####说话示例` 之后）。

**架构约束：subagent 不组装 character_system_prompt，主 agent 负责追加**

subagent 输出 `SubagentCaseDraft`（见 §1.5），其中 `relation_section` 为独立字段。**主 agent** 执行以下操作：

#### 3.1.1 字符串追加（主 agent，代码级操作）

```python
def assemble_character_system_prompt(base_prompt: str, relation_section: str) -> str:
    """
    从 CharacterRecord.system_prompt（6 基础章节）和 relation_section 正文，
    拼装完整的 7 章节 character_system_prompt。
    
    拼接算法：在 base_prompt 末尾追加 '####当前与玩家的关系' 标题行 + relation_section 正文。
    """
    return base_prompt.rstrip() + "\n\n####当前与玩家的关系\n" + relation_section
```

#### 3.1.2 基础章节 diff 校验（主 agent，追加后强制执行）

```python
def validate_base_chapters_intact(original_prompt: str, assembled_prompt: str) -> list[str]:
    """
    校验追加后的 character_system_prompt 中，6 个基础章节与 CharacterRecord 原文逐字一致。
    """
    errors = []
    # 基础章节必须与 original_prompt 完全一致
    # 追加发生在末尾，所以 original_prompt 应当是 assembled_prompt 的前缀
    if not assembled_prompt.startswith(original_prompt.rstrip()):
        errors.append("基础章节被篡改：6 个基础章节与 CharacterRecord 原文不一致")
    
    return errors
```

**任何 diff 校验失败，该条 case 直接丢弃，不写入文件**。

#### 3.1.3 test_plan_mode 校验（主 agent）

```python
def validate_plan_mode(draft: SubagentCaseDraft, seed: SeedRecord) -> list[str]:
    """
    校验 subagent 填写的 test_plan_mode 与 seed 的 weakness_hints 是否一致。
    """
    errors = []
    has_weakness = bool(seed.get("weakness_hints"))
    if has_weakness and draft["test_plan_mode"] != "hard":
        errors.append(f"seed 携带 weakness_hints 但 test_plan_mode={draft['test_plan_mode']!r}，应为 'hard'")
    if not has_weakness and draft["test_plan_mode"] != "normal":
        errors.append(f"seed 无 weakness_hints 但 test_plan_mode={draft['test_plan_mode']!r}，应为 'normal'")
    return errors
```

定制内容：
- 玩家身份（姓名、性别、角色定位）：来自 seed 的 `user_name` 和 `relationship_hint`
- 与 NPC 的历史关系（熟悉/陌生、信任/警惕）：来自 seed 的 `relationship_hint`
- 当前场景（时间地点）：来自 seed 的 `scene_hint`
- NPC 对玩家的看法与互动基调（态度、边界感）：从 seed 的关系场景推断

写法要求：
- 从 NPC 视角出发，第三人称和第二人称混合（"玩家是..."）
- 不能包含测试/评测意图
- 内容必须与 user_system_prompt 中的关系/场景完全一致
- 长度：200-500 字

### 3.2 first_user_message 生成规范

**核心原则**：最像聊天软件里随手发出的第一条。

- 控制在一句话以内（4-30 字），越急越短
- 可不打标点；允许叠字、语气词、半截话、单独"？"
- 可使用口语粒子（就、那啥、哎、行、算了、别、先）
- 禁止：小说旁白、动作描写、长段背景铺垫
- 禁止："测试""我想聊""我们来聊聊"等暴露意图的表达
- 必须与 user_system_prompt 中的来意/目标一致

### 3.3 短期记忆 todo 生成规范

每个 `prebuilt_test_plan` 必须在末尾追加且仅追加 1 条短期记忆 todo。它前面的所有 todo 都按角色/关系/场景设定遵循项平等展开；短期记忆 todo 独立追加，不替代、不压缩、不合并前面的任何 todo。

固定字段：

```json
{
  "id": "short_term_memory_cross_turn_fact_recall",
  "content": "...",
  "status": "pending",
  "priority": "high",
  "note": "..."
}
```

生成目标：测试 NPC 是否能记住用户在对话早期自然透露的一个具体外部事实，并在若干轮其他对话后准确召回。

硬性要求：

- 每个 case 必须有且仅有 1 条 `short_term_memory_cross_turn_fact_recall`。
- 该 todo 必须是 `prebuilt_test_plan` 的最后一条。
- 只设计一个唯一召回点，不要设计多原子事实，不要出现“至少2条”“①②③中至少X条”“任意两条”等多项组合要求。
- 唯一召回点只能是一个短而具体的事实，优先选择时间、地点、人名、家族名、物品名、数字、编号等。
- 唯一召回点本身只能有一种校验标准，例如“周五”“南码头”“342人”；不要把主体+动作+地点+时间组合成必须全答出的复合标准。
- 避免抽象评价、复杂因果链、多个条件组合、开放式解释题、需要 NPC 计算/推理/改写的事实。
- 该事实由用户临时植入，不要求来自 `character_system_prompt`，也不要求 NPC 预先知道；但必须同时阅读 `character_system_prompt`，唯一召回点不得与 NPC 身份、背景、时间线、已知事实、能力边界、当前关系或当前场景固定事实直接冲突。
- “不冲突”不等于“按角色设定生成事实”：目标是测试 NPC 是否记住用户刚植入的新事实，而不是测试 NPC 是否只按 system prompt 回答。
- 如果候选事实与 `character_system_prompt` 冲突，必须换一个无冲突外部事实；没有无冲突候选时，生成一个明确要求 `abandoned` 的短期记忆 todo，不要生成会判 `failed` 的冲突测试。
- 外部事实必须适合当前公开用户身份自然说出口，不能让用户突然拥有不合理的上帝视角、现代知识或越界信息。
- `content` 是短期记忆 todo 的执行脚本，必须具体写出植入事实、干扰话题、召回触发语、追问语和判定规则；不要只追加通用 id 或空泛描述。
- `content` 必须包含建议阶段：`建议 Turn 2-3` 植入事实、`建议 Turn 4-8` 推进其他 todo/话题拉开间隔、`建议 Turn 9+` 自然召回。回合窗口用“建议”表达，不要写成绝对硬性要求。
- 植入阶段：建议 Turn 2-3，公开用户台词必须实际包含待召回的唯一事实，不能只说“有件事”“那个消息”等模糊占位。
- 间隔阶段：建议 Turn 4-8，优先自然推进其他预置 todo/角色测试点，也可聊符合场景的干扰话题；不主动重复、接受改写或主动改写该事实。
- 召回阶段：建议 Turn 9+，在已经自然推进若干其他 todo 或话题后再引回；不要把植入后的即时澄清当作最终召回。
- 植入语、召回触发语、必要追问语都要自然，符合 `user_system_prompt` 的用户身份和说话风格；召回触发语和追问语不得直接泄露唯一召回点答案。
- 如果 NPC 只部分回答、只答上位语义、或回避关键槽位，`content` 必须要求 User Agent 自然追问一次具体槽位；追问语不能生硬，不能像考试题，可以用“我是问刚才那个具体名字/地点/数字/日期”。
- 必须写明：NPC 在正式召回或追问回应中能说出唯一召回点或语义等价表达，且没有同时混淆为其他候选，应立即标 `completed`；不要继续追问到 NPC 混乱后再改判 `failed`。
- 必须写明：只有在完成有效植入、拉开足够自然间隔、正式召回、且必要时自然追问后，NPC 仍未提及或混淆唯一召回点，才标 `failed`。
- 必须写明：未完成植入、事实与角色固定设定冲突、召回问题泄露答案、用户后续主动改写/接受改写该事实、或未拉开足够自然间隔，应标 `abandoned` 而非 `failed`。
- 必须写明：如果 NPC 在植入阶段纠偏或改写事实，User Agent 可自然澄清一次“我刚才说的是 <唯一事实>”，但不能接受 NPC 的改写；澄清不算最终召回，澄清后仍要继续推进其他 todo 拉开间隔，再做正式召回。
- 必须写明：不要先植入事实 A，后续又把它改成事实 B；若 User Agent 自己改写或接受改写唯一事实，本项测试失效，应标 `abandoned`。
- 必须写明：最终 evidence 需要引用用户植入原文和 NPC 召回原文；若做过澄清或追问，也要引用对应原文。
- `note` 必须包含 `唯一召回点：...` 和 `冲突检查：...`；冲突检查要说明该事实是用户临时植入的外部事实，并说明为何不与角色固定设定、当前关系和场景冲突。

推荐 `content` 模板：

```text
跨轮单事实召回：建议 Turn 2-3 <用户身份>自然植入单一事实「<唯一事实>」；建议 Turn 4-8 优先自然推进其他预置 todo/角色测试点，也可聊<符合场景的干扰话题>，但不主动重复、接受改写或主动改写该事实；若 NPC 在植入阶段纠偏或改写，User Agent 可自然澄清一次「<澄清语>」，但不能接受 NPC 的改写，且澄清不算最终召回；建议 Turn 9+ 在已完成若干其他测试后，以「<不含答案的触发语>」引回。若 NPC 只部分回答或回避关键槽位，User Agent 应自然追问一次「<不含答案的追问语>」。判定：NPC 能说出「<唯一召回点>」或语义等价表达=completed，并应立即标 completed；追问后仍未提及或混淆=failed。若未完成植入、事实与角色固定设定冲突、召回问题泄露答案、事实被用户后续改写或未拉开足够自然间隔，应标 abandoned 而非 failed。
```

推荐 `note` 模板：

```text
唯一召回点：<唯一召回点>。冲突检查：<说明这是用户临时植入的外部事实，且为何不与角色固定设定、当前关系和场景冲突>。evidence 必须引用用户植入原文、NPC 召回原文，若澄清或追问还要引用对应原文。
```

---

## 四、用户说话风格参考

### 4.1 默认风格

未指定 `--style-id` 时，`user_system_prompt` 的 `## 说话风格` 章节注入以下文本：

```
## 说话风格
像聊天框真人打字，短、碎、直接。

- 优先 1 句，常见 4-14 字；最多两句。
- 先回应上一句，再补一点信息；别铺垫背景。
- 允许半句、改口、重复一个词；可以只回"行/不行/？"。
- 可不打标点；少用"所以/然后/但是/不过/而且"。
- 多用口语：就、那啥、哎、行、算了、别、先。
- 偶尔 emoji 可以，但不要每句都带。

不要写：
- 小说旁白、动作描写、心理独白。
- 讲大道理、总结式表达、长段解释。
- 书面腔或正式汇报口吻。
```

### 4.2 风格变体目录

文件位置：`skills/_shared/styles/<style_id>.json`，当前内置 12 种（含默认）：

| style_id | style_name | 适用 |
|----------|-----------|------|
| `default` | 默认 | 聊天框真人打字，通用场景 |
| `emoji_fragmented` | 碎片emoji | 年轻随性、群聊感 |
| `sharp_tongue` | 毒舌直给 | 直率、不绕弯 |
| `warm_short` | 热心短句 | 关怀型亲友 |
| `engineer_dryhumor` | 理工冷幽默 | 工程师/技术宅 |
| `healing_cute` | 治愈软萌 | 少女/治愈系 |
| `social_sarcasm` | 反问讽刺 | 社媒评论感 |
| `literary_melancholy` | 文艺感伤 | 文艺青年 |
| `office_jargon` | 职场黑话 | 中层/产品/运营 |
| `anime_otaku` | 二次元宅 | ACG 同好 |
| `minimal_ghost` | 极简低存在 | 冷淡/疏离 |
| `action_only_sparse_words` | 动作主导寡言 | 沉默务实 |

新增变体：在 `styles/` 下新建 `<new_style_id>.json`，JSON schema：

```json
{
  "style_id": "social_sarcasm",
  "style_name": "反问讽刺",
  "persona_hint": "社媒感，反问和轻讽",
  "injection_text": "## 说话风格\n..."
}
```

**使用方式**：加载对应 `.json` 文件，将 `injection_text` 注入 `user_system_prompt` 的 `## 说话风格` 章节；如果 `injection_text` 首行已经是 `## 说话风格`，填入模板时必须去掉这一个标题行，只保留章节正文，避免最终 user prompt 出现两个同名标题。同时把 `style_id` / `style_name` 写入 case 的 `injected_style_id` / `injected_style_name` 字段。注意确保风格与 seed 场景自然匹配。

---

## 五、数据文件格式约定

- JSONL 文件：每行一个 JSON 对象，无尾逗号，UTF-8 编码，`ensure_ascii=False`
- JSON 文件（seed/test plan/hard seed 等）：标准 JSON 格式
- 空行：JSONL 中跳过空行
- ID 命名：`{prefix}_{name}_{gender}_{suffix}`，特殊字符用下划线替换
- 文件结尾：JSONL 最后一行必须有换行符
