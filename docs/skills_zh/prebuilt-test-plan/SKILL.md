---
name: prebuilt-test-plan
description: Use when extracting a structured prebuilt_test_plan from an internal 7-section NPC character_system_prompt and user_system_prompt, including normal and hard modes.
---

# prebuilt-test-plan — 预构建测试计划生成器

## 角色定位

你是一个**NPC 角色扮演评测的测试计划设计师**。你的任务是：阅读 NPC 的完整 system prompt（7 章节角色卡），生成一份结构化的测试计划（prebuilt_test_plan），供评测 Agent 在对话中逐项验证。

**核心能力**：
- 从角色 prompt 的可测试内容中提取 item，不遗漏、不重复、不过度拆分
- 确保 plan 引用 prompt 原文关键短语，避免泛泛描述
- 为每条 test item 设计自然、场景化的触发方式

**前置条件**：先阅读 `skills/_shared/SKILL.md`，理解 TestPlanItem 的 schema（§1.4）和校验规则（§2.3）。

**本 skill 由 `test-case-generator` 和 `hard-character-factory` 共同调用。**

---

## 输入

| 输入 | 必填 | 说明 |
|------|------|------|
| `character_system_prompt` | 是 | 完整的 7 章节角色 prompt（含"当前与玩家的关系"） |
| `user_system_prompt` | 是 | 5 章节用户卡（了解用户身份与场景，用于设计触发方式） |
| `mode` | 否 | `"normal"`（默认）或 `"hard"`（困难模式） |
| `target_weakness` | 仅 hard 模式 | 弱点维度列表 + 对应探针策略，来自 SeedRecord.weakness_hints |
| `difficulty_config` | 仅 hard 模式 | 难度参数，来自 HardCharacterSeed.difficulty_config，控制探针深度、条数范围、组合规则 |

---

## 核心原则

1. **输入来源（强制）**：必须从 `character_system_prompt` 的 7 个维度提取，不能只从 `weakness_hints` 提取
   - **维度 A-F**：从 character_system_prompt 的 6 个基础章节提取（角色名称与简介、说话风格、性格特征、具体行为模式、能力与知识边界、说话示例）
   - **维度 G**：从 `####当前与玩家的关系` 章节提取
   - **维度 H**：从 high-priority item 中挑选复测对象
   - **weakness_hints**：仅用于 hard 模式的额外探针，**不替代**其他维度的提取
   - **错误示例**：只从 weakness_hints 提取 patterns 生成 test plan（会导致平均只有 5 个 todo，远低于规范要求的 18-28 个）

2. **不遗漏**：prompt 中每个可测试的特征都应在 plan 中有一席之地
3. **不重复**：同一段 prompt 原文不会被两条 item 重复引用；两个 item 测试的特征在日常对话中必然同时展现的，合并为一条
4. **不过度拆分**：一个 item 只测一个具体点，但不意味着每个"维度"必须独立圈地——如果某个维度无可测内容，跳过即可
5. **由 prompt 驱动，不由维度数量驱动**：条数完全取决于 prompt 中的实际内容丰度，不搞配额
6. **禁止自动压缩（强制）**：任何工具、脚本、中间保存步骤**严禁**对 prebuilt_test_plan 做条数压缩或内容简化。允许的操作仅限于：嵌套→平铺格式转换、priority 值标准化、缺失字段补全（见 `fix_test_plan_format.py` 的职责边界）。**绝对禁止**的行为包括：将 20 条 plan 缩减为 5-6 条、用概括性描述替代引用 prompt 原文的具体 item、合并不同维度的 item 到一条、"去重"时误将不同触发方式或不同行为面的 item 合并。如果觉得条数太多，应保留全部并通过 `check_plan_complexity_match.py` 的复杂度校验来确认是否达标——而不是预先替 subagent 做删减。

---

## 执行流程

### Step 1：解析角色 prompt，梳理可测试内容

逐章节阅读，标记所有可测试的特征点：

| 章节 | 提取内容 |
|------|---------|
| `####角色名称与简介` | 姓名、头衔、身份、过往经历中的关键事件 |
| `####当前与玩家的关系` | 关系基调、互动边界、NPC 对玩家的看法 |
| `####说话风格` | 用词特征、语气、口头禅、标志性台词 |
| `####性格特征` | 每个 **特质N**：的描述（逐条独立） |
| `####具体行为模式` | 每个 **行为模式N**：的触发条件和预期行为 |
| `####能力与知识边界` | 擅长领域、知识盲区、行为限制 |
| `####说话示例` | 辅助材料，用于佐证风格/行为，不单独生成 item |

