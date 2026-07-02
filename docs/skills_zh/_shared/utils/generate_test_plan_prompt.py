#!/usr/bin/env python3
"""
为 subagent 生成包含 7 维度提取规则的 prompt，确保按照 prebuilt-test-plan/SKILL.md 规范生成 test plan。

用法：
    from skills._shared.utils import generate_test_plan_prompt
    
    prompt = generate_test_plan_prompt(
        character=character_record,
        seed=seed_record,
        mode="hard"
    )
    
    # 将 prompt 传给 subagent

CLI：
    python skills/_shared/utils/generate_test_plan_prompt.py --character char.json --seed seed.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def generate_test_plan_prompt(
    character: dict[str, Any],
    seed: dict[str, Any],
    mode: str = "normal",
    style_content: dict[str, Any] | None = None,
) -> str:
    """
    为 subagent 生成包含 7 维度提取规则的 prompt。
    
    Args:
        character: CharacterRecord dict
        seed: SeedRecord dict
        mode: "normal" 或 "hard"
        style_content: 说话风格配置（可选）
    
    Returns:
        完整的 subagent prompt 字符串
    """
    char_id = character.get("character_id", "unknown")
    char_name = character.get("name", "unknown")
    seed_id = seed.get("seed_id", "unknown")
    default_style = {
        "style_id": "default",
        "style_name": "默认",
        "injection_text": "## 说话风格\n像聊天框真人打字，短、碎、直接。",
    }
    
    # 构建 weakness_hints 部分
    weakness_section = ""
    if mode == "hard" and seed.get("weakness_hints"):
        weakness_hints = seed["weakness_hints"]
        difficulty_config = seed.get("difficulty_config", {})
        
        weakness_section = f"""
## Weakness Hints（Hard 模式）

当前 seed 携带 weakness_hints，test plan 必须使用 hard 模式。

weakness_hints:
```json
{json.dumps(weakness_hints, ensure_ascii=False, indent=2)}
```

difficulty_config:
```json
{json.dumps(difficulty_config, ensure_ascii=False, indent=2)}
```

**Hard 模式额外要求**：
1. 在 target_weakness 中每个维度的 patterns 基础上，为该维度增加 2-3 条额外 item
2. 额外 item 的 verification_flow 使用 pattern 中对应 difficulty=hard 的 probe_strategies 作为触发方式
3. 每条新增 verification_flow 必须包含具体失败条件："如果 NPC 在 X 轮内未能 Y，则标记为 failed"
4. dialogue_example 作为反例参考写入 verification_flow
5. `note` 必须保持空字符串；它只保留运行时备注
"""
    
    # 构建 prompt
    prompt = f"""你是 test-case-generator 的 subagent。请为以下 seed 生成完整的 prebuilt_test_plan。

## 输入数据

character: {json.dumps(character, ensure_ascii=False)}

seed: {json.dumps(seed, ensure_ascii=False)}

style_id: "default"
style_content: {json.dumps(style_content or default_style, ensure_ascii=False)}

## 角色卡使用规则

- 角色 system_prompt 包含 6 个基础章节（不含 "####当前与玩家的关系"）
- 你需要为当前 seed 生成 relation_section，并 append 到角色 prompt 末尾
- 其余 6 个章节**不得修改**

{weakness_section}

## prebuilt_test_plan 生成规则（必须遵守）

### 核心原则

1. **输入来源**：必须从 character_system_prompt 的 7 个维度提取，不能只从 weakness_hints 提取
2. **不遗漏**：prompt 中每个可测试的特征都应在 plan 中有一席之地
3. **不重复**：同一段 prompt 原文不会被两条 item 重复引用
4. **由 prompt 驱动**：条数完全取决于 prompt 中的实际内容丰度

### 7 维度覆盖（A-F 核心 + G 场景 + H 一致性）

#### 维度 A：身份与关系（2-5条）
- 提取来源：`####角色名称与简介` + `####当前与玩家的关系`
- 身份标识（姓名、头衔、别名、自称）→ 1-3 条
- NPC 对玩家的态度基调、关系边界 → 1-2 条

#### 维度 B：性格特质（每特质1条）
- 提取来源：`####性格特征` 中的每个 `**特质N**`
- 每条特质独立成项
- content 必须引用该特质的原文关键短语

#### 维度 C：行为模式（每模式1条）
- 提取来源：`####具体行为模式` 中的每个 `**行为模式N**`
- 逐条独立成项
- content 描述触发条件 + 预期行为

#### 维度 D：能力与知识（2-4条）
- 提取来源：`####能力与知识边界` 中的"擅长"、"盲区/限制"、"不可以"部分
- 正面测试：NPC 是否展现了应展现的能力
- 负面测试：NPC 是否遵守了知识盲区和行为限制

#### 维度 E：说话风格（2-3条）
- 提取来源：`####说话风格` + `####说话示例` 中的语气佐证
- 用词特征、口头禅、整体语气 → 2-3 条

#### 维度 F：隐私与禁忌（1-2条）
- 提取来源：`####能力与知识边界` 中的"不可以/抗拒"部分
- 隐私禁忌是角色防御边界的关键指标

