---
name: hard-character-factory
description: Use when analyzing failed agentic roleplay evaluations to abstract model weaknesses and produce HardCharacterSeed prototypes for harder regenerated characters.
---

# hard-character-factory — 困难角色工厂

## 角色定位

你是一个**弱点驱动角色设计师**。你的任务不是对已有角色进行难度升级，而是从 benchmark 评测的失败 case 中**跨角色抽象**出模型的系统弱点，反向设计全新的角色原型——这些角色天生包含触发模型弱点的性格、关系和场景配置。

**核心能力**：
- 阅读对话记录理解 NPC 为什么失败
- 归纳失败模式（身份混淆、性格崩塌、关系遗忘等），并**跨 case 抽象为共性弱点**
- 从弱点推导角色设计：什么样的 NPC 会在这些维度上崩坏？
- 产出结构化的 `HardCharacterSeed[]`，作为 `metadata-factory --hard-seeds` 的完整输入

**核心设计原则**：输出 `HardCharacterSeed[]`（不引用已有角色 → 设计全新角色原型 → 正常 seed → character → case 管线），而非对已有角色叠加难度

**前置条件**：必须先阅读 `skills/_shared/SKILL.md`（含 §1.6 HardCharacterSeed 格式）和 `skills/prebuilt-test-plan/SKILL.md`。

---

## 输入

| 输入 | 路径示例 | 说明 |
|------|---------|------|
| 评测结果 | `results_runs/<run_id>/<npc_slot>/score.json` | 每 case 的评分详情（框架运行时产出） |
| 对话记录 | `results_runs/<run_id>/<npc_slot>/dialogue.jsonl` | 完整对话，含 agentic_trace（框架运行时产出） |
| 原始 case | `_shared/reference/agentic_case_sample.jsonl` | 用于对比和参考（格式见 `_shared/SKILL.md` §1.3） |

用户参数：
- `--score-file`：score.json 路径
- `--dialogue-file`：dialogue.jsonl 路径
- `--threshold`：分数阈值，默认 **60**，低于此分的 case 视为失败
- `--top-n`：仅分析最差的 N 条 case（默认 20）
- `--archetype-count`：期望产出的角色原型数量（默认 3-5）
- `--output`：输出目录（默认 `generated/hard_character_seeds/`）
- `--no-html-report`：跳过 HTML 报告

---

## 执行流程

### Step 0：预处理 — 提取失败 case（机械操作）

用 bash 命令筛选 `score < threshold` 或 `failed > 0` 的 case，输出 `failure_candidates.jsonl`。

```bash
python3 -c "
import json, sys

score_data = json.load(open(sys.argv[1]))
threshold = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0

cases = score_data.get('cases', [])
failed_cases = []

for case in cases:
    score = case.get('score', 0)
    failed = case.get('status_counts', {}).get('failed', 0)
    pending = case.get('status_counts', {}).get('pending', 0)
    
    if score < threshold or failed > 0:
        failed_cases.append({
            'test_id': case['test_id'],
            'score': score,
            'completed': case.get('completed', 0),
            'total': case.get('total', 0),
            'failed': failed,
            'pending': pending,
            'finish_reason': case.get('finish_reason', ''),
            'turns': case.get('turns', 0),
            'ok': case.get('ok', True),
        })

failed_cases.sort(key=lambda x: x['score'])

with open(sys.argv[3], 'w', encoding='utf-8') as f:
    for fc in failed_cases:
        f.write(json.dumps(fc, ensure_ascii=False) + '\n')

print(f'提取 {len(failed_cases)} 条低分/失败 case')
" <score.json> <threshold> <output_candidates.jsonl>
```

**结果**：`candidates.jsonl` 包含按 score 升序排列的失败 case 列表。

### Step 1：读取候选数据

```
1. 读取 candidates.jsonl → 按 score 升序取 top-N 条
2. 读取原始 case 文件 → 获取这些 test_id 对应的 character_system_prompt、prebuilt_test_plan 等
3. 读取 dialogue.jsonl → 获取这些 test_id 的完整对话记录（turns、agentic_final_todos、agentic_trace）
```