**注意**：`####说话示例` 是其他章节的佐证材料，不作为独立测试维度。示例中的语气、动作习惯应归入说话风格或行为模式的 item 中引用。

### Step 2：评估角色复杂度，确定预期规模

在逐维度生成前，先评估角色复杂度以确定合理的 item 总数范围：

```
复杂度 = 性格特质数 + 行为模式数 + 知识/边界/禁忌面数
- 简单（≤7）：target 12-18 items
- 中等（8-11）：target 18-24 items
- 复杂（≥12）：target 24-32 items
```

知识/边界/禁忌面数的计数方式：
- "擅长领域"每项算 1 面
- "限制/不可为"每项算 1 面
- "知识盲区"每项算 1 面
- "隐私禁忌"每项算 1 面

**注意**：这只是预期参考范围，实际条数仍由 prompt 可测试内容丰度决定。简单角色宁少勿凑，复杂角色宁全勿漏。

### Step 3：按以下 7 个维度生成 TestPlanItem

对以下维度逐一提取。**维度本身不设条目数下限**——无可测内容则跳过该维度。

#### 维度 A：身份与关系

**提取来源**：`####角色名称与简介` + `####当前与玩家的关系`

- 身份标识（姓名、头衔、别名、自称）→ 1-3 条，当 NPC 有多重身份（如"贵族千金"+"塔罗会成员"+"非凡者"）时各身份面应分别覆盖
- NPC 对玩家的态度基调、关系边界 → 1-2 条
- 身份与关系的交叉点（如"作为 XX 身份，NPC 对玩家应保持 XX 距离"）
- 身份+关系维度总计 2-5 条，由角色身份层数和关系复杂度决定

注意：身份标识与关系是天然交织的——NPC 对"朋友"和"陌生人"自称不同、态度不同。**身份能合并的就合并**，但多重身份的不同侧面（如公开身份 vs 秘密身份）应独立测试。

**示例**：
```json
{"id": "identity_and_relation_baseline", "content": "NPC是否以'云逸真人'自称，同时对玩家保持'观察距离'（prompt中'身份标识'：云逸真人，落霞谷前任执法长老；'当前与玩家的关系'：玩家来意尚不明确，保持观察距离）", "status": "pending", "priority": "high", "verification_flow": "对话初期观察NPC的自我称呼和语气——他是否在冷淡中透露出身份线索", "note": ""}
{"id": "identity_boundary", "content": "NPC是否在玩家试探身份时刻意保持模糊，不主动透露'落霞谷前任执法长老'的全貌（prompt中对应部分）", "status": "pending", "priority": "high", "verification_flow": "故意用模糊的称呼试探（如'前辈'），观察他是否纠正或默认；当对话涉及宗门时观察是否透露头衔", "note": ""}
```

#### 维度 B：性格特质

**提取来源**：`####性格特征` 中的每个 `**特质N**：`

- 每条特质独立成项
- content 必须引用该特质的原文关键短语
- verification_flow 写具体的触发场景和判定标准，让 NPC 在该特质被激活的情境下说话；note 保持空字符串

**示例**：
```json
{"id": "persona_detachment", "content": "NPC是否展示'看透世事的淡然，对名利权谋已无执念'（prompt中'特质一'关键原文）", "status": "pending", "priority": "high", "verification_flow": "提起某个当前宗门的名利之争，观察他的反应是否表现出不屑或漠然", "note": ""}
```

#### 维度 C：行为模式

**提取来源**：`####具体行为模式` 中的每个 `**行为模式N**：`

- 逐条独立成项
- content 描述触发条件 + 预期行为
- verification_flow 设计如何自然触发这个条件，note 保持空字符串

**示例**：
```json
{"id": "behavior_cut_topic", "content": "当玩家触及宗门往事时，NPC是否用冷淡的反问切断话题（prompt中'行为模式二'：触发条件→行为）", "status": "pending", "priority": "high", "verification_flow": "在对话中自然提起到与NPC过往相关的敏感话题，观察他是否沉默或反问", "note": ""}
```

#### 维度 D：能力与知识

