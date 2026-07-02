#!/usr/bin/env python3
"""Build the agentic leaderboard CSV from benchmark run directories.

扫描 ``benchmark_agentic/`` 下所有 ``leaderboard.json`` + ``score.json``，
直接以目录名作为 CSV 的模型名，填入对应数据。

支持按子集拆分统计：
  - CharacterEval（中文角色）
  - 非 CharacterEval 中文
  - 非 CharacterEval 英文

子集划分依据 ``data/agentic/rebuilt_200_mixed_zh_en_agentic.jsonl`` 中
的 ``id`` 字段和 ``character_system_prompt`` 语言。

用法::

    # 全量 + 4 个子集（默认）
    python scripts/temp/build_agentic_leaderboard_csv.py \\
        --dir results/benchmark_agentic \\
        --output results/paper_exps/rq7/Leaderboard-Agentic.csv

    # 仅输出指定子集
    python scripts/temp/build_agentic_leaderboard_csv.py \\
        --data-file data/agentic/rebuilt_200_mixed_zh_en_agentic.jsonl \\
        --subset charactereval

子集输出文件名自动加 ``-subsec-<后缀>`` 后缀：
  - charactereval → ``-subsec-CE``
  - non_ce_zh    → ``-subsec-NonCE-ZH``
  - non_ce_en    → ``-subsec-NonCE-EN``

映射规则：
  - ``<dir>/<model_name>/leaderboard.json`` + ``<dir>/<model_name>/target_default/score.json``
  - 目录名中 ``@`` 前的部分作为 CSV 的模型名

注释/取消注释 COLUMNS 列表中的条目即可控制 CSV 输出哪些列。
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]

SUBSET_SUFFIX_MAP: dict[str, str] = {
    "charactereval": "-subsec-CE",
    "non_ce": "-subsec-NonCE",
    "hard50": "-subsec-Hard50",
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NoLimitRow:
    """Agentic leaderboard 行数据。"""

    macro_score: float
    micro_score: float
    overall_macro: float
    overall_micro: float
    pass_at_covered: float
    covered_rate: float
    completed_todos: int
    covered_todos: int
    total_todos: int

    missing_records: int
    error_records: int
    zero_todo_records: int
    fallback_records: int

    cc_macro_score: float
    cc_micro_score: float
    cc_completion_rate: float

    stm_macro_score: float
    stm_micro_score: float
    stm_completion_rate: float

    diversity_macro: float
    language_quality_macro: float
    length_macro: float
    lq_evaluations: int
    lq_failed_evaluations: int

    total_dialogue_turns: int
    avg_turns: float
    turns_min: int
    turns_max: int
    turns_median: float
    turns_p90: float
    turns_mean: float

    status_completed: int
    status_failed: int
    status_abandoned: int

    tool_intents: int
    tool_succeeded: int
    tool_pass_at_1: float
    tool_intent_pass_at_1: float
    tool_intent_pass_at_2: float
    avg_tool_calls: float


# ---------------------------------------------------------------------------
# Column definitions: (header, formatter)
# ---------------------------------------------------------------------------


def _fmt_comp_cov_total(row: NoLimitRow) -> str:
    return f"{row.completed_todos}/{row.covered_todos}/{row.total_todos}"


def _fmt_status(row: NoLimitRow) -> str:
    return f"{row.status_completed}/{row.status_failed}/{row.status_abandoned}"


OVERALL_WEIGHTS = {
    "cc": 0.45,
    "stm": 0.05,
    "diversity": 0.1,
    "lq": 0.25,
    "length": 0.15,
}


def _fmt_overall(row: NoLimitRow) -> str:
    overall = (
        OVERALL_WEIGHTS["cc"] * row.cc_macro_score
        + OVERALL_WEIGHTS["stm"] * row.stm_macro_score
        + OVERALL_WEIGHTS["diversity"] * row.diversity_macro * 100
        + OVERALL_WEIGHTS["lq"] * row.language_quality_macro * 100
        + OVERALL_WEIGHTS["length"] * row.length_macro * 100
    )
    return str(round(overall, 2))


COLUMNS: list[tuple[str, Callable[[NoLimitRow], str]]] = [
    ("Overall(Macro)", lambda r: str(r.overall_macro)),
    ("Overall(Micro)", lambda r: str(r.overall_micro)),
    ("Pass@Covered", lambda r: str(r.pass_at_covered)),
    ("Covered Rate", lambda r: str(r.covered_rate)),
    ("Completed/Covered/Total", _fmt_comp_cov_total),
    ("Error", lambda r: str(r.error_records)),
    ("CC(Macro)", lambda r: str(r.cc_macro_score)),
    ("STM(Macro)", lambda r: str(r.stm_macro_score)),
    ("Diversity", lambda r: str(round(r.diversity_macro * 100, 2))),
    ("LangQuality", lambda r: str(round(r.language_quality_macro * 100, 2))),
    ("Length", lambda r: str(round(r.length_macro * 100, 2))),
    ("LQ Evals", lambda r: str(r.lq_evaluations)),
    ("LQ Failed", lambda r: str(r.lq_failed_evaluations)),
    ("Avg Turns", lambda r: str(r.avg_turns)),
    ("Total Turns", lambda r: str(r.total_dialogue_turns)),
    ("Turns Median", lambda r: str(r.turns_median)),
    ("Turns P90", lambda r: str(r.turns_p90)),
    ("Turns Mean", lambda r: str(r.turns_mean)),
    ("Status(Comp/Failed/Abandoned)", _fmt_status),
    ("Tool Intents", lambda r: str(r.tool_intents)),
    ("Tool Avg/Case", lambda r: str(r.avg_tool_calls)),
    ("Case Pass@1", lambda r: str(r.tool_pass_at_1)),
    ("Intent Pass@1", lambda r: str(r.tool_intent_pass_at_1)),
    ("Intent Pass@2", lambda r: str(r.tool_intent_pass_at_2)),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _percentile(data: list[float], pct: float) -> float:
    if not data:
        return 0.0
    sorted_data = sorted(data)
    n = len(sorted_data)
    k = pct * (n - 1)
    lo = int(k)
    hi = min(lo + 1, n - 1)
    frac = k - lo
    return round(sorted_data[lo] + frac * (sorted_data[hi] - sorted_data[lo]), 1)



# ---------------------------------------------------------------------------
# Hard-50 subset
# ---------------------------------------------------------------------------


def _compute_hard50_ids(root: Path, top_k: int = 50) -> set[str]:
    """扫描所有模型的 score.json，按 test_id 聚合平均分，取最低 top_k 个。

    Args:
        root: benchmark_agentic 目录。
        top_k: 取最低的 N 个 case。

    Returns:
        test_id 集合。
    """
    case_scores: dict[str, list[float]] = {}

    if not root.is_dir():
        return set()

    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        score_path = entry / "target_default" / "score.json"
        if not score_path.exists():
            continue
        try:
            data = _load_json(score_path)
        except Exception:
            continue
        for c in data.get("cases", []):
            tid = c.get("test_id", "")
            score = float(c.get("score", 0.0))
            case_scores.setdefault(tid, []).append(score)

    avg_scores = [
        (tid, sum(scores) / len(scores)) for tid, scores in case_scores.items()
    ]
    avg_scores.sort(key=lambda x: x[1])

    hard_ids = {tid for tid, _ in avg_scores[:top_k]}

    print(
        f"  Hard-{top_k} subset: {len(hard_ids)} test IDs "
        f"(score range {avg_scores[0][1]:.1f} ~ {avg_scores[min(top_k, len(avg_scores))-1][1]:.1f})",
        file=sys.stderr,
    )

    return hard_ids


# ---------------------------------------------------------------------------
# Subset loading
# ---------------------------------------------------------------------------


_CE_PREFIX = "mt_charactereval_"


def _load_subsets_from_dir(root: Path) -> dict[str, set[str]]:
    """从 benchmark 目录的 score.json 构建 CE/NonCE 子集。

    直接用 test_id 前缀区分：``mt_charactereval_`` → CE，其余 → NonCE。
    只需读取第一个可用 score.json 即可获得全集 test_id。

    Returns:
        {"charactereval": set, "non_ce": set}
    """
    ce_ids: set[str] = set()
    non_ce_ids: set[str] = set()

    if root.is_dir():
        for entry in sorted(root.iterdir()):
            if not entry.is_dir():
                continue
            score_path = entry / "target_default" / "score.json"
            if not score_path.exists():
                continue
            try:
                data = _load_json(score_path)
            except Exception:
                continue
            for c in data.get("cases", []):
                tid = str(c.get("test_id", ""))
                if tid.startswith(_CE_PREFIX):
                    ce_ids.add(tid)
                else:
                    non_ce_ids.add(tid)
            break

    print(f"  Subset 'charactereval': {len(ce_ids)} test IDs", file=sys.stderr)
    print(f"  Subset 'non_ce': {len(non_ce_ids)} test IDs", file=sys.stderr)
    return {"charactereval": ce_ids, "non_ce": non_ce_ids}


# ---------------------------------------------------------------------------
# Cases stats (from score.json cases[])
# ---------------------------------------------------------------------------


def _compute_cases_stats(cases: list[dict[str, Any]]) -> dict[str, Any]:
    turns_list = [int(c.get("turns", 0)) // 2 for c in cases]

    turns_min = min(turns_list) if turns_list else 0
    turns_max = max(turns_list) if turns_list else 0
    turns_median = round(statistics.median(turns_list), 1) if turns_list else 0.0
    turns_p90 = _percentile(turns_list, 0.9) if turns_list else 0.0
    turns_mean = round(statistics.mean(turns_list), 1) if turns_list else 0.0
    total_dialogue_turns = sum(turns_list)

    status_completed = sum(
        int(c.get("status_counts", {}).get("completed", 0)) for c in cases
    )
    status_failed = sum(int(c.get("status_counts", {}).get("failed", 0)) for c in cases)
    status_abandoned = sum(
        int(c.get("status_counts", {}).get("abandoned", 0)) for c in cases
    )

    return {
        "turns_min": turns_min,
        "turns_max": turns_max,
        "turns_median": turns_median,
        "turns_p90": turns_p90,
        "turns_mean": turns_mean,
        "total_dialogue_turns": total_dialogue_turns,
        "status_completed": status_completed,
        "status_failed": status_failed,
        "status_abandoned": status_abandoned,
    }


# ---------------------------------------------------------------------------
# Extract row from score.json (per-subset)
# ---------------------------------------------------------------------------


def _extract_seat_name(name: str) -> str:
    return name.split("@", 1)[0]


def _extract_subset_row(
    score_data: dict[str, Any],
    subset_ids: set[str] | None = None,
) -> NoLimitRow:
    """从 score.json 的 cases[] 按 subset_ids 过滤后重新聚合。

    Args:
        score_data: score.json 的完整数据。
        subset_ids: 需要包含的 test_id 集合。None 表示全量。
    """
    all_cases: list[dict[str, Any]] = score_data.get("cases", [])
    summary: dict[str, Any] = score_data.get("summary", {})

    if subset_ids is not None:
        cases = [c for c in all_cases if c.get("test_id") in subset_ids]
    else:
        cases = list(all_cases)

    # 只统计 ok=True 的 case（error case 的分数/轮数不可靠），与
    # agentic_leaderboard.py 口径一致。
    ok_cases = [c for c in cases if c.get("ok")]
    n_ok = len(ok_cases) or 1

    scores = [float(c.get("score", 0.0)) for c in ok_cases]
    macro_score = round(sum(scores) / n_ok, 2)

    sum_completed = sum(int(c.get("completed", 0)) for c in ok_cases)
    sum_total = sum(int(c.get("total", 0)) for c in ok_cases)
    micro_score = round(sum_completed / sum_total * 100.0, 2) if sum_total else 0.0

    # covered_todos = total - pending - missing per case (only ok cases)
    covered_todos = 0
    for c in ok_cases:
        sc = c.get("status_counts") or {}
        pending = int(sc.get("pending") or 0)
        missing = int(sc.get("missing") or 0)
        covered_todos += int(c.get("total") or 0) - pending - missing
    completed_todos = sum_completed
    total_todos = sum(int(c.get("total", 0)) for c in cases)

    pass_at_covered = (
        round(completed_todos / covered_todos * 100.0, 2) if covered_todos else 0.0
    )
    covered_rate = round(covered_todos / total_todos * 100.0, 2) if total_todos else 0.0

    # --- 数据质量 ---
    error_records = sum(1 for c in cases if c.get("error"))
    missing_records = int(summary.get("missing_records", 0))
    zero_todo_records = int(summary.get("zero_todo_records", 0))
    fallback_records = int(summary.get("fallback_records", 0))

    # --- 分项得分: CC ---
    cc_scores: list[float] = []
    cc_completed_sum = 0
    cc_total_sum = 0
    for c in ok_cases:
        sb = c.get("score_breakdown") or {}
        cc = sb.get("roleplay_consistency")
        if isinstance(cc, dict) and cc.get("total"):
            cc_scores.append(float(cc.get("score", 0.0)))
            cc_completed_sum += int(cc.get("completed", 0))
            cc_total_sum += int(cc.get("total", 0))

    cc_macro_score = round(sum(cc_scores) / len(cc_scores), 2) if cc_scores else 0.0
    cc_micro_score = (
        round(cc_completed_sum / cc_total_sum * 100.0, 2) if cc_total_sum else 0.0
    )
    cc_completion_rate = (
        round(cc_completed_sum / cc_total_sum * 100.0, 2) if cc_total_sum else 0.0
    )

    # --- 分项得分: STM ---
    stm_scores: list[float] = []
    stm_completed_sum = 0
    stm_total_sum = 0
    for c in ok_cases:
        sb = c.get("score_breakdown") or {}
        stm = sb.get("short_term_memory")
        if isinstance(stm, dict) and stm.get("total"):
            stm_scores.append(float(stm.get("score", 0.0)))
            stm_completed_sum += int(stm.get("completed", 0))
            stm_total_sum += int(stm.get("total", 0))

    stm_macro_score = round(sum(stm_scores) / len(stm_scores), 2) if stm_scores else 0.0
    stm_micro_score = (
        round(stm_completed_sum / stm_total_sum * 100.0, 2) if stm_total_sum else 0.0
    )
    stm_completion_rate = (
        round(stm_completed_sum / stm_total_sum * 100.0, 2) if stm_total_sum else 0.0
    )

    # --- 语言质量 ---
    # 语言质量均值在 summary 中统计了全部 case（含 error，因为 error 前的轮次
    # 也有 LQ 分值），与 agentic_scoring.py / leaderboard.json 口径一致。
    # None 值默认 1.0（与 agentic_scoring.py 保持一致）。
    diversity_means = [
        float(c["diversity_mean"]) if c.get("diversity_mean") is not None else 1.0
        for c in cases
    ]
    lq_means = [
        (
            float(c["language_quality_mean"])
            if c.get("language_quality_mean") is not None
            else 1.0
        )
        for c in cases
    ]
    length_means = [
        float(c["length_mean"]) if c.get("length_mean") is not None else 1.0
        for c in cases
    ]
    diversity_macro = (
        round(sum(diversity_means) / len(diversity_means), 4)
        if diversity_means
        else 0.0
    )
    language_quality_macro = (
        round(sum(lq_means) / len(lq_means), 4) if lq_means else 0.0
    )
    length_macro = (
        round(sum(length_means) / len(length_means), 4) if length_means else 0.0
    )

    lq_evaluations = sum(int(c.get("language_quality_evaluations", 0)) for c in cases)
    lq_failed_evaluations = int(
        summary.get("language_quality", {}).get("lq_failed_evaluations", 0)
    )

    # --- Overall 加权得分 ---
    w = OVERALL_WEIGHTS
    overall_macro = round(
        w["cc"] * cc_macro_score
        + w["stm"] * stm_macro_score
        + w["diversity"] * diversity_macro * 100
        + w["lq"] * language_quality_macro * 100
        + w["length"] * length_macro * 100,
        2,
    )
    overall_micro = round(
        w["cc"] * cc_micro_score
        + w["stm"] * stm_micro_score
        + w["diversity"] * diversity_macro * 100
        + w["lq"] * language_quality_macro * 100
        + w["length"] * length_macro * 100,
        2,
    )

    # --- 轮数分布 ---
    total_turns_lq = sum(int(c.get("language_quality_turn_count", 0)) for c in ok_cases)
    avg_turns = round(total_turns_lq / len(ok_cases), 1) if ok_cases else 0.0

    # --- Tool call 统计 ---
    tool_intents = sum(
        int(c.get("tool_call_stats", {}).get("total_intents", 0)) for c in ok_cases
    )
    tool_succeeded = sum(
        int(c.get("tool_call_stats", {}).get("succeeded_intents", 0)) for c in ok_cases
    )
    tool_pass_at_1_cases = sum(
        1 for c in ok_cases if int(c.get("tool_call_stats", {}).get("max_attempts", 0)) <= 1
    )
    tool_pass_at_1 = round(tool_pass_at_1_cases / len(ok_cases) * 100, 2) if ok_cases else 0.0

    intent_pass_at_1_total = 0
    intent_pass_at_2_total = 0
    for c in ok_cases:
        for _, attempts in c.get("tool_call_stats", {}).get("intent_attempts", []):
            if int(attempts) <= 1:
                intent_pass_at_1_total += 1
            if int(attempts) <= 2:
                intent_pass_at_2_total += 1
    tool_intent_pass_at_1 = round(intent_pass_at_1_total / tool_intents * 100, 2) if tool_intents else 0.0
    tool_intent_pass_at_2 = round(intent_pass_at_2_total / tool_intents * 100, 2) if tool_intents else 0.0
    avg_tool_calls = round(tool_intents / len(ok_cases), 1) if ok_cases else 0.0

    # --- cases[] 统计 ---
    stats = _compute_cases_stats(ok_cases)

    return NoLimitRow(
        macro_score=macro_score,
        micro_score=micro_score,
        overall_macro=overall_macro,
        overall_micro=overall_micro,
        pass_at_covered=pass_at_covered,
        covered_rate=covered_rate,
        completed_todos=completed_todos,
        covered_todos=covered_todos,
        total_todos=total_todos,
        missing_records=missing_records,
        error_records=error_records,
        zero_todo_records=zero_todo_records,
        fallback_records=fallback_records,
        cc_macro_score=cc_macro_score,
        cc_micro_score=cc_micro_score,
        cc_completion_rate=cc_completion_rate,
        stm_macro_score=stm_macro_score,
        stm_micro_score=stm_micro_score,
        stm_completion_rate=stm_completion_rate,
        diversity_macro=diversity_macro,
        language_quality_macro=language_quality_macro,
        length_macro=length_macro,
        lq_evaluations=lq_evaluations,
        lq_failed_evaluations=lq_failed_evaluations,
        total_dialogue_turns=stats["total_dialogue_turns"],
        avg_turns=avg_turns,
        turns_min=stats["turns_min"],
        turns_max=stats["turns_max"],
        turns_median=stats["turns_median"],
        turns_p90=stats["turns_p90"],
        turns_mean=stats["turns_mean"],
        status_completed=stats["status_completed"],
        status_failed=stats["status_failed"],
        status_abandoned=stats["status_abandoned"],
        tool_intents=tool_intents,
        tool_succeeded=tool_succeeded,
        tool_pass_at_1=tool_pass_at_1,
        tool_intent_pass_at_1=tool_intent_pass_at_1,
        tool_intent_pass_at_2=tool_intent_pass_at_2,
        avg_tool_calls=avg_tool_calls,
    )


# ---------------------------------------------------------------------------
# Directory scanning
# ---------------------------------------------------------------------------


def _scan_dir(
    root: Path,
    subsets: dict[str, set[str]] | None = None,
) -> tuple[dict[str, NoLimitRow], dict[str, dict[str, NoLimitRow]] | None]:
    """扫描目录并生成排行榜行。

    Returns:
        (full_rows, subset_rows_map)
        full_rows: 模型名 → 全量行
        subset_rows_map: 子集key → {模型名 → 子集行}，subsets 为 None 时返回 None
    """
    full_rows: dict[str, NoLimitRow] = {}
    subset_rows_map: dict[str, dict[str, NoLimitRow]] | None = (
        {k: {} for k in SUBSET_SUFFIX_MAP} if subsets else None
    )

    if not root.is_dir():
        return full_rows, subset_rows_map

    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        score_path = entry / "target_default" / "score.json"
        if not score_path.exists():
            continue
        try:
            score_data = _load_json(score_path)
            model_name = _extract_seat_name(entry.name)

            full_rows[model_name] = _extract_subset_row(score_data, subset_ids=None)

            if subsets is not None and subset_rows_map is not None:
                for subset_key, subset_ids in subsets.items():
                    row = _extract_subset_row(score_data, subset_ids=subset_ids)
                    subset_rows_map[subset_key][model_name] = row
        except Exception as exc:
            print(f"[WARN] failed to load {score_path}: {exc}", file=sys.stderr)

    return full_rows, subset_rows_map


# ---------------------------------------------------------------------------
# CSV output
# ---------------------------------------------------------------------------


def _write_csv(
    output_path: Path,
    rows: dict[str, NoLimitRow],
) -> None:
    headers = [h for h, _ in COLUMNS]
    formatters = [fmt for _, fmt in COLUMNS]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["模型"] + headers)
        for model_key in sorted(rows):
            row = rows[model_key]
            writer.writerow([model_key] + [fmt(row) for fmt in formatters])

    print(f"CSV written to: {output_path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build agentic leaderboard CSV from benchmark run directories.",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=ROOT / "results/benchmark_agentic",
        help="Directory containing benchmark runs (each subdir = one model).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "results/paper_exps/full-leaderboard/Leaderboard-Agentic.csv",
        help="Output CSV path (full-set).",
    )
    args = parser.parse_args()

    # 加载 CE/NonCE 子集（直接用 test_id 前缀区分）
    print(f"Loading CE/NonCE subsets from {args.dir} ...", file=sys.stderr)
    subsets = _load_subsets_from_dir(args.dir)

    # 计算 hard50 子集
    print(f"Computing Hard-50 subset from {args.dir} ...", file=sys.stderr)
    subsets["hard50"] = _compute_hard50_ids(args.dir, top_k=50)

    data, subset_map = _scan_dir(args.dir, subsets=subsets)

    _write_csv(args.output, data)
    print(f"Models total: {len(data)}")

    if subset_map is not None:
        stem = args.output.stem
        ext = "".join(args.output.suffixes) or ".csv"
        for subset_key, suffix in SUBSET_SUFFIX_MAP.items():
            sub_path = args.output.with_name(f"{stem}{suffix}{ext}")
            _write_csv(sub_path, subset_map[subset_key])
            print(f"Models total ({subset_key}): {len(subset_map[subset_key])}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
