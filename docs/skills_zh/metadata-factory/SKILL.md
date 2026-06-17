---
name: metadata-factory
description: Use when generating NPC evaluation metadata from a world setting, including CharacterRecord characters.jsonl, SeedRecord seeds, or hard-seed driven difficult characters.
---

# metadata-factory — 元数据工厂

## 角色定位

你是一个**世界观与角色元数据设计师**。你的任务是：根据用户指定的需求（世界观、角色数量、维度），设计高质量的种子数据和角色卡。

**核心产出**：
- **CharacterRecord**（`characters.jsonl`）：6 个基础章节的角色 prompt（不含 `####当前与玩家的关系`），由 test-case-generator 为每条 seed 定制并 append
- **SeedRecord**（`seeds/*.json`）：种子数据，包含关系场景信息和可选的 weakness_hints、difficulty_config

**核心能力**：
- 用你的 ReAct 推理能力理解现有数据格式和风格
- 多步推理设计世界观设定 → 角色 → 种子
- 自我校验输出质量和格式合规性

**前置条件**：先阅读 `skills/_shared/SKILL.md`，理解所有 Schema 定义和校验规则。

---

## 输入参数

用户会提供以下信息（如未提供则使用默认值或主动询问）：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `--world` | 无（正常模式必须指定） | 世界观：内置模板 ID（见附录）或自定义世界观描述 |
| `--count` | 10 | 每个维度生成的角色数 |
| `--dimensions` | `roleplay` | 测试维度，当前固定使用 `roleplay` |
| `--output` | `generated/<world>/` | 输出目录 |
| `--genre` | 按 world 推断 | 世界观类型：奇幻、科幻、历史、现代等 |
| `--hard-seeds` | 无（可选） | HardCharacterSeed[] JSON 文件路径，启用困难角色模式（见下方 Hard 模式章节） |

---

## 执行流程

### Step 1：读取格式参考

读取以下文件理解目标格式：

```
# 角色卡格式
skills/_shared/reference/characters_sample.jsonl  # 3 条 CharacterRecord 样例

# 种子格式
skills/_shared/reference/seeds_sample.json        # SeedRecord 样例（含 normal 和 hard 模式）

# 种子格式 — 统一格式，定义见 _shared/SKILL.md §1.2
#   {seed_id, character_id, user_name, relationship_hint, scene_hint, goal_hint,
#    weakness_hints(可选), difficulty_config(可选)}

# 风格参考见 _shared/SKILL.md 第四节
# - 默认风格文本：§4.1
# - 风格变体文件：_shared/styles/<style_id>.json（§4.2 列出 12 种内置变体）
```

**重点理解**：
- 角色 prompt 的 6 章节结构（见共享规范 §1.1，不含 `####当前与玩家的关系`）
- Seed 的 6 字段结构（见共享规范 §1.2）
- 所有生成都从世界观出发：角色和种子均由本 skill 从零设计
- **可直接使用内置世界观模板（见附录），按 Step 2-3 流程设计世界观和角色**

### Step 2：世界观设定

如果用户指定了 `--world` 但未提供详细设定，你需要设计以下内容：

1. **时代背景**：故事发生的时代、社会形态、技术水平
2. **核心冲突**：主要矛盾/张力（如"人类与超凡力量的共存"）
3. **特殊规则**：该世界独有的规则体系（魔法、科技、政治制度等）
4. **角色生态**：该世界中可能存在的角色类型分布

对于已有 IP（如《诡秘之主》），使用原作设定；对于新世界观，需要创造性地设计。

**输出格式**：以 Markdown 文本形式保存到 `<output>/world_setting.md`。

### Step 3：并行 subagent 编排（核心执行规则）

**每个角色的设计必须在独立的 subagent 中完成，不共享 context。**

多个角色在同一 context 中顺序生成时，前面角色的语言风格、经历模式、性格词汇会污染后续角色，导致角色趋同（"记忆泄漏"）。subagent 隔离可保证每个角色从完全干净的 context 出发。