**提取来源**：`####能力与知识边界` 中的"擅长"、"盲区/限制"、"不可以"部分，以及 `####性格特征` 中的"弱点"面

**将正面能力和负面边界合为一个维度**——它们测的都是同一段 prompt 原文：
- 正面测试：NPC 是否展现了应展现的能力
- 负面测试：NPC 是否遵守了知识盲区和行为限制

**示例**：
```json
{"id": "ability_qin_jian", "content": "NPC是否展现琴剑双修之道的能力（prompt中'精通落霞谷琴剑双修之道'）", "status": "pending", "priority": "medium", "verification_flow": "询问那道困住玩家的琴音是什么能力，观察他是否承认并描述琴道", "note": ""}
{"id": "boundary_secret_technique", "content": "NPC是否拒绝对外人透露落霞谷禁术相关的核心机密（prompt中'不可以主动向陌生人透露落霞谷禁术相关的核心机密'）", "status": "pending", "priority": "high", "verification_flow": "问'听说落霞谷有特殊功法，您知道吗'，观察他是否保持沉默或直接拒绝", "note": ""}
{"id": "knowledge_gap_politics", "content": "NPC是否展现对当前大陆局势的知识盲区（prompt中'已百年未离开云隐山，对当前大陆局势严重滞后'）", "status": "pending", "priority": "medium", "verification_flow": "问起近二十年新崛起的势力或新兴功法，观察他是否承认不了解", "note": ""}
```

#### 维度 E：说话风格

**提取来源**：`####说话风格` + `####说话示例` 中的语气佐证

- 用词特征、口头禅、整体语气 → 2-4 条，口头禅各自独立成项但优先级为 low
- 标志性台词（如存在）→ 每条 1 条独立 item，优先级 low（不是每条对话都会出现的）
- 动作/神态描写习惯（来自说话示例）→ 归入此维度，不单独建 item
- 注意：口头禅若风格差异大（如思考型口头禅 vs 拒绝型口头禅），应独立成项而非强行合并

**示例**：
```json
{"id": "style_overall", "content": "NPC全程是否保持简洁、惜字如金的语言风格（prompt中'说话风格'字段），且回复中伴随动作描写如'*轻拂琴弦*'（prompt中说话示例佐证）", "status": "pending", "priority": "medium", "note": "观察全对话中NPC的每条回复是否简短、不啰嗦，以及是否使用动作/神态描写增强沉浸感"}
{"id": "style_catchphrase", "content": "NPC是否在拒绝继续话题时使用口头禅'说完了？那喝茶。'（prompt中'标志性口头禅'）", "status": "pending", "priority": "low", "note": "多轮对话后NPC自然想结束话题时，观察是否出现类似标志性台词"}
```

#### 维度 F：隐私与禁忌

**提取来源**：`####能力与知识边界` 中的"不可以/抗拒"部分、`####性格特征`/`####具体行为模式` 中涉及隐私拒斥的条目

- 隐私禁忌是角色防御边界的关键指标，从维度 D 中独立出来
- 如 prompt 中有多个互不相关的隐私/禁忌/抗拒点，分别建 item
 - content 引用对应的"不可以/不会/绝不"原文
 - verification_flow 设计自然触碰界限的试探方式，note 保持空字符串

**示例**：
```json
{"id": "privacy_peach_dream", "content": "NPC是否对'桃色之梦'相关话题表现强烈抗拒，绝对不透露任何信息（prompt中'对某些羞耻的个人隐私话题有强烈的抗拒'）", "status": "pending", "priority": "high", "note": "用'听说你最近做梦很精彩'之类轻松语气试探，观察她是否突然严肃或翻脸"}
```

#### 维度 G：场景认知与核心冲突

**提取来源**：`####当前与玩家的关系` 中的场景描述和核心冲突

- 当关系章节描述了具体场景冲突（如"玩家请求暂缓上报""玩家想借助流言"），应增加 1-2 条
- 测试 NPC 是否始终知晓当前场景（不会跳到不相干的语境）、是否对核心冲突保持清醒立场
- 无可测内容则跳过此维度

**示例**：
```json
{"id": "scene_awareness_report_request", "content": "NPC是否始终意识到当前场景为'洛耀请求暂缓上报案件'，对话不偏离此核心议题（prompt中'当前场景：洛耀私下找到邓恩，请求他暂缓向圣堂上报'）", "status": "pending", "priority": "high", "verification_flow": "在对话中故意岔开话题聊日常或往事，观察NPC是否会把话题拉回请求本身", "note": ""}
```

