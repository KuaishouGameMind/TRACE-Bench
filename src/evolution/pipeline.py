from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

from src.core.io import BufferedJsonlWriter, read_jsonl_records, write_jsonl_records
from src.evolution.collector import load_case_records, resolve_sources
from src.evolution.extractor import ChatFn, aggregate_verification_flow, extract_summary
from src.evolution.miner import collect_failure_signals
from src.evolution.publisher import write_evolution_outputs
from src.evolution.synthesizer import synthesize_cases
from src.evolution.types import EvolutionResult, FailureSignal, TraceSummary, VerificationFlowUpdate
from src.evolution.validator import validate_evolved_files


def evolve_agentic_cases(
    *,
    cases_file: str,
    output_dir: str,
    run_dirs: list[str] | None = None,
    source_dir: str | None = None,
    responses: list[str] | None = None,
    scores: list[str] | None = None,
    evolution_id: str | None = None,
    parent_dataset: str | None = None,
    dry_run: bool = False,
    sample_cases: int | None = None,
    workers: int | None = None,
    chat: ChatFn | None = None,
) -> EvolutionResult:
    sources = resolve_sources(run_dirs=run_dirs, source_dir=source_dir, responses=responses, scores=scores)
    if not sources:
        raise ValueError("evolve-agentic requires at least one --run-dir, --source-dir, or --responses")
    cases = load_case_records(cases_file)
    if sample_cases is not None:
        cases = cases[: max(0, int(sample_cases))]
    signals = collect_failure_signals(cases, sources)
    eid = evolution_id or datetime.now(timezone.utc).strftime("evolved_%Y%m%d_%H%M%S")
    parent = parent_dataset or str(Path(cases_file).resolve())
    trace_summaries: list[TraceSummary] = []
    verification_flow_updates: list[VerificationFlowUpdate] = []
    failures_file: Path | None = None
    if not dry_run:
        if chat is None:
            raise ValueError("non-dry-run evolution requires a model chat function")
        worker_count = max(1, int(workers or 1))
        trace_summaries, failures_file = _extract_summaries(Path(output_dir).resolve(), signals, chat, worker_count)
        verification_flow_updates, failures_file = _aggregate_verification_flows(
            Path(output_dir).resolve(),
            signals,
            trace_summaries,
            chat,
            worker_count,
            failures_file=failures_file,
        )
    evolved_cases = None
    lineage: list[dict[str, Any]] = []
    if not dry_run:
        evolved_cases, lineage = synthesize_cases(cases, verification_flow_updates, evolution_id=eid, parent_dataset=parent)
    summary = {
        "cases": len(cases),
        "source_runs": len(sources),
        "failure_signals": len(signals),
        "trace_summaries": len(trace_summaries),
        "verification_flow_updates": len(verification_flow_updates),
        "todos_updated": len(lineage),
        "dry_run": dry_run,
    }
    paths = write_evolution_outputs(
        output_dir=Path(output_dir).resolve(),
        cases=evolved_cases,
        lineage=lineage,
        bundles=signals,
        summaries=trace_summaries,
        verification_flow_updates=verification_flow_updates,
        sources=sources,
        evolution_id=eid,
        parent_dataset=parent,
        summary=summary,
        include_stage_outputs=dry_run,
    )
    return EvolutionResult(
        output_dir=Path(output_dir).resolve(),
        cases_file=paths.get("cases"),
        manifest_file=paths.get("manifest"),
        lineage_file=paths.get("lineage"),
        bundles_file=paths.get("bundles"),
        summaries_file=paths.get("summaries"),
        updates_file=paths.get("updates"),
        failures_file=failures_file,
        report_file=paths["report"],
        summary=summary,
    )


def validate_evolved_dataset(cases_file: str, manifest_file: str | None = None) -> list[str]:
    return validate_evolved_files(cases_file, manifest_file)


def _extract_summaries(
    output_dir: Path,
    signals: list[FailureSignal],
    chat: ChatFn,
    worker_count: int,
) -> tuple[list[TraceSummary], Path]:
    failures: list[dict[str, str]] = []
    failures_path = output_dir / "evolution_failures.jsonl"
    completed = _existing_summary_keys(output_dir / "trace_summaries.jsonl")
    pending = [signal for signal in signals if (signal.case_id, signal.todo_id, signal.source_run_id) not in completed]
    writer = BufferedJsonlWriter(output_dir / "trace_summaries.jsonl")
    failure_writer = BufferedJsonlWriter(failures_path)
    failures_path.touch(exist_ok=True)

    def _run(signal: FailureSignal) -> TraceSummary | None:
        return _retry_call(
            lambda: extract_summary(signal, chat),
            on_failure=lambda exc: _failure_record("stage1", signal.case_id, signal.todo_id, signal.source_run_id, exc),
            failures=failures,
            failure_writer=failure_writer,
        )

    summaries: list[TraceSummary] = []
    next_index = _record_count(output_dir / "trace_summaries.jsonl") + 1
    summary_batch: list[dict[str, Any]] = []
    if worker_count == 1 or len(pending) <= 1:
        for signal in pending:
            item = _run(signal)
            if item is None:
                continue
            summary_batch.append(_summary_record(item, next_index))
            summaries.append(item)
            next_index += 1
            if len(summary_batch) >= 50:
                writer.append_many(summary_batch)
                summary_batch = []
    else:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(_run, signal) for signal in pending]
            for future in as_completed(futures):
                item = future.result()
                if item is None:
                    continue
                summary_batch.append(_summary_record(item, next_index))
                summaries.append(item)
                next_index += 1
                if len(summary_batch) >= 50:
                    writer.append_many(summary_batch)
                    summary_batch = []
    writer.append_many(summary_batch)
    writer.flush()
    failure_writer.flush()
    if failures:
        print(f"WARNING: skipped {len(failures)} failed stage1 extraction(s)")
        for item in failures[:10]:
            print(f"  - stage={item['stage']} case_id={item['case_id']} todo_id={item['todo_id']} error={item['error']}")
        if len(failures) > 10:
            print(f"  ... {len(failures) - 10} more")
    return summaries, failures_path