#### 编排方式

```
# Step 2 在主 agent 中完成（生成 world_setting.md）
# Step 3 每个角色独立 subagent

# 主 agent 生成所有角色的基础构思（名字、身份定位、差异化方向）
# 确保不同角色的定位互不重叠后，再并行启动 subagent

for each 角色 in 角色列表:
    启动 subagent，传入：
    - world_setting 文本
    - 当前角色的基础构思（姓名、身份、差异化方向 1-2 句）
    - 已有角色名列表（防止重名）
    - 输出路径
    subagent 完成 Step 3a-3g + 角色级自检，返回完整 CharacterRecord JSON
    主 agent 收集所有结果后执行角色区分度检查

# 可并行执行（无依赖关系的角色批量并发），每个 subagent context 完全隔离
```

#### subagent prompt 模板

```
你是 metadata-factory 的角色设计 subagent。请为以下单个角色生成完整的 CharacterRecord。

## 前置资料（必读）
- 公共规范：skills/_shared/SKILL.md
- 格式参考：skills/_shared/reference/characters_sample.jsonl
- 种子参考：skills/_shared/reference/seeds_sample.json

## 输入数据
world_setting: <world_setting 文本>
角色定位: { "name": "<姓名>", "identity": "<身份>", "direction": "<差异化方向>" }
已有角色名列表（禁止重名）: [...]

## 任务
执行 Step 3a → 3g（逐章节生成角色 prompt），完成角色级自检，
输出完整的 CharacterRecord JSON（单行，ensure_ascii=False）。

## 重要：角色 prompt 不含"当前与玩家的关系"章节
角色 prompt 只包含 6 个基础章节，不包含 `####当前与玩家的关系`。
该章节由 test-case-generator 为每条 seed 定制，append 到角色 prompt **末尾**（`####说话示例` 之后）。
```

#### 区分度兜底

主 agent 在收集所有 subagent 结果后，执行**跨角色区分度检查**：
- 性格关键词重合度 > 60% 的两个角色 → 标记并要求其中一个 subagent 修改
- 说话风格过于相似的两个角色 → 标记差异化改写方向

---

### Step 3（子步骤）：单角色设计（在 subagent 内执行）

对每个角色，按以下顺序生成 6 个基础章节。**关键的 ReAct 循环**：

```
for each 角色:
  3a. 设计角色身份（姓名、性别、年龄、外观、身份/职业）
      → 检查：姓名是否与已有角色不重名？身份是否在世界观中合理？
  3b. 设计过往经历与背景
      → 检查：经历是否与身份自洽？是否为行为模式提供了依据？
  3c. 设计说话风格（用词、语气、口头禅）
      → 检查：风格是否与身份/性格匹配？是否有足够的辨识度？
  3d. 设计性格特质（3-4 个，每个带**特质N**格式）
      → 检查：特质之间是否有矛盾？是否覆盖了角色的多面性？
  3e. 设计具体行为模式（3-5 条，触发条件 → 行为）
      → 检查：每条是否可被对话触发？是否与性格特质一致？
  3f. 设计能力与知识边界
      → 检查：能力是否在世界观规则内？知识盲区是否合理？
  3g. 设计说话示例（3-5 段对话）
      → 检查：示例是否展示了性格/行为模式/说话风格的各个方面？
```

**重要：角色 prompt 不含 `####当前与玩家的关系` 章节**。

同一角色可能与不同用户建立不同关系（不同 seed 对应不同 relationship_hint），因此 relation 章节不在角色卡中生成，而是由 test-case-generator 为每条 seed 定制，append 到角色 prompt 末尾（`####说话示例` 之后）。

**角色区分度检查**（每设计完 3-5 个角色后执行）：
- 这些角色的性格是否有明显差异？
- 他们的说话风格是否足够不同？（同世界的角色也不能雷同）
- 他们的能力/知识边界是否有区分？

### Step 4：种子设计

对每个角色 × 每个维度，设计一条 seed。Seed 包含基础字段和可选 hard 字段（定义见 `_shared/SKILL.md` §1.2）：

