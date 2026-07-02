#!/usr/bin/env python3
"""
将 subagent 输出的 SubagentCaseDraft 保存到文件。

用法：
    from skills._shared.utils import save_draft_to_file
    
    # 从 JSON 字符串保存
    save_draft_to_file(draft_json_str, seed_id, output_dir="drafts/")
    
    # 从 dict 保存
    save_draft_to_file(draft_dict, seed_id, output_dir="drafts/")

CLI：
    python skills/_shared/utils/save_subagent_drafts.py draft.json --seed-id hard_xianxia_01_zh --output-dir drafts/
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


def save_draft_to_file(
    draft: str | dict[str, Any],
    seed_id: str,
    output_dir: str | Path = "drafts/",
    overwrite: bool = False,
) -> Path:
    """
    将 SubagentCaseDraft 保存到文件。
    
    Args:
        draft: JSON 字符串或 dict 格式的 SubagentCaseDraft
        seed_id: 种子 ID，用作文件名
        output_dir: 输出目录
        overwrite: 是否覆盖已有文件
    
    Returns:
        保存的文件路径
    
    Raises:
        ValueError: draft 格式无效
        FileExistsError: 文件已存在且 overwrite=False
    """
    # 解析 draft
    if isinstance(draft, str):
        try:
            draft_dict = json.loads(draft)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON: {e}")
    else:
        draft_dict = draft
    
    # 验证必要字段
    required_fields = ["character_id", "seed_id", "relation_section"]
    missing_fields = [f for f in required_fields if f not in draft_dict]
    if missing_fields:
        raise ValueError(f"Missing required fields: {missing_fields}")
    
    # 确保输出目录存在
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    # 构建文件路径
    file_path = output_path / f"{seed_id}.json"
    
    # 检查文件是否存在
    if file_path.exists() and not overwrite:
        raise FileExistsError(f"File already exists: {file_path}. Use overwrite=True to overwrite.")
    
    # 保存文件
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(draft_dict, f, ensure_ascii=False, indent=2)
    
    return file_path


def save_multiple_drafts(
    drafts: list[dict[str, Any]],
    output_dir: str | Path = "drafts/",
    overwrite: bool = False,
    verbose: bool = True,
) -> dict[str, Any]:
    """
    批量保存多个 SubagentCaseDraft。
    
    Args:
        drafts: SubagentCaseDraft 列表
        output_dir: 输出目录
        overwrite: 是否覆盖已有文件
        verbose: 是否打印详细信息
    
    Returns:
        保存结果统计
    """
    results = {
        "total": len(drafts),
        "saved": 0,
        "skipped": 0,
        "errors": [],
    }
    
    for draft in drafts:
        seed_id = draft.get("seed_id", "unknown")
        try:
            save_draft_to_file(draft, seed_id, output_dir, overwrite)
            results["saved"] += 1
            if verbose:
                print(f"✓ Saved {seed_id}")
        except FileExistsError:
            results["skipped"] += 1
            if verbose:
                print(f"⚠ Skipped {seed_id} (already exists)")
        except Exception as e:
            results["errors"].append({"seed_id": seed_id, "error": str(e)})
            if verbose:
                print(f"✗ Error {seed_id}: {e}")
    
    return results


def load_draft_from_file(
    seed_id: str,
    draft_dir: str | Path = "drafts/",
) -> dict[str, Any] | None:
    """
    从文件加载 SubagentCaseDraft。
    
    Args:
        seed_id: 种子 ID
        draft_dir: draft 目录
    
    Returns:
        SubagentCaseDraft dict，如果文件不存在则返回 None
    """
    file_path = Path(draft_dir) / f"{seed_id}.json"
    
    if not file_path.exists():
        return None
    
    with open(file_path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_all_drafts(
    draft_dir: str | Path = "drafts/",
) -> list[dict[str, Any]]:
    """
    加载目录中的所有 SubagentCaseDraft。
    
    Args:
        draft_dir: draft 目录
    
    Returns:
        SubagentCaseDraft 列表
    """
    draft_path = Path(draft_dir)
    
    if not draft_path.exists():
        return []
    
    drafts = []
    for file_path in sorted(draft_path.glob("*.json")):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                draft = json.load(f)
                drafts.append(draft)
        except Exception as e:
            print(f"Warning: Failed to load {file_path}: {e}")
    
    return drafts


def validate_draft(draft: dict[str, Any]) -> list[str]:
    """
    验证 SubagentCaseDraft 的格式。
    
    Args:
        draft: SubagentCaseDraft dict
    
    Returns:
        错误列表，空表示验证通过
    """
    errors = []
    
    # 检查必要字段
    required_fields = ["character_id", "seed_id", "relation_section"]
    for field in required_fields:
        if field not in draft:
            errors.append(f"Missing required field: {field}")
    
    # 检查 relation_section 长度
    relation = draft.get("relation_section", "")
    if isinstance(relation, str) and len(relation) < 50:
        errors.append(f"relation_section too short: {len(relation)} chars (min 50)")
    
    # 检查 prebuilt_test_plan（如果存在）
    plan = draft.get("prebuilt_test_plan", [])
    if plan:
        if not isinstance(plan, list):
            errors.append("prebuilt_test_plan must be a list")
        elif len(plan) < 10:
            errors.append(f"prebuilt_test_plan too short: {len(plan)} items (min 10)")
        else:
            # 检查每个 item 的格式
            for i, item in enumerate(plan[:3]):
                if not isinstance(item, dict):
                    errors.append(f"prebuilt_test_plan[{i}] must be a dict")
                else:
                    required_item_fields = ["id", "content", "status", "priority", "verification_flow", "note"]
                    for field in required_item_fields:
                        if field not in item:
                            errors.append(f"prebuilt_test_plan[{i}] missing field: {field}")
    
    return errors


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    """CLI 入口"""
    if len(sys.argv) < 2:
        print("Usage: save_subagent_drafts.py <draft.json> [--seed-id ID] [--output-dir DIR] [--overwrite]")
        print("       save_subagent_drafts.py --batch <drafts_dir> [--output-dir DIR]")
        sys.exit(1)
    
    # 解析参数
    draft_file = None
    seed_id = None
    output_dir = "drafts/"
    overwrite = False
    batch_mode = False
    batch_dir = None
    
    i = 1
    while i < len(sys.argv):
        arg = sys.argv[i]
        
        if arg == "--seed-id" and i + 1 < len(sys.argv):
            seed_id = sys.argv[i + 1]
            i += 2
        elif arg == "--output-dir" and i + 1 < len(sys.argv):
            output_dir = sys.argv[i + 1]
            i += 2
        elif arg == "--overwrite":
            overwrite = True
            i += 1
        elif arg == "--batch" and i + 1 < len(sys.argv):
            batch_mode = True
            batch_dir = sys.argv[i + 1]
            i += 2
        elif arg == "--validate":
            # 验证模式
            if i + 1 < len(sys.argv):
                with open(sys.argv[i + 1], "r", encoding="utf-8") as f:
                    draft = json.load(f)
                errors = validate_draft(draft)
                if errors:
                    print("Validation errors:")
                    for err in errors:
                        print(f"  - {err}")
                    sys.exit(1)
                else:
                    print("Validation passed")
                    sys.exit(0)
            i += 2
        else:
            draft_file = arg
            i += 1
    
    if batch_mode:
        # 批量模式：加载目录中的所有 draft 并保存
        if not batch_dir:
            print("Error: --batch requires a directory argument")
            sys.exit(1)
        
        drafts = load_all_drafts(batch_dir)
        print(f"Loaded {len(drafts)} drafts from {batch_dir}")
        
        results = save_multiple_drafts(drafts, output_dir, overwrite)
        print(f"\nResults: {results['saved']} saved, {results['skipped']} skipped, {len(results['errors'])} errors")
    
    elif draft_file:
        # 单文件模式
        with open(draft_file, "r", encoding="utf-8") as f:
            draft = json.load(f)
        
        # 如果没有指定 seed_id，从 draft 中提取
        if not seed_id:
            seed_id = draft.get("seed_id")
            if not seed_id:
                print("Error: --seed-id not specified and not found in draft")
                sys.exit(1)
        
        try:
            path = save_draft_to_file(draft, seed_id, output_dir, overwrite)
            print(f"Saved to {path}")
        except Exception as e:
            print(f"Error: {e}")
            sys.exit(1)
    
    else:
        print("Error: No draft file specified")
        sys.exit(1)


if __name__ == "__main__":
    main()