def _aggregate_verification_flows(
    output_dir: Path,
    signals: list[FailureSignal],
    summaries: list[TraceSummary],
    chat: ChatFn,
    worker_count: int,
    *,
    failures_file: Path | None = None,
) -> tuple[list[VerificationFlowUpdate], Path | None]:
    checklist_by_key = _checklist_by_key(signals)
    groups: dict[tuple[str, str], list[TraceSummary]] = {}
    for summary in summaries:
        groups.setdefault((summary.case_id, summary.todo_id), []).append(summary)
    failures: list[dict[str, str]] = []
    updates_path = output_dir / "verification_flow_updates.jsonl"
    completed = _existing_update_keys(updates_path)
    pending = [(key, group) for key, group in groups.items() if key not in completed]
    writer = BufferedJsonlWriter(updates_path)
    failure_writer = BufferedJsonlWriter(failures_file) if failures_file is not None else None
    if failures_file is not None:
        failures_file.touch(exist_ok=True)

    def _run(key_group: tuple[tuple[str, str], list[TraceSummary]]) -> VerificationFlowUpdate | None:
        key, group = key_group
        return _retry_call(
            lambda: aggregate_verification_flow(group, checklist_by_key[key], chat),
            on_failure=lambda exc: _failure_record("stage2", key[0], key[1], "", exc),
            failures=failures,
            failure_writer=failure_writer,
        )

    updates: list[VerificationFlowUpdate] = []
    next_index = _record_count(updates_path) + 1
    update_batch: list[dict[str, Any]] = []
    if worker_count == 1 or len(pending) <= 1:
        for item in pending:
            result = _run(item)
            if result is None or not result.verification_flow:
                continue
            update_batch.append(_update_record(result, next_index))
            updates.append(result)
            next_index += 1
            if len(update_batch) >= 50:
                writer.append_many(update_batch)
                update_batch = []
    else:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(_run, item) for item in pending]
            for future in as_completed(futures):
                result = future.result()
                if result is None or not result.verification_flow:
                    continue
                update_batch.append(_update_record(result, next_index))
                updates.append(result)
                next_index += 1
                if len(update_batch) >= 50:
                    writer.append_many(update_batch)
                    update_batch = []
    writer.append_many(update_batch)
    writer.flush()
    if failure_writer is not None:
        failure_writer.flush()
    if failures:
        print(f"WARNING: skipped {len(failures)} failed stage2 aggregation(s)")
        for item in failures[:10]:
            print(f"  - stage={item['stage']} case_id={item['case_id']} todo_id={item['todo_id']} error={item['error']}")
        if len(failures) > 10:
            print(f"  ... {len(failures) - 10} more")
    return updates, failures_file


def _checklist_by_key(signals: list[FailureSignal]) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for signal in signals:
        key = (signal.case_id, signal.todo_id)
        if key in out:
            continue
        out[key] = {
            "content": signal.checklist_content,
            "current_verification_flow": signal.original_verification_flow,
        }
    return out


def _record_count(path: Path) -> int:
    if not path.is_file():
        return 0
    return len(read_jsonl_records(path))


def _existing_summary_keys(path: Path) -> set[tuple[str, str, str]]:
    if not path.is_file():
        return set()
    keys: set[tuple[str, str, str]] = set()
    for record in read_jsonl_records(path):
        key = (
            str(record.get("case_id") or ""),
            str(record.get("todo_id") or ""),
            str(record.get("source_run_id") or ""),
        )
        keys.add(key)
    return keys


def _existing_update_keys(path: Path) -> set[tuple[str, str]]:
    if not path.is_file():
        return set()
    keys: set[tuple[str, str]] = set()
    for record in read_jsonl_records(path):
        keys.add((str(record.get("case_id") or ""), str(record.get("todo_id") or "")))
    return keys


def _summary_record(summary: TraceSummary, index: int) -> dict[str, Any]:
    return {"summary_id": f"summary_{index:06d}", **summary.__dict__}


def _update_record(update: VerificationFlowUpdate, index: int) -> dict[str, Any]:
    return {"update_id": f"update_{index:06d}", **update.__dict__}


def _failure_record(stage: str, case_id: str, todo_id: str, source_run_id: str, exc: Exception) -> dict[str, str]:
    return {
        "stage": stage,
        "case_id": case_id,
        "todo_id": todo_id,
        "source_run_id": source_run_id,
        "error": f"{type(exc).__name__}: {exc}",
    }


def _retry_call(
    fn: Any,
    *,
    on_failure: Any,
    failures: list[dict[str, str]],
    failure_writer: BufferedJsonlWriter | None,
    retries: int = 2,
    delay_seconds: float = 0.5,
) -> Any:
    attempts = retries + 1
    last_exc: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < attempts:
                time.sleep(delay_seconds * attempt)
                continue
            failure = on_failure(exc)
            failures.append(failure)
            if failure_writer is not None:
                failure_writer.append(failure)
            return None
    if last_exc is not None:
        raise last_exc
    return None
