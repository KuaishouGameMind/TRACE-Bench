from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class EvolutionSource:
    run_id: str
    dialogue_path: Path
    score_path: Path | None = None


@dataclass(frozen=True)
class FailureSignal:
    case_id: str
    todo_id: str
    status: str
    source_run_id: str
    source_model: str
    checklist_content: str
    original_verification_flow: str
    evidence: str = ""
    public_dialogue: list[dict[str, str]] = field(default_factory=list)
    character_system_prompt: str = ""
    user_system_prompt: str = ""


@dataclass(frozen=True)
class TraceSummary:
    case_id: str
    todo_id: str
    source_run_id: str
    source_model: str
    status: str
    effective_probe: str
    failure_analysis: str
    failure_signal: str
    do_not_invent: str


@dataclass(frozen=True)
class VerificationFlowUpdate:
    case_id: str
    todo_id: str
    content: str
    initial_verification_flow: str
    verification_flow: str
    source_models: list[str] = field(default_factory=list)
    source_runs: list[str] = field(default_factory=list)


@dataclass
class EvolutionResult:
    output_dir: Path
    cases_file: Path | None
    manifest_file: Path | None
    lineage_file: Path | None
    bundles_file: Path | None
    summaries_file: Path | None
    updates_file: Path | None
    failures_file: Path | None
    report_file: Path
    summary: dict[str, Any] = field(default_factory=dict)