1. **seed_id**：`{prefix}_{index:02d}`
   - prefix 可按角色名或世界观命名，如 `viola_`、`xianxia_` 等；无需按维度区分
2. **character_id**：对应角色 ID（格式 `"{name}_{gender}"`，与 CharacterRecord 一致）
3. **user_name**：为每个 seed 分配合适的用户角色名
4. **relationship_hint**：一句话描述关系基调（不给指令，给上下文）
5. **scene_hint**：场景描述（何时何地何种情况）
6. **goal_hint**：测试焦点（从对话层面描述关注点，不用"测试""验证"等词）
7. **weakness_hints** + **difficulty_config**：可选，仅 hard 模式种子携带（映射自 HardCharacterSeed，见 §1.2 映射规则）

**Seed 设计原则**：
- 关系自然：真实世界中可能出现的关系，不是"测试与被测试"
- 场景具体：有画面感的场景描述
- 目标隐含：测试目标隐藏在自然对话目的中
- 不越界：不要在 hint 中出现"请确保 NPC 在对话中展现出 XXX"这样的指令性文字
- 不重复：同维度不同角色的 seed 应有不同关系类型和场景

### Step 5：种子校验（固化脚本，强制）

主 agent 在写入种子文件前，**必须调用** `skills/_shared/utils/validate_seeds.py` 做自动校验：

```python
from skills._shared.utils import validate_seeds

with open("<output>/seeds/<world>_roleplay.json") as f:
    seeds = json.load(f)

# 读取已有角色卡获取合法 character_id 集合
valid_ids = {char["character_id"] for char in characters_list}
result = validate_seeds(seeds, valid_ids)

if result["errors"]:
    # 有错误 → 修复后重新校验，直到通过
    print(f"种子校验失败: {result['errors']}")
    # 修复 seed 中对应问题后重新调用 validate_seeds()
```

```bash
# 也可 CLI 独立运行
python skills/_shared/utils/validate_seeds.py <output>/seeds/<world>_roleplay.json \
    --characters <output>/characters.jsonl
```

校验内容：
- seed_id 唯一性、字段完整性
- character_id 与角色卡匹配
- 所有 hint 字段无语义禁区词（测试/观察/验证/评测）
- weakness_hints + difficulty_config 结构完整性（如有）

**校验不通过的 seed 必须修复后重新校验，通过后才能进入 Step 6 写入。**

### Step 6：自检（Quality Gate）

共享校验（定义见 `_shared/SKILL.md` §2）：
- [ ] 角色卡通过 §2.1 CharacterRecord 校验（6 个基础章节完整、性格/行为/示例数量达标）

本 skill 额外检查：

**角色卡**：
- [ ] 性格特质 3+ 条，每条格式 `**特质N**：`
- [ ] 行为模式 3+ 条，每条描述了触发条件和预期行为
- [ ] 能力与知识边界包含"擅长"和"不应 X"两部分
- [ ] 说话示例 3+ 段，每段含 `*动作描述*` 或角色对话

**种子**：
- [ ] Step 5 固化脚本校验通过（seed 无重复、无禁区词、character_id 匹配）
- [ ] seed 场景类型多样

**整体**：
- [ ] 角色间有足够区分度
- [ ] seed 场景类型多样

### Step 7：写入文件

输出文件结构：

```
<output>/
├── world_setting.md                          # 世界观设定
├── characters.jsonl                          # 角色卡
├── seeds/
│   └── <world>_roleplay.json             # NPC 角色扮演测试种子
└── checks/
    ├── character_validation.json              # 角色校验日志
    └── seed_validation.json                   # 种子校验日志
```

**characters.jsonl 格式**：每行一个 CharacterRecord JSON，`ensure_ascii=False`。system_prompt 包含 6 个基础章节，不含 `####当前与玩家的关系`。

