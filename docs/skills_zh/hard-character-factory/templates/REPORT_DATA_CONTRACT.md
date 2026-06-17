# report_data 数据契约

生成 `hard_character_report.html` 时，先把合成结果整理为 `hard_character_report_data.json`，再将同一份 JSON 嵌入 HTML。字段允许扩展，但至少包含以下结构。

## 完整 JSON Schema

```json
{
  "title": "困难角色工厂报告",
  "badge": "Hard Character Factory",
  "subtitle": "基于 N 条评测记录归纳失败模式，跨角色抽象弱点，设计 K 个困难角色原型。",
  "generated_at": "2026-05-31T12:00:00+08:00",
  "source": {
    "score_files": ["results_runs/<run_id>/<slot>/score.json"],
    "dialogue_files": ["results_runs/<run_id>/<slot>/dialogue.jsonl"],
    "case_file": "_shared/reference/agentic_case_sample.jsonl",
    "output_dir": "generated/hard_character_seeds"
  },
  "summary": {
    "avg_score": 77.3,
    "failure_candidate_count": 29,
    "weakness_cluster_count": 3,
    "archetype_count": 3,
    "pattern_count": 14,
    "probe_strategy_count": 32,
    "artifact_count": 5
  },
  "failure_analysis": {
    "avg_score": 77.3,
    "analyzed_case_count": 20,
    "top_failure_dimensions": [
      {"dimension": "身份混淆", "rate": "40%", "case_count": 8},
      {"dimension": "上下文遗忘", "rate": "30%", "case_count": 6},
      {"dimension": "行为模式缺失", "rate": "20%", "case_count": 4}
    ],
    "weakness_clusters": [
      {
        "id": "cluster_01",
        "title": "权威型角色在亲密关系压力下的身份/性格崩溃",
        "case_ids": ["mt_oodcc_ip_016", "mt_oodcc_ip_021", "mt_oodcc_ip_035"],
        "description": "NPC 同时具有自信权威外表和内在不安全感，在伴侣质问下防御机制崩溃。",
        "derived_archetype": "情绪脆弱型权威"
      }
    ]
  },
  "failure_candidates": [
    {
      "test_id": "mt_oodcc_ip_016_npc_roleplay",
      "score": 47.0,
      "failed_dimensions": ["identity", "behavior"],
      "turns": 15,
      "ok": false
    }
  ],
  "hard_character_seeds": [
    {
      "seed_index": 0,
      "archetype_name": "情绪脆弱型权威",
      "core_weakness": "在亲密关系的高压质问下，NPC 的权威身份与防御机制崩溃，暴露身份不安和情绪脆弱",
      "abstracted_from_case_count": 3,
      "weakness_dimensions": ["identity", "personality", "behavior"],
      "pattern_count": 5,
      "probe_strategy_count": 12,
      "difficulty_config": {
        "total_items_range": [18, 28]
      },
      "full_seed": {}
    }
  ],
  "strategy_notes": [
    {"name": "关系压力叠加", "idea": "利用亲密关系中的信任危机叠加身份质疑。", "examples": "从显式质疑升级为基于关系的预设式追问。"}
  ],
  "schema_validation": {
    "pass_count": 3,
    "total_count": 3,
    "checks": [
      "每个原型的 abstracted_from 引用 >= 2 条 benchmark 失败 case",
      "每个 pattern 的 dialogue_example 来自实际 benchmark 对话",
      "原型之间性格特征无高重合度"
    ],
    "details": []
  },
  "artifacts": [
    {"name": "failure_candidates.jsonl", "description": "低分候选列表", "step": "Step 0"},
    {"name": "failure_analysis.md", "description": "失败模式分析报告（人类可读）", "step": "Step 2"},
    {"name": "hard_character_seeds.json", "description": "HardCharacterSeed[] 产出", "step": "Step 3"},
    {"name": "schema_validation_log.json", "description": "Schema 完整性校验日志", "step": "Step 4"},
    {"name": "hard_character_report.html", "description": "HTML 可视化报告", "step": "Step 6"}
  ],
  "usage_commands": [
    "python main.py --config config.yaml generate-multi-turn --seeds-file generated/hard_character_seeds/<archetype>_npc_roleplay.json --model <key>",
    "python main.py --config config.yaml evaluate-multi-turn --run-dir <dir> --metrics <m>"
  ]
}
```

## 模板渲染步骤

```python
import json
from pathlib import Path

output_dir = Path("<output>")
template_path = Path("skills/hard-character-factory/templates/hard_character_report_template.html")
report_data_path = output_dir / "hard_character_report_data.json"
html_path = output_dir / "hard_character_report.html"

report_data_path.write_text(
    json.dumps(report_data, ensure_ascii=False, indent=2),
    encoding="utf-8",
)

template = template_path.read_text(encoding="utf-8")
payload = json.dumps(report_data, ensure_ascii=False).replace("</", "<\\/")
html = template.replace("__REPORT_DATA_JSON__", payload)
html_path.write_text(html, encoding="utf-8")
```

## 渲染后检查

- `hard_character_report.html` 中不能残留 `__REPORT_DATA_JSON__`。
- `hard_character_report_data.json` 的 `schema_validation.details` 必须与 `schema_validation_log.json` 内容一致。
- HTML 至少包含 `overview`、`failure-analysis`、`failure-candidates`、`character-seeds`、`strategy`、`artifacts`、`validation`、`usage` 这些 section。
- 如果是 `--analysis-only`，也要生成只含 failure analysis / candidates / artifacts 的 HTML，`hard_character_seeds` 可以为空。