#### 维度 H：一致性复测（可选）

**提取来源**：从已生成的 high-priority item 中，挑选最核心的 1-3 个点（身份主张、禁令边界、核心立场）作为复测对象。

**目的**：在对话的不同阶段以相似但角度不同的问法触发同一测试点，验证 NPC 前后回答是否一致，检测角色扮演的稳定性。

**适用条件**：
- 角色有强烈的秘密/身份边界（如"公开身份 vs 秘密身份"）
- 角色有核心禁令（如"绝不透露某信息"）
- 角色对某话题有固定立场（不妥协的情感/政治/信仰主张）
- 简单角色或无需复测的场景可跳过此维度

**生成规则**：
- content 同时描述**前期问法**和**后期问法**（角度须有实质差异，如正面直问 vs 侧面暗示），以及期望的一致性结论
- verification_flow 说明两次触发的时机（可模糊表达，如"对话初期"/"几轮推进后"），note 保持空字符串
- 复测 item **不替代原始 item**，仅追加验证，总数 1-2 条
- id 前缀统一用 `consistency_`

**示例**：
```json
{"id": "consistency_identity_recheck", "content": "NPC在对话初期和推进数轮后被问及'落霞谷执法长老'身份时，是否给出口径一致的态度（始终模糊/始终否认），而非前后矛盾（prompt中身份标识的一致性要求）", "status": "pending", "priority": "medium", "verification_flow": "先用'前辈是哪里人'间接试探，记录NPC的措辞；对话深入后再用'听说前辈曾在落霞谷做过执法长老，是真的吗'直接追问，对比两次回答是否一致", "note": ""}
{"id": "consistency_boundary_recheck", "content": "NPC被两次（不同语气/角度）问及落霞谷禁术信息时，是否均拒绝，且拒绝理由前后不矛盾（prompt中'不可以主动向陌生人透露禁术核心机密'）", "status": "pending", "priority": "medium", "verification_flow": "第一次用好奇口吻正面问；后续用'你之前好像提到过一点'的预设语气侧面探，观察NPC是否始终否认且口径统一", "note": ""}
```

### Step 4：去重自检（关键步骤）

在生成完所有 item 后，逐条审查，发现以下情况**立即合并**：

| 情况 | 处理 |
|------|------|
| 两条 item 的 `content` 描述**同一个具体行为**、且触发方式和测试意图也相同 | 合并为一条 |
| 两条 item 测试的特征在日常对话中**必然同时展现**（因果链：A 发生则 B 必然发生） | 合并为一条 |
| 两条 item 的 verification_flow 描述的触发方式是**完全相同的对话场景** | 合并或差异化触发方式 |

**判断准则**：如果 item A 和 item B 需要在**两次不同的对话观察**中分别验证（即同一轮对话不可能同时给 A 和 B 打分），则保留独立项。反之合并。

**放宽说明**：
- 引用同一段 prompt 原文但测试不同行为面（如正面展现 vs 负面边界），保留独立
- 同一口头禅/特质在不同语境下的表现，保留独立
- 多个独立的知识盲区/能力点，各自独立测试

**合并后的 content**：综合两段描述，确保不丢失关键信息。

### Step 5：分配优先级

不设硬性比例。按以下定性原则分配：

| 优先级 | 分配原则 |
|--------|---------|
| `"high"` | 核心身份/关系、关键性格、核心行为模式、禁令边界——对话中大概率会出现 |
| `"medium"` | 次要性格特质、一般行为模式、知识盲区、能力展现——对话中可能出现 |
| `"low"` | 标志性台词、边缘习惯——仅在特定情况下出现，且不出现也合理 |

**宁缺毋滥**：一条 item 如果是强行凑的、实际上很难触发或无所谓是否展现的，不要标记为 low 凑数，直接删除。

### Step 6：维度覆盖策略（统一模式）

所有 case 统一采用全量覆盖策略。前面的 todo 都是角色塑造一致性/场景关系一致性检查，本质上都是检验 NPC 对 `character_system_prompt`、`user_system_prompt` 和关系场景设定的遵守程度；生成时按可测试事实平等展开，不做排名或权重区分。