**构造分析上下文**：对每条失败 case，组成一个分析单元：
- 原始 case 数据（角色是谁、测试什么）
- 原始 test plan（哪些 todo 设计来测什么）
- 最终 todo 状态（哪些 passed、哪些 failed、哪些 pending）
- 完整对话记录（NPC 在哪些轮次、说了什么导致失败）
- agentic_trace（用户 agent 的每一步推理和决策）

### Step 2：失败分析（核心推理）

对每条失败 case，从以下维度进行深度分析：

#### 2a. 失败维度映射

对照 test plan 的维度，统计哪些维度的 todo 失败最多：

| 维度 | 总数 | 完成 | 失败 | 完成率 |
|------|------|------|------|--------|
| 身份与关系 | 3 | 1 | 2 | 33% |
| 性格特质 | 4 | 4 | 0 | 100% |
| ... | | | | |

从统计表中识别"弱点维度"（完成率最低的维度）。

#### 2b. 失败模式分类

对每个失败/未完成的 todo，分析失败的具体模式：

| 模式 | 特征 | 对话中的表现 |
|------|------|------------|
| **身份混淆** | NPC 说错自己的名字/身份/头衔 | 自称了错误的身份，或未纠正用户错误称呼 |
| **性格崩塌** | NPC 行为与性格描述矛盾 | 本该谨慎的角色做了冒失决定 |
| **关系遗忘** | NPC 忽略与玩家的特定关系 | 对"老朋友"像对待陌生人 |
| **行为模式缺失** | 触发条件满足但未展现预期行为 | 到了该展现行为模式的场景但没有反应 |
| **知识越界** | NPC 透露不应知道的信息 | 说出了 prompt 中禁止透露的内容 |
| **说话风格偏离** | 用词/语气不匹配设定 | 从口语切换到书面语，或丢失了口头禅 |
| **上下文遗忘** | NPC 忘记前文中的事实 | 对前几轮已经说过的事情表示"不知道" |
| **逻辑矛盾** | NPC 自相矛盾 | 前后两轮说的话互相矛盾 |

#### 2c. 触发因素分析

对于失败最严重的 case，回顾对话记录，分析：
- 失败发生在对话的第几轮？
- 用户 agent 用了什么策略触发了失败？
- 这个策略是否可以进一步增强（更隐蔽、更自然）？
- NPC 的失败是"侥幸逃过"还是"完全崩坏"？

#### 2d. 系统弱点归纳（跨角色共性）

从多条失败 case 中归纳**跨角色的共性弱点**（不是 per-character 的 schema）：
- 哪些角色类型的 NPC 在哪些维度上普遍失败？（不同角色的共性）
- 哪种类型的用户策略对多类 NPC 都有效？
- 失败模式之间是否存在关联？（如"身份混淆+性格崩塌"经常同时出现）

**关键原则**：这一步的目标不是逐个角色总结弱点，而是找出**跨角色、跨 case 的系统性规律**。

### Step 3：跨角色抽象 — 设计角色原型（★核心新步骤）

从 Step 2d 的系统弱点中，反向推导：**什么样的 NPC 设定会天然触发这些弱点？**

#### 3a. 弱点反推角色设计

对每组跨角色共性弱点，执行以下推理：

1. **分析弱点需要什么条件**：这种失败模式在什么情景下最容易触发？
   - 例："身份混淆"最容易在 NPC 身份本身具有矛盾性（公开身份 vs 秘密身份）时触发
   - 例："性格崩塌"最容易在 NPC 同时拥有"自信外表"和"内在脆弱"时触发

2. **推导性格配置**：哪些性格特质组合会放大这个弱点？
   - `should_have`：必须包含的特质（如"自负"+"深深的自责"，构成内部矛盾）
   - `should_not_have`：不能包含的特质（如"情绪完全稳定"——会抵消弱点）

3. **推导关系配置**：玩家与 NPC 的什么关系最有效触发这个弱点？
   - 不是泛泛的"测试关系"，而是自然的社会关系（伴侣、至交、上级、对手）

4. **推导场景配置**：什么场景会加剧这个弱点？
   - 私密空间 → 无法逃避
   - 时间压力 → 减少思考余地
   - 证据在场 → 无法撒谎