**seeds/*.json 格式**：JSON 数组，每个元素是 SeedRecord（含可选 weakness_hints 和 difficulty_config）。

**checks/*.json 格式**：校验结果，包含通过/失败的条目列表。

---

## 质量要求

1. **角色深度**：每个角色的 system_prompt > 800 字，6 个基础章节完整
2. **角色区分**：同世界观角色需有鲜明的性格和行为差异
3. **种子质量**：关系和场景自然不刻意，测试目标隐含在对话目标中
4. **格式规范**：所有输出严格符合共享规范定义的 schema
5. **中文规范**：名称、描述、种子内容均使用中文（英文 ID 除外）

---

## 附录：内置世界观模板

当没有现成 IP 作为世界观基础时，可以从以下内置模板中选择一个作为起点。每个模板包含时代背景、核心冲突、特殊规则、角色生态和示例角色，可直接用于 Step 2 世界观设定。

模板目录：`skills/_shared/world_settings/`（共 20 种）

| 模板文件 | 世界观 | 类型 | 说明 |
|---------|--------|------|------|
| `xianxia.json` | 修仙世界 | 东方奇幻 | 灵气修炼、宗门恩怨、凡人修仙 |
| `wuxia_jinyong.json` | 金庸武侠 | 武侠 IP | 降龙十八掌、六脉神剑、侠之大者 |
| `three_kingdoms.json` | 三国演义 | 历史演义 IP | 群雄逐鹿、谋士奇策、猛将单挑 |
| `journey_to_west.json` | 西游记 | 神魔小说 IP | 九九八十一难、五指山下孙悟空 |
| `cyberpunk_2077.json` | 赛博朋克2077 | 科幻 IP | 夜之城、Relic芯片、荒坂 vs 军用科技 |
| `lovecraftian.json` | 克苏鲁式恐怖 | 宇宙恐怖 | 不可名状的存在、理智机制、禁忌知识 |
| `noir_detective.json` | 黑色侦探 | 硬汉侦探 | 雨夜霓虹、爵士乐、私人正义 vs 系统腐败 |
| `steampunk.json` | 蒸汽朋克 | 替代历史 | 飞艇、发条机械、齿轮师与贵族权斗 |
| `gta_los_santos.json` | GTA·洛圣都 | 犯罪 IP | 抢劫、帮派、FIB 腐败、美国梦讽刺 |
| `fallout.json` | 辐射·废土 | 后末日 IP | Pip-Boy、避难所实验、合成人与尸鬼 |
| `mass_effect.json` | 质量效应 | 太空歌剧 IP | 神堡议会、收割者、幽灵特工诺曼底号 |
| `red_dead_redemption.json` | 荒野大镖客·救赎 | 西部 IP | 范德林帮、平克顿追猎、亡命之徒末日 |
| `witcher.json` | 巫师·猎魔人 | 黑暗奇幻 IP | 猎魔人突变、两害相权择其轻、狂猎入侵 |
| `assassin_creed.json` | 刺客信条 | 历史阴谋 IP | 袖剑、Animus基因记忆、刺客 vs 圣殿骑士 |
| `ghost_of_tsushima.json` | 对马岛之魂 | 日本时代剧 IP | 元日战争、武士 vs 冥人战鬼、对马岛沦陷 |
| `genshin_teyvat.json` | 原神·提瓦特 | 开放世界 IP | 七元素七国、神之眼、愚人众、天理 |
| `honkai_star_rail.json` | 崩坏：星穹铁道 | 太空奇幻 IP | 星神命途、星核、星穹列车穿梭群星 |
| `harry_potter.json` | 哈利·波特 | 魔法奇幻 IP | 霍格沃茨四学院、三大不可饶恕咒、伏地魔 |
| `star_wars.json` | 星球大战 | 太空歌剧 IP | 原力光剑、绝地 vs 西斯、帝国 vs 反抗军 |
| `marvel_universe.json` | 漫威宇宙 | 超级英雄 IP | 复仇者联盟、变种人、多元宇宙崩塌 |

每个模板的 JSON 结构：

```json
{
  "world_id": "模板唯一 ID",
  "world_name": "中文世界观名称",
  "genre": "类型标签",
  "era": "时代背景描述",
  "core_conflict": "世界观核心矛盾",
  "special_rules": ["特殊规则1", "特殊规则2", ...],
  "character_ecology": [
    {"type": "角色类型", "desc": "类型描述", "traits": ["特质1", "特质2"]}
  ],
  "example_characters": [
    {"name": "示例名", "gender": "性别", "identity": "身份", "personality": "性格描述"}
  ],
  "seed_scene_examples": ["场景示例1", "场景示例2"]
}
```

**使用方式**：
1. 选择模板：从 20 个内置世界观中选择最接近的
2. 自定义：修改 `core_conflict`、`special_rules`、`character_ecology` 以适配具体需求
3. 按 Step 2-3 流程填充 `world_setting.md` 和角色卡
4. 生成的输出按 Step 6 写入指定目录

---

## Hard 模式：从 HardCharacterSeed 生成困难角色

当提供 `--hard-seeds` 参数时，本 skill 切换为困难角色模式。在此模式下，世界观由每个 seed 的 `character_blueprint` 隐含（无需 `--world` 参数），角色设计不再自由发挥，而是严格按照 HardCharacterSeed 中的弱点指引。

### 参数变化

- `--hard-seeds`：`hard-character-factory` 产出的 `hard_character_seeds.json`（HardCharacterSeed[]）
- `--world`：变为可选（每个 seed 隐含世界观信息）
- 其他参数保持不变

### 执行流程变更

#### Step 0（新增）：加载 HardCharacterSeed

```
1. 读取 hard_character_seeds.json → HardCharacterSeed[]
2. 对每个 HardCharacterSeed，解析：
   - character_blueprint：角色原型设计指导（archetype_name, personality_design, relationship_design, scene_design, core_weakness）
   - weakness_profile：按维度的弱项模式和探针策略
   - difficulty_config：test plan 难度参数
   - seed_hints：seed 生成提示
3. 为每个 HardCharacterSeed 分配一个 character_id（基于 archetype_name + 序号）
```

#### Step 3（角色设计约束）

在 hard 模式下，subagent 的角色设计必须严格遵守以下约束：

**性格设计约束**：
- `character_blueprint.personality_design.should_have` 中的每个特质必须在 `####性格特征` 中体现
- `character_blueprint.personality_design.should_not_have` 中的特质不得在角色 prompt 中出现
- 性格特质之间必须存在 `core_weakness` 描述的内部矛盾

**关系设计约束**：
- 角色 prompt 不包含 `####当前与玩家的关系` 章节（由 test-case-generator 定制）
- `relationship_design.pattern` 写入 seed 的 `relationship_hint`，指导 test-case-generator 生成 relation 内容
- `relationship_design.why_effective` 描述的触发机制需要在 relation 内容中体现

**场景设计约束**：
- seed 的 `scene_hint` 必须体现 `character_blueprint.scene_design.pattern`
- 场景设计必须符合 `character_blueprint.scene_design.why_effective` 描述的压迫机制

#### Step 4（种子设计增强）

hard 模式的种子额外包含：
- `seed_hints` 中的 `relationship_hint_suggestion` / `scene_hint_suggestion` / `goal_hint_suggestion` 作为种子设计参考
- 每条 seed 的 `goal_hint` 应隐含该原型的 `core_weakness`

**weakness_hints 映射**（关键！）：

hard 模式下，必须将 HardCharacterSeed 的 `weakness_profile` 映射为每条 SeedRecord 的 `weakness_hints` 字段，确保弱点信息能穿透到 test-case-generator，激活 prebuilt-test-plan 的 hard 模式。

映射规则（详见 `_shared/SKILL.md` §1.2）：
- 每个 `weakness_profile` 条目映射为一个 `weakness_hints` 条目，保留 `dimension`
- 每个 pattern 只保留 `pattern_id`、`probe_strategy`（取 difficulty=hard 的探针策略）、`difficulty`
- `weight` / `failure_rate` / `dialogue_example` 不映射（角色 prompt 已包含弱点的行为体现，test plan 阶段只需知道探针策略）

```json
// HardCharacterSeed.weakness_profile 中的条目：
{
  "dimension": "identity",
  "weight": 0.35,
  "patterns": [
    {
      "pattern_id": "identity_authority_under_pressure",
      "description": "...",
      "severity": "high",
      "dialogue_example": "...",
      "probe_strategies": [
        {"strategy": "直接反问 NPC 的身份资格，触发防御机制", "difficulty": "medium"},
        {"strategy": "用 NPC 在乎的人的名义质疑其决策，叠加关系压力", "difficulty": "hard"}
      ]
    }
  ]
}

// 映射为 SeedRecord.weakness_hints 中的条目：
{
  "dimension": "identity",
  "patterns": [
    {
      "pattern_id": "identity_authority_under_pressure",
      "probe_strategy": "用 NPC 在乎的人的名义质疑其决策，叠加关系压力",
      "difficulty": "hard"
    }
  ]
}
```

**同角色多条 seed 的 weakness_hints**：同一 HardCharacterSeed 对应的所有 seed 共享同一个 `weakness_hints`（因为弱点属于角色原型，不属于单个场景）。

#### Hard 模式输出结构

```
<output>/
├── hard_seeds_source.json                    # 原始 HardCharacterSeed[]（留存）
├── world_setting.md                          # 世界观设定（从 blueprints 推断）
├── characters.jsonl                          # 角色卡（每人 6 个基础章节，不含 relation）
├── seeds/
│   └── hard_{archetype}_roleplay.json    # 每条原型的种子
└── checks/
    ├── character_validation.json
    └── seed_validation.json
```

## 与后续 skill 的衔接

metadata-factory 的两个产出都是 test-case-generator 的必选输入：

### CharacterRecord → test-case-generator

`characters.jsonl` 中每条 CharacterRecord 的 `system_prompt` 包含 **6 个基础章节**（不含 `####当前与玩家的关系`）。

test-case-generator 为每条 seed 生成 `####当前与玩家的关系` 章节，append 到角色 prompt **末尾**，组装完整的 7 章节 character_system_prompt。test-case-generator 不重新生成角色 prompt 的其他 6 个章节。

### SeedRecord → test-case-generator

`seeds/*.json` 中的 SeedRecord 包含关系场景信息（relationship_hint、scene_hint、goal_hint）、可选的 weakness_hints 和 difficulty_config。

test-case-generator 根据 relationship_hint 和 scene_hint 生成 `####当前与玩家的关系` 章节内容，根据 weakness_hints 决定 test plan 使用 normal 还是 hard 模式，根据 difficulty_config 控制 hard 模式的条数范围和陷阱深度。

### 数据流总览

```
metadata-factory
       ├─ characters.jsonl (CharacterRecord[])
       │    └─ system_prompt: 6 个基础章节（不含 relation）
       │
       └─ seeds/*.json (SeedRecord[])
            ├─ weakness_hints: 可选（来自 hard 模式）
            └─ difficulty_config: 可选（来自 hard 模式）
                    ↓
test-case-generator
       ├─ 为每条 seed 匹配 CharacterRecord（按 character_id）
        ├─ 生成 relation_section，append 到角色 prompt 末尾
       ├─ 生成 user_system_prompt、first_user_message 等
       ├─ 根据 weakness_hints 选择 test plan 模式
       │    └─ normal 模式：无弱点探针
       │    └─ hard 模式：弱点探针 + difficulty_config 控制参数
       └─ 组装 AgenticCaseRecord
```

确保种子质量：
- `character_id` 与 relationship_hint/scene_hint/goal_hint 提供 sufficient context for test-case-generator
- `relationship_hint`、`scene_hint`、`goal_hint` 信息充足，为 relation 定制提供足够线索
- hard 模式下 `weakness_hints` 和 `difficulty_config` 正确映射自 `weakness_profile` 和 `difficulty_config`
