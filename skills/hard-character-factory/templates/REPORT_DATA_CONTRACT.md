# report_data Contract

When generating `hard_character_report.html`, first organize the synthesis result as `hard_character_report_data.json`, then embed the same JSON into the HTML. Fields may be extended, but the following structure is required at minimum.

## Complete JSON Schema

```json
{
  "title": "Hard Character Factory Report",
  "badge": "Hard Character Factory",
  "subtitle": "Summarized failure patterns from N evaluation records, abstracted weaknesses across characters, and designed K hard character archetypes.",
  "generated_at": "2026-05-31T12:00:00+08:00",
  "source": {
    "score_files": ["results_runs/<run_id>/<slot>/score.json"],
    "dialogue_files": ["results_runs/<run_id>/<slot>/dialogue.jsonl"],
    "case_file": "skills/_shared/reference/agentic_case_sample.jsonl",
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
      {"dimension": "identity confusion", "rate": "40%", "case_count": 8},
      {"dimension": "context forgetting", "rate": "30%", "case_count": 6},
      {"dimension": "behavior pattern missing", "rate": "20%", "case_count": 4}
    ],
    "weakness_clusters": [
      {
        "id": "cluster_01",
        "title": "Authority characters collapse under intimate relationship pressure",
        "case_ids": ["mt_oodcc_ip_016", "mt_oodcc_ip_021", "mt_oodcc_ip_035"],
        "description": "The roleplay character combines a confident authority exterior with inner insecurity and collapses when questioned by a partner.",
        "derived_archetype": "Emotionally Fragile Authority"
      }
    ]
  },
  "failure_candidates": [
    {
      "test_id": "mt_oodcc_ip_016_roleplay",
      "score": 47.0,
      "failed_dimensions": ["identity", "behavior"],
      "turns": 15,
      "ok": false
    }
  ],
  "hard_character_seeds": [
    {
      "seed_index": 0,
      "archetype_name": "Emotionally Fragile Authority",
      "core_weakness": "Under high-pressure questioning in an intimate relationship, the roleplay character's authority identity and defense mechanisms collapse, exposing insecurity and emotional fragility.",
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
    {
      "name": "Stacked relationship pressure",
      "idea": "Use a trust crisis inside an intimate relationship to amplify identity challenges.",
      "examples": "Escalate from explicit doubt to relationship-based presuppositional questions."
    }
  ],
  "schema_validation": {
    "pass_count": 3,
    "total_count": 3,
    "checks": [
      "Each archetype's abstracted_from cites at least two benchmark failure cases",
      "Each pattern's dialogue_example comes from an actual benchmark dialogue",
      "Archetypes do not have highly overlapping personality traits"
    ],
    "details": []
  },
  "artifacts": [
    {"name": "failure_candidates.jsonl", "description": "Low-score candidate list", "step": "Step 0"},
    {"name": "failure_analysis.md", "description": "Human-readable failure analysis report", "step": "Step 2"},
    {"name": "hard_character_seeds.json", "description": "HardCharacterSeed[] output", "step": "Step 3"},
    {"name": "schema_validation_log.json", "description": "Schema integrity validation log", "step": "Step 4"},
    {"name": "hard_character_report.html", "description": "HTML visualization report", "step": "Step 6"}
  ],
  "usage_commands": [
    "python main.py --config config.yaml generate-multi-turn --seeds-file generated/hard_character_seeds/<archetype>_roleplay.json --model <key>",
    "python main.py --config config.yaml evaluate-multi-turn --run-dir <dir> --metrics <m>"
  ]
}
```

## Rendering Steps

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

## Post-Render Checks

- `hard_character_report.html` must not contain `__REPORT_DATA_JSON__`.
- `hard_character_report_data.json.schema_validation.details` must match `schema_validation_log.json`.
- HTML must contain at least the `overview`, `failure-analysis`, `failure-candidates`, `character-seeds`, `strategies`, `artifacts`, `validation`, and `usage` sections.
- In `--analysis-only` mode, still generate an HTML report with failure analysis, candidates, and artifacts; `hard_character_seeds` may be empty.