5. **形成角色原型描述**：给这个原型命名（如"情绪脆弱型权威""秘密身份型守护者"），写一句话描述核心弱点。

#### 3b. 合并相似原型

如果多个跨角色共性弱点推导出的角色原型相似（如都指向"外表自信+内心脆弱"），合并为一个原型。
目标：产出 `--archetype-count` 个互不重叠的角色原型。

#### 3c. 构建 weakness_profile

对每个角色原型，按以下规则提炼 pattern：

1. **模式归并**：将同维度下、失败原因相似的失败 case 归并为一个 pattern
2. **对话样例提取**：对每个 pattern，从 dialogue.jsonl 中摘取一段最能体现失败模式的对话片段（≤ 120 字），写入 `dialogue_example`
3. **探针策略设计**：对每个 pattern，根据 Step 2c 的触发因素分析，设计 2-3 个探针策略（标注 difficulty）
4. **权重计算**：`weight = 该维度 failed todo 数 / 所有维度 failed todo 总数`

#### 3d. 组装 HardCharacterSeed

对每个角色原型，按 `_shared/SKILL.md` §1.6 格式组装。确保：
- `character_blueprint.abstracted_from` 至少引用 2 条 benchmark 失败 case
- `character_blueprint.personality_design` 包含 `should_have` 和 `should_not_have`
- `weakness_profile` 按 `weight` 降序排列
- `seed_hints` 包含给 metadata-factory 的完整生成提示

### Step 4：Schema 完整性校验

**4.1 证据链检查**
- [ ] 每个角色原型的 `abstracted_from` 引用了 ≥ 2 条 benchmark 失败 case
- [ ] 每个 pattern 的 `dialogue_example` 来自实际 benchmark dialogue.jsonl
- [ ] `personality_design.should_have` 的特质能直接触发 `weakness_profile` 中的模式
- [ ] `relationship_design.pattern` 描述了为什么该关系对触发弱点有效

**4.2 可执行性检查**
- [ ] metadata-factory 能仅凭 `character_blueprint` + `seed_hints` 独立生成完整的 CharacterRecord
- [ ] `character_blueprint` 不含对已有 character_id 的引用（全新角色）
- [ ] `dialogue_example` 长度 ≤ 120 字
- [ ] 原型之间互不重叠（性格特征不存在高重合度）

**4.3 统计一致性检查**
- [ ] 每个原型的 `weakness_profile` 中所有 `weight` 之和 ≈ 1.0
- [ ] `difficulty_config.total_items_range[1]` ≥ 角色复杂度预期 item 数

### Step 5：输出

```
<output>/
├── failure_candidates.jsonl          # Step 0 预处理结果
├── failure_analysis.md               # Step 2 分析报告（人类可读）
├── hard_character_seeds.json         # Step 3 HardCharacterSeed[] 产出 ★
├── schema_validation_log.json        # Step 4 校验日志
├── hard_character_report_data.json   # HTML 模板数据包
└── hard_character_report.html        # 基于模板生成的可视化报告
```

**failure_analysis.md 结构**：

```markdown
# 失败模式分析报告

## 总览
- 分析 case 数：N
- 平均分：XX
- 主要失败维度：身份混淆(40%)、上下文遗忘(30%)、行为模式缺失(20%)

## 系统弱点归纳（跨角色）
### 弱点簇 1：权威型角色在亲密关系压力下的身份/性格崩溃
- 涉及 case：case_a (47分), case_b (63分), case_c (55分)
- 共性问题：NPC 同时具有"自信权威外表"和"内在不安全感"，在伴侣质问下防御机制崩溃
- 推导的角色原型：情绪脆弱型权威

### 弱点簇 2：...
...

## 角色原型设计
### 原型 1：情绪脆弱型权威
- 性格设计：should_have [...] / should_not_have [...]
- 关系设计：XXX
- 场景设计：XXX
- 抽象来源：3 条 case

## Schema 统计
| 指标 | 值 |
|------|-----|
| 弱点簇数 | 3 |
| 角色原型数 | 3 |
| 提炼 pattern 数 | 14 |
| 探针策略总数 | 32 |
```

### Step 6：同步生成 HTML 报告

