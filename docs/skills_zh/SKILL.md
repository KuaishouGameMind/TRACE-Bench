---
name: skills
description: Use when navigating the c7 NPC evaluation framework skills data pipeline, choosing between metadata-factory, test-case-generator, prebuilt-test-plan, external-prompt-test-plan, and hard-character-factory.
---

# skills/ — 使用入口

> 渐进式导航：本文件是入口，细节见各子目录的 `SKILL.md`。

## 五条 Skill 一句话定位

| Skill | 干什么 | 加载哪个文件 |
|-------|--------|------------|
| **metadata-factory** | 从世界观出发，设计角色卡和种子数据（支持 `--hard-seeds` 困难角色模式） | `skills/metadata-factory/SKILL.md` |
| **prebuilt-test-plan** | 从角色 prompt 提取结构化测试计划，并在末尾追加短期记忆 todo | `skills/prebuilt-test-plan/SKILL.md` |
| **external-prompt-test-plan** | 从已有角色卡 / benchmark profile / company prompt 中提取 source-grounded todo，并在末尾追加短期记忆 todo | `skills/external-prompt-test-plan/SKILL.md` |
| **test-case-generator** | 消费角色卡+种子，或消费已有 external prompt，组装完整 agentic 测试用例 | `skills/test-case-generator/SKILL.md` |
| **hard-character-factory** | 分析评测失败 → 跨角色抽象弱点 → 设计全新困难角色原型 | `skills/hard-character-factory/SKILL.md` |

---

## 从哪里开始？

```
有世界观/角色需求？
  └─▶ metadata-factory → 产出 characters.jsonl + seeds/*.json
        └─▶ [validate_seeds.py] 种子预检（固化脚本）
               └─▶ test-case-generator（subagent 生成 draft）
                      └─▶ [fix_test_plan_format.py] 格式修复（固化脚本）
                            └─▶ [assemble_cases.py] 组装 + 校验 + 复杂度检查 + 短期记忆 todo 校验（固化脚本）
                                 └─▶ 产出 agentic cases JSONL
                                        └─▶ （评测框架 run-agentic）
                                               └─▶ hard-character-factory → HardCharacterSeed[]（弱点抽象）
                                                      └─▶ metadata-factory --hard-seeds → 困难角色 + seeds
                                                             └─▶ test-case-generator → 更难的 cases（hard 模式，闭环）

已有角色 prompt，只想要测试计划？
  ├─▶ 内部标准 7 小节 prompt：prebuilt-test-plan
  └─▶ 通用角色卡 / benchmark profile / company prompt：external-prompt-test-plan

已有角色 prompt，想生成完整 agentic case？
  └─▶ test-case-generator(source_mode="external_prompt")
        └─▶ external-prompt-test-plan → source-grounded todo + 末尾短期记忆 todo
              └─▶ [validate_external_cases.py] external schema + plan + 短期记忆 todo 校验
```

---

## 必须在开始前读

**执行任一 skill 前，先读 `skills/_shared/SKILL.md`**（含 Schema 定义、校验规则、生成规范）。

---

## 三条强制规则（违反会导致质量问题）

### 1. Subagent 隔离生成

批量生成（角色 / case / hard case）**必须用 subagent**，严禁在同一 context 顺序生成多个条目。

原因：多条内容在同一 context 中生成会产生"记忆泄漏"，导致角色趋同或 case 同质化。

→ 各 skill SKILL.md 均有 subagent prompt 模板，照搬即可。

### 2. 只传最小数据给 subagent

每个 subagent 只接收**1 个单元**所需的数据（单条 seed / 单个角色定位 / 单条 HardCharacterSeed），不传其他单元的预生成内容。

### 3. 改动必须同步 README

修改任何 SKILL.md、模板、参考文件后，必须同步更新 `skills/README.md`（目录结构、概览表、数据流图）。

---

## 常见错误速查

| 错误 | 正确做法 |
|------|---------|
| 在主 agent context 中循环生成多个角色/case | 改为为每个单元启动独立 subagent |
| synthetic 模式下 test-case-generator 自行生成角色 prompt | 必须**消费** metadata-factory 产出的 characters.jsonl（6 基础章节），仅生成 `####当前与玩家的关系` 并 append 到角色 prompt 末尾（`####说话示例` 之后） |
| synthetic 模式下 test-case-generator 不传入 characters.jsonl | `source_mode="synthetic"` 时 characters.jsonl 是必选输入，按 character_id 匹配角色卡 |
| seed 携带 weakness_hints 时 test plan 仍用 normal 模式 | weakness_hints 非空时必须调用 prebuilt-test-plan(mode="hard") |
| evaluate 用的 `--prompts-file` 与 generate 不同 | 必须使用与生成相同的文件，否则 test_id 不匹配大量 skip |
| prebuilt-test-plan 按维度配额生成 item 数量 | 条数由 prompt 可测试内容丰度自然决定，无可测内容的维度跳过 |
| hard-character-factory 引用已有 character_id | 必须从零设计全新角色原型，不引用已有角色 |
| metadata-factory 在角色 prompt 中写死 relation 章节 | 角色 prompt 只含 6 个基础章节（不含 `####当前与玩家的关系`），由 test-case-generator 为每条 seed 生成并 append |
| external prompt 流程调用 prebuilt-test-plan | `source_mode="external_prompt"` 必须调用 external-prompt-test-plan |
| 把已有 benchmark profile 强制改成内部 7 小节 | external prompt 默认 `prompt_preserving`，不要求原始 prompt 符合内部格式 |
| 遗漏短期记忆 todo | 每条 `prebuilt_test_plan` 最后一条必须且只能是 `short_term_memory_cross_turn_fact_recall`，由 `assemble_cases.py` / `validate_external_cases.py` 硬校验 |

---

## 快速参考

- Schema 定义（CharacterRecord / SeedRecord / AgenticCaseRecord / TestPlanItem / HardCharacterSeed）：`_shared/SKILL.md` §1
- 校验规则：`_shared/SKILL.md` §2
- 说话风格变体（12 种内置）：`_shared/SKILL.md` §4，文件在 `_shared/styles/`
- 世界观模板（20 种内置）：`_shared/world_settings/`
- 完整样例：`_shared/reference/characters_sample.jsonl`、`agentic_case_sample.jsonl`
- 各 skill 详细流程：对应子目录 `SKILL.md`
- **管线固化脚本**：`_shared/utils/`（validate_seeds / fix_test_plan_format / check_plan_complexity_match / assemble_cases / validate_external_cases；后两者会硬校验末尾唯一短期记忆 todo）