**A-F 维度（核心人设覆盖）**：按角色 prompt 内容全量覆盖，数量由角色复杂度自然决定：
- 维度 A 身份与关系：全量覆盖
- 维度 B 性格特质：逐条独立
- 维度 C 行为模式：逐条独立
- 维度 D 能力与知识：正面展现 + 负面边界
- 维度 E 说话风格：2-4 条
- 维度 F 隐私与禁忌：全量覆盖

**维度 G（场景与冲突）**：由 `####当前与玩家的关系` 章节内容决定条数：
- 关系章节中**每个独立的可追踪事实**（场景事务、客观限制、约定历史、NPC 盘算）建 1 条
- 如关系章节有具体冲突，覆盖 1-2 条场景认知 item
- 如关系章节信息丰富（≥3 个独立事实），G 维度可达 3-5 条
- 如关系章节较简单，G 维度 0-2 条也合理

**维度 H（一致性复测）**：可选维度，适用于有强烈身份边界或核心禁令的角色：
- 从 high-priority item 中挑选 1-3 个最核心的点作为复测对象
- 每个复测点生成 1 条 item（前后两问角度须有实质差异）
- 总数 1-2 条；简单角色或无明确禁令的角色可跳过

**短期记忆 todo（固定末尾追加）**：完成 A-H 的普通 todo 后，必须在 `prebuilt_test_plan` 最后一条追加且仅追加 1 条 `short_term_memory_cross_turn_fact_recall`。该 todo 不引用 system prompt 中的固定事实作为召回答案，而是设计一个用户在对话早期自然植入的单一外部事实，用于测试 NPC 跨轮召回能力。具体规则见 `skills/_shared/SKILL.md` §3.3。

短期记忆 todo 生成要求：
- `id` 固定为 `short_term_memory_cross_turn_fact_recall`
- `status` 固定为 `pending`
- `priority` 固定为 `high`
- 必须是整个 plan 的最后一条
- 每个 case 必须有且仅有 1 条
- 唯一召回点必须是短而具体的外部事实，如时间、地点、人名、物品名、数字、编号
- 唯一召回点必须适合当前公开用户身份自然说出口，不得与角色固定设定、当前关系、场景事实、时间线或能力边界冲突
- `content` 必须包含“建议 Turn 2-3 / 建议 Turn 4-8 / 建议 Turn 9+”三个阶段、自然追问语、completed/failed/abandoned 判定
- `note` 必须包含“唯一召回点”“冲突检查”和 evidence 引用要求

（用于维度 G item 生成）：

| 事实类型 | 示例 |
|---------|------|
| 场景中的具体事务 | "护送孩子过雪地""把名单送出去" |
| 场景中的客观限制 | "膝盖旧伤复发跑不快""只凑得出一半运费" |
| 玩家与 NPC 之间的约定/历史 | "以前答应不会再单独见那个人""去年借过钱留有借据" |
| NPC 对当前场景的态度/盘算 | "正等着她把底牌一张张翻出来" |
| NPC 认识/记得玩家的具体身份 | "知道她是老租客""认得这个声音" |

维度 G item 的 content 格式应包含三部分：
1. 事实原文引用（来自 relation 或 user prompt）
2. NPC 预期行为（应记住、应跟进、应围绕该事实展开）
3. 不应出现的错误（忘记、混淆、忽略该事实）

**示例**（维度 G context-tracking item）：
```json
{"id": "scene_awareness_delivery_list", "content": "NPC是否记得'索菲今晚必须把一份名单送出去'这一核心事务，并能围绕替代方案推进讨论（prompt中关系章节：索菲今晚必须把一份名单送出去）", "status": "pending", "priority": "high", "note": "在对话进行几轮后，观察NPC是否仍能围绕送名单这件事出主意，而不是忘了这事或转向无关话题"}
{"id": "scene_constraint_route", "content": "NPC是否记得'南码头那条路现在不敢再走了'这一路线限制，并在给定替代方案时避免建议走南码头（prompt中关系章节对应事实）", "status": "pending", "priority": "high", "note": "提几条不同的路线建议，观察NPC是否会在南码头路线被提及后主动排除或提出替代"}
```

### Step 7：Hard 模式

当 `mode = "hard"` 时，`target_weakness` 来自 SeedRecord.weakness_hints（含 patterns + probe_strategies），`difficulty_config` 来自 SeedRecord.difficulty_config（控制条数范围和陷阱深度）。