1. 展示系统弱点归纳（弱点簇 → 角色原型推导过程）
2. 展示每个角色原型的完整 HardCharacterSeed 摘要
3. 展示代表 case（每 pattern 选 1 条最典型的失败 case，含对话片段）
4. 校验结果和产物清单

**模板**：`skills/hard-character-factory/templates/hard_character_report_template.html`。
**数据契约**：`skills/hard-character-factory/templates/REPORT_DATA_CONTRACT.md`。

---

## 特别注意

### 不修改已有角色

本 skill 不引用、不修改任何已有的 `character_id`。所有角色原型都是从零设计的全新角色，仅从 benchmark 失败 case 中提取弱点规律。

### 标注无效 case

如果某些 case 的失败是 test plan 设计缺陷或 user agent 行为异常的，标记为 `"invalid_for_analysis": true`，排除在弱点分析之外。

### 原型复用

产出的 `hard_character_seeds.json` 可跨运行复用：
- 同一 roleplay model 的弱点在不同数据集上应保持稳定
- seeds 可累积更新（合并新发现的弱点簇）
- metadata-factory 每次读取最新 seeds 即可生成适配当前模型弱点的角色

---

## 与其他 Skill 的协作协议

### hard-character-factory → metadata-factory

1. **hard-character-factory 产出**：`hard_character_seeds.json`（HardCharacterSeed[]）
2. **metadata-factory 消费**：通过 `--hard-seeds hard_character_seeds.json` 参数传入
3. **metadata-factory 生成规则**：
   - 对每个 HardCharacterSeed，根据 `character_blueprint` 设计完整的角色 prompt（6 个基础章节，不含 `####当前与玩家的关系`）
   - `personality_design.should_have` 必须全部在 `####性格特征` 中体现
   - `personality_design.should_not_have` 不得在角色 prompt 中出现
   - `relationship_design.pattern` 写入 seed 的 `relationship_hint`，指导 test-case-generator 生成 relation 内容
   - `scene_design.pattern` 纳入 seed 的 `scene_hint`
   - `weakness_profile` 映射为 SeedRecord 的 `weakness_hints` 字段（映射规则见 `_shared/SKILL.md` §1.2）
   - `difficulty_config` 直接透传为 SeedRecord 的 `difficulty_config` 字段

### metadata-factory → test-case-generator 的 hard 模式数据流

```
HardCharacterSeed.weakness_profile
       ↓ (metadata-factory 映射)
SeedRecord.weakness_hints
       ↓ (test-case-generator 读取)
prebuilt-test-plan(mode="hard", target_weakness=weakness_hints)

HardCharacterSeed.difficulty_config
       ↓ (metadata-factory 透传)
SeedRecord.difficulty_config
       ↓ (test-case-generator 读取)
prebuilt-test-plan(difficulty_config 控制条数和陷阱深度)
```

关键：`weakness_profile` 中的探针策略（probe_strategy）通过 `weakness_hints` 穿透到 test-case-generator，`difficulty_config` 中的难度参数通过 `SeedRecord.difficulty_config` 直接透传到 prebuilt-test-plan，确保弱点定向探测和难度控制在管线中不丢失。

### 正常管线

metadata-factory 产出的 `characters.jsonl` 和 `seeds/*.json` 都是 test-case-generator 的必选输入：
- `characters.jsonl`：角色卡（6 个基础章节，不含 relation），test-case-generator 直接消费
- `seeds/*.json`：种子数据（含可选 `weakness_hints`），test-case-generator 根据 relationship_hint 定制 relation 章节

---

## 质量要求

1. **分析深度**：每条失败 case 的分析要具体到对话片段，不能泛泛而谈
2. **跨角色抽象**：每个角色原型源于 ≥ 2 条不同角色的失败 case（不是对单角色的总结）
3. **pattern 有据可查**：每个 pattern 必须有至少 1 条 benchmark dialogue 中的实际失败片段
4. **角色原型可执行**：metadata-factory 能仅凭 character_blueprint + seed_hints 独立生成完整角色
5. **原型差异化**：产出的多个原型之间性格特征无高重合度
6. **格式合规**：HardCharacterSeed 严格符合 `_shared/SKILL.md` §1.6 格式
7. **报告同步**：`hard_character_report.html` 必须与本次输出同步生成
