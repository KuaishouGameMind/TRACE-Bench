#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    from src.core.config_loader import load_config
    from src.core.log import setup_logging
    from src.core.validator import ConfigValidator
    from src.runner import BenchmarkRunner

    parser = argparse.ArgumentParser(description="TRACE BENCH: Task-driven Roleplay Agentic Checklist Evaluation")
    parser.add_argument("--config", default="config.yaml", help="Path to config YAML file")
    sub = parser.add_subparsers(dest="command", required=True)

    p_gen = sub.add_parser(
        "generate-agentic-multi-turn",
        help="Generate Agentic User multi-turn dialogue.jsonl",
    )
    p_gen.add_argument("--output", required=True, help="JSON/JSONL output path")
    p_gen.add_argument("--cases-file", default=None, help="Agentic cases JSONL file or directory")
    p_gen.add_argument("--max-turns", type=int, default=None, help="Only effective with --agentic-max-turns")
    p_gen.add_argument(
        "--agentic-max-turns",
        dest="agentic_no_max_turns",
        action="store_false",
        default=True,
        help="Use --max-turns / config turn limit; default: end via finish_conversation",
    )
    p_gen.add_argument("--categories", default=None, help="Comma-separated category filter")
    p_gen.add_argument("--sources", default=None, help="Comma-separated source filter")
    p_gen.add_argument("--sample", type=int, default=None)
    p_gen.add_argument("--seed", type=int, default=None)
    p_gen.add_argument("--test-ids", default=None, help="Comma-separated test_id whitelist")
    p_gen.add_argument(
        "--user-style",
        default=None,
        help="Override user_system_prompt speaking style: style_id, random, or original",
    )
    p_gen.add_argument("--user-style-seed", type=int, default=None)

    p_score = sub.add_parser(
        "evaluate-agentic",
        help="Score Agentic dialogue.jsonl by todo completion",
    )
    p_score.add_argument("--responses", required=True, help="dialogue.jsonl/.json")
    p_score.add_argument("--output", required=True, help="score.json output path")
    p_score.add_argument(
        "--cases-file",
        default="data/agentic/agentic_200.jsonl",
        help="Agentic cases JSONL for reporting missing test_ids",
    )
    p_score.add_argument("--skip-lq", action="store_true", help="Skip language quality evaluation, directly recompute score.json")
    p_score.add_argument("--lq-raw-log", default=None, metavar="PATH")

    p_lq = sub.add_parser(
        "evaluate-language-quality",
        help="Evaluate Agentic dialogue.jsonl and write back metadata.language_quality",
    )
    p_lq.add_argument("--responses", required=True, help="dialogue.jsonl")
    p_lq.add_argument("--no-length", action="store_true", help="Skip per-turn length evaluation")
    p_lq.add_argument("--no-diversity", action="store_true", help="Skip diversity evaluation")
    p_lq.add_argument("--no-llm", action="store_true", help="Skip LLM language_quality evaluation")
    p_lq.add_argument("--low-threshold", type=float, default=None)
    p_lq.add_argument("--high-threshold", type=float, default=None)
    p_lq.add_argument("--similarity-threshold", type=float, default=None)
    p_lq.add_argument("--raw-log", default=None, metavar="PATH")
    p_lq.add_argument("--rebuild", action="store_true", help="Rebuild score, HTML, and leaderboard")
    p_lq.add_argument("--cases-file", default="data/agentic/agentic_200.jsonl")

    p_html = sub.add_parser("render-agentic-html", help="Render Agentic dialogue as HTML view")
    p_html.add_argument("--responses", required=True, help="dialogue.jsonl/.json")
    p_html.add_argument("--output-dir", required=True, help="HTML output directory")

    p_lb = sub.add_parser("agentic-leaderboard", help="Aggregate roleplay character score.json entries into leaderboard")
    p_lb.add_argument("--run-dir", required=True, help="Run directory containing target/score.json")
    p_lb.add_argument("--output", required=True, help="leaderboard.md output path")

    p_evolve = sub.add_parser("evolve-agentic", help="Evolve Agentic cases from completed benchmark runs")
    p_evolve.add_argument("--cases-file", required=True, help="Parent Agentic cases JSONL")
    p_evolve.add_argument("--output-dir", required=True, help="Output directory for evolved dataset")
    p_evolve.add_argument("--run-dir", action="append", default=[], help="Benchmark run directory; can be repeated")
    p_evolve.add_argument("--source-dir", default=None, help="Directory containing benchmark run subdirectories")
    p_evolve.add_argument("--responses", action="append", default=[], help="Direct dialogue.jsonl path; can be repeated")
    p_evolve.add_argument("--score", action="append", default=[], help="Direct score.json path; can be repeated")
    p_evolve.add_argument("--evolution-id", default=None, help="Stable ID for this evolution run")
    p_evolve.add_argument("--parent-dataset", default=None, help="Parent dataset label for lineage")
    p_evolve.add_argument("--sample-cases", type=int, default=None, help="Debug: only process first N cases")
    p_evolve.add_argument("--workers", type=int, default=None, help="Concurrent evolution extraction workers")
    p_evolve.add_argument("--dry-run", action="store_true", help="Collect signals and write report without calling a model")

    p_validate_evolved = sub.add_parser("validate-evolved-data", help="Validate evolved Agentic dataset files")
    p_validate_evolved.add_argument("--cases-file", required=True, help="Evolved cases JSONL")
    p_validate_evolved.add_argument("--manifest", default=None, help="Optional manifest.json")

    p_run = sub.add_parser("run-agentic", help="One-stop run Agentic benchmark")
    p_run.add_argument("--output-dir", default="results", help="Output root directory")
    p_run.add_argument("--run-id", default=None, help="Run directory name; defaults to UTC timestamp")
    p_run.add_argument("--cases-file", default=None, help="Agentic cases JSONL file or directory")
    p_run.add_argument("--max-turns", type=int, default=None, help="Only effective with --agentic-max-turns")
    p_run.add_argument(
        "--agentic-max-turns",
        dest="agentic_no_max_turns",
        action="store_false",
        default=True,
        help="Use --max-turns / config turn limit; default: end via finish_conversation",
    )
    p_run.add_argument("--user-style", default=None)
    p_run.add_argument("--user-style-seed", type=int, default=None)
    p_run.add_argument("--categories", default=None, help="Comma-separated category filter")
    p_run.add_argument("--sources", default=None, help="Comma-separated source filter")
    p_run.add_argument("--sample", type=int, default=None)
    p_run.add_argument("--seed", type=int, default=None)
    p_run.add_argument("--test-ids", default=None, help="Comma-separated test_id whitelist")
    p_run.add_argument("--skip-html", action="store_true", help="Skip HTML view rendering")
    p_run.add_argument("--skip-leaderboard", action="store_true", help="Skip leaderboard aggregation")

    p_validate = sub.add_parser("validate-config", help="Validate config and data")
    p_validate.add_argument(
        "--skip-endpoint-check",
        action="store_true",
        help="Only structural/data validation, skip model endpoint connectivity check",
    )

    args = parser.parse_args()
    cfg_path = str(Path(args.config).resolve())
    config = load_config(cfg_path)
    setup_logging(config)

    def data_overrides(ns: argparse.Namespace) -> dict[str, object]:
        d: dict[str, object] = {}
        if getattr(ns, "cases_file", None):
            raw_cases = str(getattr(ns, "cases_file"))
            d["agentic_cases_path"] = [x.strip() for x in raw_cases.split(",") if x.strip()]
        if getattr(ns, "categories", None):
            d["categories"] = [x.strip() for x in ns.categories.split(",") if x.strip()]
        if getattr(ns, "sources", None):
            d["sources"] = [x.strip() for x in ns.sources.split(",") if x.strip()]
        if getattr(ns, "sample", None) is not None:
            d["sample"] = ns.sample
        if getattr(ns, "seed", None) is not None:
            d["seed"] = ns.seed
        if getattr(ns, "max_turns", None) is not None:
            d["max_turns"] = ns.max_turns
        if getattr(ns, "test_ids", None):
            d["test_ids"] = [x.strip() for x in ns.test_ids.split(",") if x.strip()]
        return d

    if args.command == "validate-config":
        validator = ConfigValidator()
        errs = validator.validate(cfg_path)
        if errs:
            for err in errs:
                print(err, file=sys.stderr)
            sys.exit(1)
        if not getattr(args, "skip_endpoint_check", False):
            rows, endpoint_errors = validator.endpoint_diagnostics(cfg_path)
            for row in rows:
                print(row)
            if endpoint_errors:
                print("Endpoint check failed. Use --skip-endpoint-check to run structural validation only.", file=sys.stderr)
                sys.exit(1)
        print("OK")
        return

    runner = BenchmarkRunner(config, cfg_path)

    if args.command == "generate-agentic-multi-turn":
        runner.generate_agentic_multi_turn(
            args.output,
            data_overrides=data_overrides(args),
            agentic_no_max_turns=getattr(args, "agentic_no_max_turns", True),
            user_style=getattr(args, "user_style", None),
            user_style_seed=getattr(args, "user_style_seed", None),
        )
        return

    if args.command == "evaluate-agentic":
        report = runner.evaluate_agentic(
            args.responses,
            args.output,
            cases_path=args.cases_file,
            skip_lq=getattr(args, "skip_lq", False),
            lq_raw_log_path=getattr(args, "lq_raw_log", None),
        )
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
        print(str(Path(args.output).resolve()))
        return

    if args.command == "evaluate-language-quality":
        summary = runner.evaluate_language_quality(
            args.responses,
            enable_length=not getattr(args, "no_length", False),
            enable_diversity=not getattr(args, "no_diversity", False),
            enable_llm=not getattr(args, "no_llm", False),
            low_threshold=getattr(args, "low_threshold", None),
            high_threshold=getattr(args, "high_threshold", None),
            similarity_threshold=getattr(args, "similarity_threshold", None),
            raw_log_path=getattr(args, "raw_log", None),
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        print(str(Path(args.responses).resolve()))
        if getattr(args, "rebuild", False):
            _rebuild_agentic_outputs(runner, Path(args.responses), args.cases_file)
        return

    if args.command == "render-agentic-html":
        from src.reporters import agentic_html

        responses = Path(args.responses).resolve()
        records = agentic_html.load_records(responses)
        index = agentic_html.build_view_directory(
            records,
            Path(args.output_dir),
            src_label=str(responses),
        )
        print(str(index.resolve()))
        return

    if args.command == "agentic-leaderboard":
        from src.reporters import agentic_leaderboard

        md_path, json_path = agentic_leaderboard.write_leaderboard(
            Path(args.run_dir).resolve(),
            Path(args.output),
        )
        print(f"leaderboard markdown -> {md_path}")
        print(f"leaderboard json     -> {json_path}")
        return

    if args.command == "evolve-agentic":
        result = runner.evolve_agentic(
            cases_file=args.cases_file,
            output_dir=args.output_dir,
            run_dirs=getattr(args, "run_dir", None),
            source_dir=getattr(args, "source_dir", None),
            responses=getattr(args, "responses", None),
            scores=getattr(args, "score", None),
            evolution_id=getattr(args, "evolution_id", None),
            parent_dataset=getattr(args, "parent_dataset", None),
            dry_run=getattr(args, "dry_run", False),
            sample_cases=getattr(args, "sample_cases", None),
            workers=getattr(args, "workers", None),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    if args.command == "validate-evolved-data":
        errors = runner.validate_evolved_data(args.cases_file, getattr(args, "manifest", None))
        if errors:
            for err in errors:
                print(err, file=sys.stderr)
            sys.exit(1)
        print("OK")
        return

    if args.command == "run-agentic":
        _run_agentic(args, config, runner, data_overrides(args))
        return


def _rebuild_agentic_outputs(runner: object, responses: Path, cases_file: str) -> None:
    from src.reporters import agentic_html, agentic_leaderboard

    dialogue = responses.resolve()
    dialogue_dir = dialogue.parent
    score = dialogue_dir / "score.json"
    if score.exists():
        report = runner.evaluate_agentic(str(dialogue), str(score), cases_file)
        print(f"score.json rebuilt -> {score.resolve()}")
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    else:
        print(f"WARNING: {score} not found, skipping score rebuild.", file=sys.stderr)

    html_dir = dialogue_dir / "html_view"
    records = agentic_html.load_records(dialogue)
    index = agentic_html.build_view_directory(records, html_dir, src_label=str(dialogue))
    print(f"html_view rebuilt -> {index.resolve()}")

    run_dir = dialogue_dir.parent
    if run_dir.is_dir():
        slots = [d for d in run_dir.iterdir() if d.is_dir() and (d / "score.json").exists()]
        if slots:
            md_path, _ = agentic_leaderboard.write_leaderboard(run_dir, run_dir / "leaderboard.md")
            print(f"leaderboard rebuilt -> {md_path.resolve()}")


def _run_agentic(
    args: argparse.Namespace,
    config: dict,
    runner: object,
    data_overrides: dict[str, object],
) -> None:
    import logging as _logging

    from rich.live import Live
    from tqdm import tqdm

    from src.core.progress import AgenticProgressTracker
    from src.reporters import agentic_html, agentic_leaderboard

    class _TqdmLogHandler(_logging.StreamHandler):
        def emit(self, record: _logging.LogRecord) -> None:
            try:
                tqdm.write(self.format(record))
            except Exception:
                self.handleError(record)

    handler = _TqdmLogHandler()
    handler.setFormatter(_logging.Formatter("%(asctime)s [%(levelname)s] %(name)s - %(message)s"))
    original_handlers = _logging.root.handlers[:]
    for h in original_handlers:
        _logging.root.removeHandler(h)
    _logging.root.addHandler(handler)

    agentic_logger = _logging.getLogger("src.generators.agentic_multi_turn")
    runner_logger = _logging.getLogger("src.runner")
    litellm_logger = _logging.getLogger("LiteLLM")
    litellm_lower_logger = _logging.getLogger("litellm")
    original_agentic_level = agentic_logger.level
    original_runner_level = runner_logger.level
    original_litellm_level = litellm_logger.level
    original_litellm_lower_level = litellm_lower_logger.level
    agentic_logger.setLevel(_logging.WARNING)
    runner_logger.setLevel(_logging.WARNING)
    litellm_logger.setLevel(_logging.WARNING)
    litellm_lower_logger.setLevel(_logging.WARNING)

    tracker = AgenticProgressTracker(
        max_workers=runner._agentic_multi_turn_workers(),
        total_cases=0,
    )

    try:
        run_root = runner.agentic_run_root(args.output_dir, getattr(args, "run_id", None))
        target_dir = run_root / "target"
        dialogue = target_dir / "dialogue.jsonl"
        score = target_dir / "score.json"

        with Live(get_renderable=tracker.get_renderables, refresh_per_second=1):
            tracker.set_phase("generate target", 0, 0)
            runner.generate_agentic_multi_turn(
                str(dialogue),
                data_overrides=data_overrides,
                agentic_no_max_turns=getattr(args, "agentic_no_max_turns", True),
                user_style=getattr(args, "user_style", None),
                user_style_seed=getattr(args, "user_style_seed", None),
                show_progress=False,
                progress_tracker=tracker,
            )
            tracker.set_phase("generate done")

        if not dialogue.is_file():
            print(f"[warn] no dialogue.jsonl found at {dialogue}", file=sys.stderr)
            print(str(run_root))
            return

        runner.evaluate_agentic(
            str(dialogue),
            str(score),
            getattr(args, "cases_file", None),
            show_lq_progress=True,
        )

        if not getattr(args, "skip_html", False):
            records = agentic_html.load_records(dialogue)
            if records:
                agentic_html.build_view_directory(
                    records,
                    target_dir / "html_view",
                    src_label=str(dialogue),
                )

        if not getattr(args, "skip_leaderboard", False):
            agentic_leaderboard.write_leaderboard(run_root, run_root / "leaderboard.md")
    finally:
        _logging.root.removeHandler(handler)
        for h in original_handlers:
            _logging.root.addHandler(h)
        agentic_logger.setLevel(original_agentic_level)
        runner_logger.setLevel(original_runner_level)
        litellm_logger.setLevel(original_litellm_level)
        litellm_lower_logger.setLevel(original_litellm_lower_level)

    print()
    print("Agentic benchmark finished. Outputs:")
    print(f"  {run_root}")
    if not getattr(args, "skip_leaderboard", False):
        print(f"  {run_root / 'leaderboard.md'}")
        print(f"  {run_root / 'leaderboard.json'}")
    print(f"  {dialogue}")
    print(f"  {score}")
    if not getattr(args, "skip_html", False):
        print(f"  {target_dir / 'html_view' / 'index.html'}")


if __name__ == "__main__":
    main()
