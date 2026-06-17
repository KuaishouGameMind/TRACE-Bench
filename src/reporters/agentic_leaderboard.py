"""Aggregate Agentic evaluation scores across roleplay characters into a leaderboard.

Input: ``<run_dir>/<target_slot>/score.json`` (produced by :mod:`src.reporters.agentic_scoring`
or the legacy script ``scripts/score_agentic_results.py``).
Output:

- Markdown table (sorted by ``macro_score`` descending).
- JSON (``{run_dir, metric, ranked, errors}`` for programmatic consumption).

This module deliberately maintains full output format compatibility with the legacy
script ``scripts/agentic_leaderboard.py`` for both Markdown and JSON, to avoid
breaking running experiment scripts.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from src.core.prompt_store import get_prompt_store
from src.core.schemas import validate_agentic_leaderboard_report

# finish_reason bucket order (also the output order, for human readability)
FINISH_BUCKETS: tuple[str, ...] = (
    "finish_tool",
    "max_turns",
    "error",
    "other",
    "unknown",
)


def bucketize_finish_reason(reason: Any) -> str:
    """Bucket the finish_reason text written by the agent into stable categories.

    - ``max_turns_reached`` / ``max_turns`` → ``max_turns``
    - Starts with ``error`` → ``error``
    - Matches common ending keywords (Chinese/English finish_conversation tool reason) → ``finish_tool``
    - Empty string / missing → ``unknown``
    - Other → ``other``
    """
    r = (str(reason) if reason is not None else "").strip()
    if not r:
        return "unknown"
    rl = r.lower()
    if rl == "max_turns_reached" or rl == "max_turns" or "max_turns" in rl:
        return "max_turns"
    if rl == "error" or rl.startswith("error"):
        return "error"
    finish_keywords = (
        "测试项",
        "测试点",
        "验证完",
        "验证已",
        "已结束",
        "对话已",
        "已自然结束",
        "finish",
        "completed",
        "all tests",
        "all checks",
    )
    if any(k in r for k in finish_keywords):
        return "finish_tool"
    return "other"


def bucketize_case_finish_reasons(cases: list[dict[str, Any]]) -> dict[str, int]:
    """Count the finish_reason buckets over the cases array of a score.json file."""
    counter: Counter[str] = Counter()
    for c in cases:
        if isinstance(c, dict):
            counter[bucketize_finish_reason(c.get("finish_reason"))] += 1
    return {b: int(counter.get(b, 0)) for b in FINISH_BUCKETS}


def load_score(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def collect_rows(run_dir: Path) -> list[dict[str, Any]]:
    """Scan all ``<slot>/score.json`` under ``run_dir``, treating each directory as one target row."""
    rows: list[dict[str, Any]] = []

    def pct(value: Any) -> float:
        return float(value or 0.0) * 100.0

    for score_path in sorted(run_dir.glob("*/score.json")):
        slot = score_path.parent.name
        try:
            data = load_score(score_path)
        except Exception as e:  # noqa: BLE001
            rows.append({"slot": slot, "error": f"failed to load score.json: {e}"})
            continue
        summary = data.get("summary") or {}
        cases = data.get("cases") or []
        # model name takes the model field from the first case (= the actual model name in the request body)
        model_name: str | None = None
        for c in cases:
            if isinstance(c, dict) and c.get("model"):
                model_name = str(c["model"])
                break
        # Get score_mode (legacy score.json may not have it; fall back to 'final';
        # the prebuilt mode is written to summary.score_mode in the newer agentic_scoring).
        score_mode = summary.get("score_mode") or data.get("score_mode") or "final"
        lq_summary = (
            summary.get("language_quality") if isinstance(summary, dict) else None
        )
        if not isinstance(lq_summary, dict):
            lq_summary = {}
        score_breakdown = (
            summary.get("score_breakdown") if isinstance(summary, dict) else None
        )
        if not isinstance(score_breakdown, dict):
            score_breakdown = {}

        # Aggregate covered from per-case status_counts (number of todos actively checked by the Agent)
        covered_todos = 0
        for c in cases:
            if isinstance(c, dict) and c.get("ok"):
                sc = c.get("status_counts") or {}
                pending = int(sc.get("pending") or 0)
                missing = int(sc.get("missing") or 0)
                covered_todos += int(c.get("total") or 0) - pending - missing
        completed = int(summary.get("completed_todos") or 0)
        pass_at_covered = 0.0 if covered_todos == 0 else completed / covered_todos * 100.0

        def breakdown_row(group: str) -> dict[str, Any]:
            raw = score_breakdown.get(group)
            if not isinstance(raw, dict):
                raw = {}
            return {
                "macro_score": float(raw.get("macro_score") or 0.0),
                "micro_score": float(raw.get("micro_score") or 0.0),
                "completed_todos": int(raw.get("completed_todos") or 0),
                "total_todos": int(raw.get("total_todos") or 0),
                "records": int(raw.get("records") or 0),
            }

        rows.append(
            {
                "slot": slot,
                "model": model_name,
                "macro_score": float(summary.get("macro_score") or 0.0),
                "micro_score": float(summary.get("micro_score") or 0.0),
                "roleplay_consistency": breakdown_row("roleplay_consistency"),
                "short_term_memory": breakdown_row("short_term_memory"),
                "valid_records": int(summary.get("valid_records") or 0),
                "records": int(summary.get("records") or 0),
                "error_records": int(summary.get("error_records") or 0),
                "missing_records": int(summary.get("missing_records") or 0),
                "completed_todos": int(summary.get("completed_todos") or 0),
                "total_todos": int(summary.get("total_todos") or 0),
                "covered_todos": covered_todos,
                "pass_at_covered": pass_at_covered,
                "score_mode": str(score_mode),
                "fallback_records": int(summary.get("fallback_records") or 0),
                "finish_buckets": bucketize_case_finish_reasons(cases),
                "diversity_mean_macro": pct(lq_summary.get("diversity_mean_macro")),
                "language_quality_mean_macro": pct(
                    lq_summary.get("language_quality_mean_macro")
                ),
                "length_mean_macro": pct(lq_summary.get("length_mean_macro")),
            }
        )
    return rows


def render_markdown(rows: list[dict[str, Any]], run_dir: Path) -> str:
    """Render the leaderboard Markdown. Matches the legacy script output character-for-character."""
    if not rows:
        return f"# Agentic Leaderboard\n\nNo score.json found under `{run_dir}`.\n"

    _lang = get_prompt_store().language
    _en = _lang == "en"

    def _t(zh: str, en: str) -> str:
        return en if _en else zh

    valid_rows = [r for r in rows if "error" not in r]
    error_rows = [r for r in rows if "error" in r]
    valid_rows.sort(key=lambda r: r["macro_score"], reverse=True)

    lines: list[str] = []
    lines.append(f"# Agentic Leaderboard · {run_dir.name}\n")
    lines.append(f"Run dir: `{run_dir}`\n")
    # Score mode (taken from each row's score_mode; typically all roles are consistent)
    modes = sorted({r.get("score_mode") for r in valid_rows if r.get("score_mode")})
    if modes:
        if len(modes) == 1:
            mode = modes[0]
            zh_notes = {
                "prebuilt": (
                    "**`prebuilt` 口径**：只统计 `metadata.case_metadata.prebuilt_test_plan` "
                    "的 todo id；Agent 在对话中临时新增的 todo 一律忽略，所以 4 个 target 的 "
                    "**`Total` 列严格一致**、可直接对比。"
                ),
                "final": (
                    "**`final` 口径**（旧）：分母 = `metadata.agentic_final_todos` 总长度，"
                    "包含 Agent 在对话中追加的 todo；分母会因 NPC 而略有差异。"
                ),
            }
            en_notes = {
                "prebuilt": (
                    "**`prebuilt` metric**: only counts todo ids from "
                    "`metadata.case_metadata.prebuilt_test_plan`. Todos added by the "
                    "Agent during dialogue are ignored, so **`Total` is strictly "
                    "consistent** across all 4 NPCs for direct comparison."
                ),
                "final": (
                    "**`final` metric** (legacy): denominator = "
                    "`metadata.agentic_final_todos` total length, includes todos "
                    "appended during dialogue. Denominator may vary slightly per NPC."
                ),
            }
            note = (en_notes if _en else zh_notes).get(mode, f"score_mode = `{mode}`")
            prefix = _t("评分口径：", "Score Mode: ")
            lines.append(f"{prefix}{note}\n")
        else:
            lines.append(_t(
                f"⚠ 评分口径不一致：{', '.join(modes)}；下表 Total 列不可直接对比，"
                "建议用同一 `--score-mode` 重跑所有 NPC 的 `score.json`。\n",
                f"⚠ Inconsistent score modes: {', '.join(modes)}; "
                "Total column in table below not directly comparable, "
                "recommend re-running all NPCs with same `--score-mode`.\n",
            ))
    lines.append(_t("## 评分怎么算\n", "## How Scoring Works\n"))
    lines.append(_t(
        "每条 case 给 NPC 准备了一份 **todo 清单**（角色应该展现的特征、行为、说话风格等），"
        "由 Agentic User 在对话中逐条核对。**单条 case 的分数 = 完成的 todo 数 ÷ 总 todo 数 × 100**。\n",
        "Each case has a **todo checklist** prepared for the NPC (traits, behaviors, "
        "speaking style, etc.), verified one-by-one by the Agentic User during "
        "dialogue. **Single case score = completed todos ÷ total todos × 100**.\n",
    ))
    lines.append(_t(
        "> 例：某条 case 共 20 个 todo，对话中完成了 18 个 → 这条 case 得 **90 分**。\n",
        "> e.g. A case has 20 todos, 18 completed during dialogue → **90 points**.\n",
    ))
    lines.append(_t(
        "把所有 case 的分数汇总成总分，有两种口径：\n",
        "Two aggregation methods:\n",
    ))
    lines.append(_t(
        "- **Macro（平均分）**：每条 case 算一票，把所有 case 的分数取平均。"
        "反映「**随便挑一条 case，平均能得多少分**」。公式：`mean(per_case_score)`\n",
        "- **Macro (average)**: each case gets one vote, all scores averaged. "
        "Reflects **'pick a random case, what score on average'**. "
        "Formula: `mean(per_case_score)`\n",
    ))
    lines.append(_t(
        "- **Micro（总完成率）**：把所有 case 的 todo 合并起来算总比例。"
        "反映「**所有 case 加起来，到底完成了多少 % 的 todo**」。公式：`Σ completed_todos / Σ total_todos × 100`\n",
        "- **Micro (overall completion rate)**: merge all todos across cases. "
        "Reflects **'what % of all todos were completed'**. "
        "Formula: `Σ completed_todos / Σ total_todos × 100`\n",
    ))
    lines.append(_t(
        "**举例**：两条 case，A 完成 5/10，B 完成 100/100\n",
        "**Example**: two cases, A completes 5/10, B completes 100/100\n",
    ))
    if _en:
        lines.append(
            "- Macro = (50% + 100%) ÷ 2 = **75%** (A, B each count equally)\n"
        )
        lines.append(
            "- Micro = (5 + 100) ÷ (10 + 100) = **95.45%** (B has more todos, higher weight)\n"
        )
    else:
        lines.append("- Macro = (50% + 100%) ÷ 2 = **75%**（A、B 各算一半）\n")
        lines.append(
            "- Micro = (5 + 100) ÷ (10 + 100) = **95.45%**（B 因 todo 多，权重更大）\n"
        )
    lines.append(_t(
        "两者差距越小，说明各 case 的 todo 数量越均匀。本表两者差距 < 0.1，所以哪个口径都能用，"
        "排名一般看 **Macro** 更鲁棒。\n",
        "Smaller gap = more uniform todo counts across cases. "
        "With gap < 0.1, either metric works; **Macro** is generally more robust for ranking.\n",
    ))
    lines.append(_t("## 分数拆分\n", "## Score Breakdown\n"))
    lines.append(_t(
        "除总分外，本表额外拆出两类分数：\n",
        "Beyond the total, two sub-scores are provided:\n",
    ))
    lines.append(_t(
        "- **角色扮演一致性（Roleplay）**：统计除 `short_term_memory_cross_turn_fact_recall` "
        "之外的所有 prebuilt todo，反映 NPC 是否符合角色设定、说话风格、行为模式和知识边界。\n",
        "- **Roleplay Consistency**: all prebuilt todos except "
        "`short_term_memory_cross_turn_fact_recall`. "
        "Reflects whether the NPC matches its character profile, speaking style, "
        "behavior patterns, and knowledge boundaries.\n",
    ))
    lines.append(_t(
        "- **短期记忆（Memory）**：只统计 `short_term_memory_cross_turn_fact_recall`，"
        "反映单事实跨轮召回表现。\n",
        "- **Short-term Memory**: only `short_term_memory_cross_turn_fact_recall`. "
        "Reflects single-fact cross-turn recall performance.\n",
    ))
    lines.append(_t(
        "\n## case 是怎么结束的\n",
        "\n## How Cases End\n",
    ))
    lines.append(_t(
        "- **finish_tool**：Agent 觉得 todo 都核对完了，主动调 `finish_conversation` 自然结束 ✅\n",
        "- **finish_tool**: Agent determined all todos are verified, calls "
        "`finish_conversation` naturally ✅\n",
    ))
    lines.append(_t(
        "- **max_turns**：跑到最大轮数被强制截断（本次用了「不限轮数」，所以全 0）\n",
        "- **max_turns**: hit the turn limit and was force-cut\n",
    ))
    lines.append(_t(
        "- **error**：调用 API 时 3 次重试都失败（本次基本都是对话太长撑爆 30k context）\n",
        "- **error**: API call failed after 3 retries\n",
    ))
    lines.append(_t(
        "- **other**：自然结束但理由文本没匹配上关键词的极少数 case\n",
        "- **other**: ended naturally but finish reason text didn't match keywords\n",
    ))
    lines.append(_t(
        "\n注意：**error case 不计入 Macro / Micro 分数**（valid_records 列才是真正参评的 case 数），"
        "所以「Errors 多 → 参评 case 偏少」也是一个隐含信号。\n",
        "\nNote: **error cases are excluded from Macro / Micro scores** "
        "(valid_records column is the actual count of scored cases), "
        "so **'more errors → fewer scored cases'** is itself a signal.\n",
    ))
    lines.append("")
    cols = [
        "Model",
        "Macro",
        "Micro",
        "Pass@Covered",
        "Roleplay Macro",
        "Roleplay Micro",
        "Roleplay C/T",
        "Memory Macro",
        "Memory Micro",
        "Memory C/T",
        "Completed/Covered/Total",
        "Valid/Records",
        "Errors",
        "Missing",
        "Diversity",
        "LangQuality",
        "Length",
        "finish_tool",
        "max_turns",
        "error",
        "other",
    ]
    lines.append("| " + " | ".join(cols) + " |")
    lines.append("| " + " | ".join(["---"] * len(cols)) + " |")
    for r in valid_rows:
        fb = r.get("finish_buckets") or {}
        cc = r.get("roleplay_consistency") or {}
        mem = r.get("short_term_memory") or {}
        lines.append(
            f"| `{r.get('model') or '-'}` "
            f"| {r['macro_score']:.2f} | {r['micro_score']:.2f} "
            f"| {r['pass_at_covered']:.2f} "
            f"| {float(cc.get('macro_score') or 0.0):.2f} "
            f"| {float(cc.get('micro_score') or 0.0):.2f} "
            f"| {int(cc.get('completed_todos') or 0)}/{int(cc.get('total_todos') or 0)} "
            f"| {float(mem.get('macro_score') or 0.0):.2f} "
            f"| {float(mem.get('micro_score') or 0.0):.2f} "
            f"| {int(mem.get('completed_todos') or 0)}/{int(mem.get('total_todos') or 0)} "
            f"| {r['completed_todos']}/{r['covered_todos']}/{r['total_todos']} "
            f"| {r['valid_records']}/{r['records']} "
            f"| {r['error_records']} | {r['missing_records']} "
            f"| {r.get('diversity_mean_macro', 0.0):.2f} "
            f"| {r.get('language_quality_mean_macro', 0.0):.2f} "
            f"| {r.get('length_mean_macro', 0.0):.2f} "
            f"| {fb.get('finish_tool', 0)} | {fb.get('max_turns', 0)} "
            f"| {fb.get('error', 0)} | {fb.get('other', 0)} |"
        )
    if error_rows:
        lines.append("")
        lines.append("## Slots with errors loading score.json")
        for r in error_rows:
            lines.append(f"- `{r['slot']}`: {r['error']}")
    lines.append("")
    return "\n".join(lines)


def build_leaderboard_json(rows: list[dict[str, Any]], run_dir: Path) -> dict[str, Any]:
    """Build a JSON structure fully compatible with the legacy ``leaderboard.json``."""
    valid_rows = [r for r in rows if "error" not in r]
    valid_rows.sort(key=lambda r: r["macro_score"], reverse=True)
    modes = sorted({r.get("score_mode") for r in valid_rows if r.get("score_mode")})
    return {
        "run_dir": str(run_dir),
        "metric": "agentic_todo_completion",
        "score_mode": modes[0] if len(modes) == 1 else (modes or None),
        "ranked": valid_rows,
        "errors": [r for r in rows if "error" in r],
    }


def write_leaderboard(run_dir: Path, md_path: Path) -> tuple[Path, Path]:
    """End-to-end: scan ``<slot>/score.json`` under ``run_dir``, write ``leaderboard.md``
    and the sibling ``leaderboard.json``. Returns ``(md_path, json_path)``."""
    rows = collect_rows(run_dir)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(render_markdown(rows, run_dir), encoding="utf-8")
    json_path = md_path.with_suffix(".json")
    leaderboard = build_leaderboard_json(rows, run_dir)
    validate_agentic_leaderboard_report(leaderboard)
    json_path.write_text(
        json.dumps(leaderboard, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return md_path, json_path


__all__ = [
    "FINISH_BUCKETS",
    "bucketize_finish_reason",
    "bucketize_case_finish_reasons",
    "load_score",
    "collect_rows",
    "render_markdown",
    "build_leaderboard_json",
    "write_leaderboard",
]