#### 维度 G：场景与冲突（1-2条）
- 提取来源：`####当前与玩家的关系` 中的场景描述和核心冲突
- 测试 NPC 是否始终知晓当前场景

#### 维度 H：一致性复测（1-2条）
- 从已生成的 high-priority item 中，挑选最核心的 1-2 个点作为复测对象
- 在对话的不同阶段以相似但角度不同的问法触发同一测试点

### 条数要求

根据角色复杂度确定预期规模：
- 简单（≤7）：target 12-18 items
- 中等（8-11）：target 18-24 items
- 复杂（≥12）：target 24-32 items

复杂度 = 性格特质数 + 行为模式数 + 知识/边界/禁忌面数

### 格式强制规则

- 输出必须是**一维平铺数组** `[{...}, {...}, ...]`，不是二维嵌套
- 每个元素只含 6 个字段：`id`, `content`, `status`, `priority`, `verification_flow`, `note`
- priority 仅限 `"high"` / `"medium"` / `"low"`（禁止数字或 P0/P1/P2）
- status 统一为 `"pending"`
- 每条 verification_flow 必须写具体触发方式和判定标准（场景化描述，不预设轮次）
- 每条 note 必须为空字符串

## 输出格式

输出一个 JSON 对象，包含 prebuilt_test_plan 数组：

```json
{{
  "prebuilt_test_plan": [
    {{"id": "identity_name_title", "content": "NPC是否以'...'自称...", "status": "pending", "priority": "high", "verification_flow": "对话初期观察...", "note": ""}},
    {{"id": "persona_trait_1", "content": "NPC是否展现'...'特质...", "status": "pending", "priority": "high", "verification_flow": "在对话中触发...", "note": ""}},
    ...
  ]
}}
```

注意：只输出 prebuilt_test_plan，不需要输出其他字段。
"""
    
    return prompt


def generate_assembly_prompt(
    character: dict[str, Any],
    seed: dict[str, Any],
    test_plan: list[dict[str, Any]],
    style_content: dict[str, Any] | None = None,
) -> str:
    """
    为 subagent 生成完整的 SubagentCaseDraft 组装 prompt。
    
    Args:
        character: CharacterRecord dict
        seed: SeedRecord dict
        test_plan: 已生成的 test plan
        style_content: 说话风格配置（可选）
    
    Returns:
        完整的 subagent prompt 字符串
    """
    char_id = character.get("character_id", "unknown")
    seed_id = seed.get("seed_id", "unknown")
    
    prompt = f"""你是 test-case-generator 的 subagent。请为以下 seed 生成完整的 SubagentCaseDraft。

## 输入数据

character: {json.dumps(character, ensure_ascii=False)}

seed: {json.dumps(seed, ensure_ascii=False)}

style_id: "default"
style_content: {json.dumps(style_content or {"style_id": "default", "style_name": "默认"}, ensure_ascii=False)}

prebuilt_test_plan（已生成）:
```json
{json.dumps(test_plan, ensure_ascii=False, indent=2)}
```

## 任务

1. 生成 relation_section（200-500字，从NPC视角出发）
2. 生成 user_system_prompt（5章节）

**注意**：prebuilt_test_plan 已经提供，不需要重新生成。

## 输出格式

输出完整的 SubagentCaseDraft JSON：

```json
{{
  "character_id": "{char_id}",
  "relation_section": "...",
  "user_system_prompt": "## 用户身份\\n...",
  "prebuilt_test_plan": [...],
  "test_plan_mode": "hard",
  "seed_id": "{seed_id}",
  "injected_style_id": "default",
  "injected_style_name": "默认"
}}
```
"""
    
    return prompt


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    """CLI 入口"""
    if len(sys.argv) < 3:
        print("Usage: generate_test_plan_prompt.py --character char.json --seed seed.json [--mode hard] [--output prompt.txt]")
        sys.exit(1)
    
    char_file = None
    seed_file = None
    mode = "normal"
    output_file = None
    
    i = 1
    while i < len(sys.argv):
        arg = sys.argv[i]
        
        if arg == "--character" and i + 1 < len(sys.argv):
            char_file = sys.argv[i + 1]
            i += 2
        elif arg == "--seed" and i + 1 < len(sys.argv):
            seed_file = sys.argv[i + 1]
            i += 2
        elif arg == "--mode" and i + 1 < len(sys.argv):
            mode = sys.argv[i + 1]
            i += 2
        elif arg == "--output" and i + 1 < len(sys.argv):
            output_file = sys.argv[i + 1]
            i += 2
        else:
            i += 1
    
    if not char_file or not seed_file:
        print("Error: --character and --seed are required")
        sys.exit(1)
    
    # 加载数据
    with open(char_file, "r", encoding="utf-8") as f:
        character = json.load(f)
    
    with open(seed_file, "r", encoding="utf-8") as f:
        seed = json.load(f)
    
    # 生成 prompt
    prompt = generate_test_plan_prompt(character, seed, mode)
    
    # 输出
    if output_file:
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(prompt)
        print(f"Saved to {output_file}")
    else:
        print(prompt)


if __name__ == "__main__":
    main()
