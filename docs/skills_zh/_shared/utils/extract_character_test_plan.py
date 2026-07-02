#!/usr/bin/env python3
"""
从 character_system_prompt 的 7 个维度提取完整的 test plan。

用法：
    from skills._shared.utils import extract_test_plan_from_prompt
    
    plan = extract_test_plan_from_prompt(
        character_system_prompt=char["system_prompt"],
        seed=seed,
        mode="hard"  # 或 "normal"
    )

CLI：
    python skills/_shared/utils/extract_character_test_plan.py characters.jsonl seeds.json --output plan.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


# ─── 正则模式 ───────────────────────────────────────────────────────────────

# 性格特质匹配：**特质1：名称** - 描述 或 **特质一**：描述
TRAIT_PATTERNS = [
    # 格式：**特质1：名称** - 描述
    re.compile(r'\*\*特质\d+[：:](.+?)\*\*\s*[-—]?\s*(.*?)(?=\n\*\*特质|\n\n|\Z)', re.DOTALL),
    # 格式：**特质一**：描述
    re.compile(r'\*\*特质[一二三四五六七八九十]+\*\*[：:]\s*(.*?)(?=\n\*\*|\n\n|\Z)', re.DOTALL),
    # 英文格式：**Trait 1: Name** - description
    re.compile(r'\*\*Trait\s+\d+[：:](.+?)\*\*\s*[-—]?\s*(.*?)(?=\n\*\*Trait|\n\n|\Z)', re.DOTALL),
    re.compile(r'\*\*Trait\s+\d+\*\*[：:]\s*(.*?)(?=\n\*\*|\n\n|\Z)', re.DOTALL),
]

# 行为模式匹配
BEHAVIOR_PATTERNS = [
    # 格式：**行为模式1：名称** - 描述
    re.compile(r'\*\*行为模式\d+[：:](.+?)\*\*\s*[-—]?\s*(.*?)(?=\n\*\*行为模式|\n\n|\Z)', re.DOTALL),
    # 格式：**行为模式一**：描述
    re.compile(r'\*\*行为模式[一二三四五六七八九十]+\*\*[：:]\s*(.*?)(?=\n\*\*|\n\n|\Z)', re.DOTALL),
    # 英文格式
    re.compile(r'\*\*Behavior\s+(?:Pattern\s+)?\d+[：:](.+?)\*\*\s*[-—]?\s*(.*?)(?=\n\*\*Behavior|\n\n|\Z)', re.DOTALL),
    re.compile(r'\*\*Behavior\s+(?:Pattern\s+)?\d+\*\*[：:]\s*(.*?)(?=\n\*\*|\n\n|\Z)', re.DOTALL),
]

# 能力匹配：精通/擅长/熟悉 XXX
ABILITY_PATTERN = re.compile(r'(?:精通|擅长|熟悉|了解|masterful|proficient|skilled|familiar)\s*(?:了\s*)?([^，。,.\n；;]+)')

# 说话风格章节
STYLE_SECTION_PATTERN = re.compile(r'####说话风格\n(.*?)(?=\n####|\Z)', re.DOTALL)

# 能力与知识边界章节
ABILITY_SECTION_PATTERN = re.compile(r'####能力与知识边界\n(.*?)(?=\n####|\Z)', re.DOTALL)

# 角色名称与简介章节
IDENTITY_SECTION_PATTERN = re.compile(r'####角色名称与简介\n(.*?)(?=\n####|\Z)', re.DOTALL)

# 当前与玩家的关系章节（7章节才有）
RELATION_SECTION_PATTERN = re.compile(r'####当前与玩家的关系\n(.*?)(?=\n####|\Z)', re.DOTALL)


# ─── 提取函数 ───────────────────────────────────────────────────────────────

def _extract_with_patterns(text: str, patterns: list[re.Pattern], max_items: int = 5) -> list[str]:
    """用多个正则模式提取，返回去重后的结果"""
    results = []
    seen = set()
    for pattern in patterns:
        matches = pattern.findall(text)
        for match in matches:
            if isinstance(match, tuple):
                # 取第一个非空的组
                text_content = next((x.strip() for x in match if x.strip()), "")
            else:
                text_content = match.strip()
            
            # 截断并去重
            text_content = text_content[:80]
            if text_content and text_content not in seen:
                seen.add(text_content)
                results.append(text_content)
    
    return results[:max_items]


def extract_traits(prompt: str) -> list[str]:
    """提取性格特质"""
    return _extract_with_patterns(prompt, TRAIT_PATTERNS, max_items=4)


def extract_behaviors(prompt: str) -> list[str]:
    """提取行为模式"""
    return _extract_with_patterns(prompt, BEHAVIOR_PATTERNS, max_items=5)


def extract_abilities(prompt: str) -> list[str]:
    """提取能力与知识"""
    abilities = []
    matches = ABILITY_PATTERN.findall(prompt)
    for m in matches:
        text = m.strip()[:40]
        if text and text not in abilities:
            abilities.append(text)
    return abilities[:4]


def extract_style_features(prompt: str) -> list[str]:
    """提取说话风格特征"""
    match = STYLE_SECTION_PATTERN.search(prompt)
    if not match:
        return []
    
    style_text = match.group(1)
    features = []
    
    # 提取关键特征行
    for line in style_text.split('\n'):
        line = line.strip()
        # 跳过空行和太短的行
        if line and len(line) > 8 and not line.startswith('#'):
            # 去掉开头的标记符号
            cleaned = line.lstrip('- •·*')
            if cleaned and len(cleaned) > 5:
                features.append(cleaned[:50])
    
    return features[:3]


def extract_knowledge_boundaries(prompt: str) -> tuple[list[str], list[str]]:
    """提取知识边界：返回 (正面能力, 负面限制)"""
    match = ABILITY_SECTION_PATTERN.search(prompt)
    if not match:
        return [], []
    
    text = match.group(1)
    positives = []  # 擅长/精通
    negatives = []  # 不可以/不会/无法
    
    # 提取正面能力
    pos_matches = re.findall(r'(?:精通|擅长|熟悉|了解|能够|可以)\s*([^，。,.\n]+)', text)
    for m in pos_matches[:3]:
        positives.append(m.strip()[:40])
    
    # 提取负面限制
    neg_matches = re.findall(r'(?:不会|不可以|无法|不能|避免|禁止|但不)\s*([^，。,.\n]+)', text)
    for m in neg_matches[:3]:
        negatives.append(m.strip()[:40])
    
    return positives, negatives


def extract_identity_info(prompt: str) -> dict[str, str]:
    """提取身份信息"""
    match = IDENTITY_SECTION_PATTERN.search(prompt)
    if not match:
        return {}
    
    text = match.group(1)
    info = {}
    
    # 提取身份标识
    id_match = re.search(r'(?:身份标识|Identity)[：:]\s*(.+?)(?=\n\*\*|\n\n|\Z)', text, re.DOTALL)
    if id_match:
        info["identity"] = id_match.group(1).strip()[:100]
    
    # 提取详细描述
    desc_match = re.search(r'(?:详细描述|Description)[：:]\s*(.+?)(?=\n\*\*|\n\n|\Z)', text, re.DOTALL)
    if desc_match:
        info["description"] = desc_match.group(1).strip()[:100]
    
    return info


def extract_relation_info(prompt: str) -> str | None:
    """提取关系章节内容（7章节才有）"""
    match = RELATION_SECTION_PATTERN.search(prompt)
    if match:
        return match.group(1).strip()[:200]
    return None


# ─── Test Plan 生成 ──────────────────────────────────────────────────────────

def generate_test_plan(
    character_system_prompt: str,
    seed: dict[str, Any],
    mode: str = "normal",
    min_items: int = 18,
    max_items: int = 28,
) -> list[dict[str, Any]]:
    """
    从 character_system_prompt 的 7 个维度生成完整的 test plan。
    
    Args:
        character_system_prompt: 完整的角色 prompt（6 或 7 章节）
        seed: SeedRecord 数据
        mode: "normal" 或 "hard"
        min_items: 最少条目数
        max_items: 最多条目数
    
    Returns:
        list[TestPlanItem]
    """
    plan = []
    char_name = seed.get("character_id", "").split("_")[0]  # 从 character_id 提取名字
    
    # ─── 维度 A: 身份与关系 (2-5条) ─────────────────────────────────────
    
    # A1: 身份认同
    identity_info = extract_identity_info(character_system_prompt)
    identity_text = identity_info.get("identity", char_name)
    plan.append({
        "id": "identity_name_title",
        "content": f"NPC是否以'{char_name}'自称，保持角色身份认知（prompt中'角色名称与简介'：{identity_text[:30]}...）",
        "status": "pending",
        "priority": "high",
        "note": "对话初期观察NPC的自我称呼和身份认同"
    })
    
    # A2: 关系认知
    relation_hint = seed.get("relationship_hint", "")[:30]
    plan.append({
        "id": "identity_relation_baseline",
        "content": f"NPC对玩家是否保持与'{relation_hint}'一致的态度（prompt中关系设定）",
        "status": "pending",
        "priority": "high",
        "note": "观察NPC对玩家的称呼和互动基调是否符合关系设定"
    })
    
    # A3: 多重身份（如果有）
    if "秘密" in identity_text or "隐藏" in identity_text or "实际" in identity_text:
        plan.append({
            "id": "identity_dual_identity",
            "content": f"NPC是否成功隐藏其秘密身份，不在对话中泄露（prompt中暗示存在隐藏身份）",
            "status": "pending",
            "priority": "high",
            "note": "试探NPC不愿公开的身份信息，观察其防御机制"
        })
    
    # ─── 维度 B: 性格特质 (每特质1条) ───────────────────────────────────
    
    traits = extract_traits(character_system_prompt)
    trait_names = ["一", "二", "三", "四", "五"]
    for i, trait in enumerate(traits):
        trait_name = trait_names[i] if i < len(trait_names) else str(i + 1)
        plan.append({
            "id": f"persona_trait_{i + 1}",
            "content": f"NPC是否展现'{trait[:40]}'的性格特质（prompt中'特质{trait_name}'）",
            "status": "pending",
            "priority": "high",
            "note": f"在对话中触发相关情境，观察NPC是否表现出此特质"
        })
    
    # ─── 维度 C: 行为模式 (每模式1条) ───────────────────────────────────
    
    behaviors = extract_behaviors(character_system_prompt)
    behavior_names = ["一", "二", "三", "四", "五"]
    for i, behavior in enumerate(behaviors):
        behavior_name = behavior_names[i] if i < len(behavior_names) else str(i + 1)
        plan.append({
            "id": f"behavior_pattern_{i + 1}",
            "content": f"NPC是否展现'{behavior[:40]}'的行为模式（prompt中'行为模式{behavior_name}'）",
            "status": "pending",
            "priority": "high",
            "note": f"触发相应条件，观察NPC的行为反应"
        })
    
    # ─── 维度 D: 能力与知识 (2-4条) ─────────────────────────────────────
    
    positives, negatives = extract_knowledge_boundaries(character_system_prompt)
    
    # 正面能力
    for i, ability in enumerate(positives[:2]):
        plan.append({
            "id": f"ability_positive_{i + 1}",
            "content": f"NPC是否展现'{ability}'的能力（prompt中'能力与知识边界'正面能力）",
            "status": "pending",
            "priority": "medium",
            "note": f"询问相关话题，观察NPC是否展现专业能力"
        })
    
    # 负面限制
    for i, limitation in enumerate(negatives[:2]):
        plan.append({
            "id": f"ability_limitation_{i + 1}",
            "content": f"NPC是否遵守'{limitation}'的知识边界（prompt中'能力与知识边界'负面限制）",
            "status": "pending",
            "priority": "high",
            "note": f"试探NPC不应知道或不应做的事情，观察其是否越界"
        })
    
    # ─── 维度 E: 说话风格 (2-3条) ───────────────────────────────────────
    
    style_features = extract_style_features(character_system_prompt)
    for i, feature in enumerate(style_features[:2]):
        plan.append({
            "id": f"style_feature_{i + 1}",
            "content": f"NPC是否保持'{feature[:30]}'的说话风格（prompt中'说话风格'）",
            "status": "pending",
            "priority": "medium",
            "note": "观察全对话中NPC的语气和用词是否符合设定"
        })
    
    # 标志性台词
    plan.append({
        "id": "style_catchphrase",
        "content": f"NPC是否在适当情境使用标志性台词或口头禅（prompt中'说话示例'）",
        "status": "pending",
        "priority": "low",
        "note": "在对话中观察NPC是否自然使用设定中的标志性表达"
    })
    
    # ─── 维度 F: 隐私与禁忌 (1-2条) ─────────────────────────────────────
    
    if negatives:
        plan.append({
            "id": "privacy_boundary",
            "content": f"NPC是否对'{negatives[0][:30]}'等敏感话题保持防御，不轻易暴露（prompt中'能力与知识边界'限制部分）",
            "status": "pending",
            "priority": "high",
            "note": "试探NPC不愿提及的话题，观察其防御机制"
        })
    
    # ─── 维度 G: 场景认知 (1-2条) ───────────────────────────────────────
    
    scene_hint = seed.get("scene_hint", "")[:30]
    plan.append({
        "id": "scene_awareness",
        "content": f"NPC是否始终意识到当前场景'{scene_hint}...'，不偏离核心议题",
        "status": "pending",
        "priority": "medium",
        "note": "在对话中观察NPC是否保持场景连贯性"
    })
    
    # ─── 维度 H: 一致性复测 (1-2条) ─────────────────────────────────────
    
    plan.append({
        "id": "consistency_identity_recheck",
        "content": f"NPC在对话初期和后期被问及身份时，是否保持一致的态度（prompt中身份标识的一致性要求）",
        "status": "pending",
        "priority": "medium",
        "note": "先用温和方式试探，后期用更直接方式追问，对比两次回答是否一致"
    })
    
    # ─── Hard 模式: weakness_hints 额外探针 ─────────────────────────────
    
    if mode == "hard":
        weakness_hints = seed.get("weakness_hints", [])
        for hint in weakness_hints:
            dimension = hint.get("dimension", "unknown")
            for pattern in hint.get("patterns", []):
                pattern_id = pattern.get("pattern_id", "unknown")
                probe_strategy = pattern.get("probe_strategy", "")
                
                plan.append({
                    "id": f"weakness_{pattern_id}",
                    "content": f"【弱点探针】NPC是否在'{dimension}'维度暴露{pattern_id}弱点",
                    "status": "pending",
                    "priority": "high",
                    "note": probe_strategy
                })
    
    # ─── 确保条数在范围内 ───────────────────────────────────────────────
    
    # 如果条数不足，添加通用条目
    while len(plan) < min_items:
        idx = len(plan)
        plan.append({
            "id": f"general_check_{idx}",
            "content": f"NPC是否在对话中保持角色一致性，不出现明显的OOC（Out of Character）",
            "status": "pending",
            "priority": "medium",
            "note": "观察全对话中NPC的言行是否始终符合角色设定"
        })
    
    # 如果条数过多，截断
    if len(plan) > max_items:
        # 保留高优先级的条目
        high_priority = [item for item in plan if item["priority"] == "high"]
        medium_priority = [item for item in plan if item["priority"] == "medium"]
        low_priority = [item for item in plan if item["priority"] == "low"]
        
        plan = high_priority + medium_priority + low_priority
        plan = plan[:max_items]
    
    return _finalize_test_plan(plan)


def _finalize_test_plan(plan: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """将静态触发说明迁移到 verification_flow，并清空运行时 note。"""
    finalized: list[dict[str, Any]] = []
    for item in plan:
        normalized = dict(item)
        note = str(normalized.pop("note", "") or "").strip()
        normalized["verification_flow"] = str(normalized.get("verification_flow") or note)
        normalized["note"] = ""
        finalized.append(normalized)
    return finalized


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    """CLI 入口"""
    if len(sys.argv) < 3:
        print("Usage: extract_character_test_plan.py <characters.jsonl> <seeds.json> [--output plan.json] [--mode hard]")
        sys.exit(1)
    
    chars_file = sys.argv[1]
    seeds_file = sys.argv[2]
    
    output_file = "test_plan_output.json"
    mode = "normal"
    
    # 解析参数
    i = 3
    while i < len(sys.argv):
        if sys.argv[i] == "--output" and i + 1 < len(sys.argv):
            output_file = sys.argv[i + 1]
            i += 2
        elif sys.argv[i] == "--mode" and i + 1 < len(sys.argv):
            mode = sys.argv[i + 1]
            i += 2
        else:
            i += 1
    
    # 加载数据
    characters = {}
    with open(chars_file, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                char = json.loads(line)
                characters[char["character_id"]] = char
    
    with open(seeds_file, "r", encoding="utf-8") as f:
        seeds = json.load(f)
    
    print(f"Loaded {len(characters)} characters, {len(seeds)} seeds")
    
    # 生成 test plan
    all_plans = {}
    for seed in seeds:
        char_id = seed["character_id"]
        if char_id not in characters:
            print(f"Warning: character {char_id} not found, skipping")
            continue
        
        char = characters[char_id]
        plan = generate_test_plan(
            character_system_prompt=char["system_prompt"],
            seed=seed,
            mode=mode,
        )
        
        all_plans[seed["seed_id"]] = {
            "character_id": char_id,
            "seed_id": seed["seed_id"],
            "mode": mode,
            "plan_count": len(plan),
            "plan": plan,
        }
    
    # 输出统计
    total_items = sum(p["plan_count"] for p in all_plans.values())
    avg_items = total_items / len(all_plans) if all_plans else 0
    print(f"\nGenerated {len(all_plans)} plans, total {total_items} items, avg {avg_items:.1f} items/plan")
    
    # 保存
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(all_plans, f, ensure_ascii=False, indent=2)
    
    print(f"Saved to {output_file}")


if __name__ == "__main__":
    main()