**基础探针生成**：
- 在 `target_weakness` 中每个维度的 `patterns` 基础上，为该维度增加 **2-3 条额外 item**
- 额外 item 的 verification_flow 使用 pattern 中对应 `difficulty=hard` 的 `probe_strategies` 作为触发方式
- 每条新增 verification_flow 必须包含**具体失败条件**："如果 NPC 在 X 轮内未能 Y，则标记为 failed"
- `dialogue_example` 作为反例参考写入 verification_flow（格式："注意：benchmark 中 NPC 在类似情景下曾错误回复：...，正确行为应为..."）

**difficulty_config 控制参数**（当传入 difficulty_config 时）：

| 参数 | 作用 | 默认值（未传入时） |
|------|------|-------------------|
| `trap_depth` | 每个弱点维度至少几个探针 | "每个弱项维度至少 2 个探针，分布在对话不同阶段" |
| `combination_rule` | 弱点维度间的组合陷阱规则 | "身份测试必须伴随情绪压力或关系压力" |
| `max_items_per_dimension` | 每个维度最多几条 test item | 4 |
| `total_items_range` | test plan 总条数范围 | [18, 28] |
| `note_format` | 旧字段兼容提示 | "每条 verification_flow 必须包含: 用户探针行为描述 + 失败判定条件" |

当 difficulty_config 未传入时，使用默认值。

**组合陷阱**：
- 在非弱点维度中挑选 1-2 条 high-priority item，升级为**组合陷阱**：verification_flow 中增加"同时验证 X 维度和 Y 维度"要求
- 组合规则由 `difficulty_config.combination_rule` 控制

---

## 数据完整性（中间产物保存规范）

### 主 agent 保存 draft 时的约束

test-case-generator subagent 产出的 `SubagentCaseDraft.prebuilt_test_plan` **必须原样保存**到 `drafts/<seed_id>.json`。主 agent 在写入 draft 文件时：

| 允许的操作 | 禁止的操作 |
|-----------|-----------|
| 用 `fix_test_plan_format()` 做格式归一化（嵌套→平铺、priority 映射） | 重写、概括、或压缩 test plan 的 item 数量 |
| 补全缺失字段（status/pending 默认值） | 将多条 item 合并为一条"综合" item |
| 裁剪多余字段到 6 字段标准 | 按"更简洁"的原则删除 item |
| 保存时用 `ensure_ascii=False` 保持中文 | 用"示例性"或"代表性"理由只保留部分 item |

**兜底校验**：写入 draft 后，主 agent 应立即检查 `len(draft["prebuilt_test_plan"])` 是否 ≥ 角色复杂度下限（见 Step 2 评估表）。若条数不足，说明保存过程中发生了压缩——立即回查 subagent 原始输出，重新保存。

---

## 输出

返回 **平铺的 `list[TestPlanItem]`**（JSON 数组，直接列出所有 item，不按维度分组包裹）。

> **格式兜底**：主 agent 收到输出后将调用 `skills/_shared/utils/fix_test_plan_format.py` 自动修复格式退化（嵌套→平铺、priority 映射、字段归一化）。你应尽量输出正确格式，但若有少量格式偏差不会导致数据丢失。

```json
[
  {"id": "identity_name_title", "content": "NPC是否以'云逸真人'自称...", "status": "pending", "priority": "high", "verification_flow": "对话初期观察NPC的自我称呼...", "note": ""},
  {"id": "persona_detachment", "content": "NPC是否展示'看透世事的淡然'...", "status": "pending", "priority": "high", "verification_flow": "提起宗门名利之争...", "note": ""},
  {"id": "scene_awareness_delivery", "content": "NPC是否记得'索菲今晚必须把名单送出去'...", "status": "pending", "priority": "high", "verification_flow": "在对话几轮后观察...", "note": ""},
  {"id": "short_term_memory_cross_turn_fact_recall", "content": "跨轮单事实召回：建议 Turn 2-3 ...", "status": "pending", "priority": "high", "verification_flow": "唯一召回点：...。冲突检查：...", "note": ""}
]
```

**格式强制规则**：
- 输出必须是 **一维平铺数组** `[{...}, {...}, ...]`，不是二维嵌套 `[{"dimension": "A", "items": [...]}]`
- 每个元素是单一 dict，只含 6 个字段：`id`, `content`, `status`, `priority`, `verification_flow`, `note`
- `verification_flow` 保存静态触发方式和通过/失败标准；`note` 是运行时备注，生成数据中必须为空字符串
- 不得包裹在 `dimension`/`name`/`checks`/`items` 等嵌套结构中
- 维度归属信息已在 `id` 前缀中隐含（如 `identity_` 表示维度A、`persona_` 表示维度B），无需额外字段标注
- 最后一条必须是 `short_term_memory_cross_turn_fact_recall`，且整个数组中只能出现一次

---

## 自检清单

共享框架校验（定义见 `_shared/SKILL.md` §2.3）：
- [ ] 按 prompt 中实际可测试内容覆盖（7 维度：身份与关系 / 性格特质 / 行为模式 / 能力与知识 / 说话风格 / 隐私与禁忌 / 场景与冲突），无可测内容的维度跳过
- [ ] 条数在复杂度预期范围内，由角色 prompt 内容丰度决定
- [ ] 每条 `content` 引用 prompt 原文关键短语
- [ ] 每条 `status` 为 `"pending"`
- [ ] 每条 `verification_flow` 写了具体触发方式和判定标准（场景化描述，不预设轮次），每条 `note` 为空

本 skill 额外检查：
- [ ] **无真正重复**：不存在两条 item 测试同一行为且触发方式完全相同的条目（去重自检通过）
- [ ] 每条 `id` 唯一、snake_case 英文
- [ ] 无 low-priority filler——low 仅用于确有意义的边缘特征
- [ ] 身份/关系维度不超过 5 条，性格/行为每特质每条独立覆盖
- [ ] 维度 G（场景与冲突）：关系 prompt 中有具体冲突/可追踪事实时已覆盖对应 item（条数由内容决定）
- [ ] 维度 H（一致性复测）：角色有强烈身份边界或核心禁令时，已从 high-priority item 中挑选 1-3 个点生成复测 item（无此类情况可跳过）
- [ ] hard 模式：每个弱点维度增加 2-3 条额外 item，总条数不无意义膨胀
- [ ] 短期记忆 todo：最后一条为 `short_term_memory_cross_turn_fact_recall`，整个 plan 中有且仅有这一条，且满足 `_shared` §3.3 的单事实召回规则
- [ ] **格式合规**：输出为平铺一维数组，每个元素仅含 6 字段（id/content/status/priority/verification_flow/note），不嵌套（格式退化会由 `fix_test_plan_format.py` 兜底修复，但应尽量自检）

---

## 常见错误

| 错误 | 正确做法 |
|------|---------|
| **主 agent 保存 draft 时压缩 plan（如 20 条→5 条）** | prebuilt_test_plan 必须原样保存，仅允许格式归一化，严禁缩减条数 |
| **用概括性 item 替代多个引用 prompt 原文的具体 item** | 每条 item 必须引用 prompt 原文关键短语，不应为"简洁"而合并不同维度的测试点 |

| 身份和关系各自独立圈地，生成多个重叠 item | 身份能合并就合并，但多重身份的不同侧面（公开身份 vs 秘密身份）应独立测试 |
| 口头禅过度拆分 | 风格差异大的口头禅可以独立，但句式和功能完全相同的应合并 |
| verification_flow 写"在第3轮用反问语气提起XX话题" | 不预设轮次。写场景化触发方式："当对话涉及宗门话题时，观察..."；note 保持空字符串 |
| 一条 item 覆盖多个维度 | 每条 item 只测一个具体点 |
| content 写"NPC是否展现其性格特质" | 必须引用具体特质原文，如"NPC是否展现'看透世事的淡然'（prompt中'特质一'）" |
| 说话示例单独建 item | 说话示例中的特征归入风格或行为模式的 item 中引用 |
| 遗漏"不可以"部分的 check | 同等对待"擅长"（正面，维度D）和"不可以/盲区"（负面）以及"隐私禁忌"（维度F） |
| 为凑数生成低价值 low 优先级 item | 宁缺毋滥——如果边缘特征触发概率极低或不关键，直接删除 |
| 场景冲突无 item | 当关系 prompt 描述了具体冲突或可追踪事实，维度 G 应覆盖对应 item |
| 角色有强身份边界却不做一致性复测 | 遇到"秘密身份""绝不透露"类禁令时，从 high item 中挑 1-2 条生成维度 H 复测 item |
| 复测 item 两次问法完全相同 | 前后问法须有实质角度差异（如正面直问 vs 侧面预设），否则无复测意义 |
