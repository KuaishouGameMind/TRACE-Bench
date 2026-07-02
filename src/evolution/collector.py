from __future__ import annotations

from pathlib import Path
from typing import Any

from src.core.io import read_jsonl_records
from src.evolution.types import EvolutionSource

INCOMPLETE_STATUSES = {"failed", "abandoned"}


def resolve_sources(
    *,
    run_dirs: list[str] | None = None,
    source_dir: str | None = None,
    responses: list[str] | None = None,
    scores: list[str] | None = None,
) -> list[EvolutionSource]:
    sources: list[EvolutionSource] = []
    for raw in run_dirs or []:
        run_dir = Path(raw).resolve()
        dialogue = run_dir / "target" / "dialogue.jsonl"
        score = run_dir / "target" / "score.json"
        if not dialogue.is_file():
            raise FileNotFoundError(f"run_dir missing target/dialogue.jsonl: {run_dir}")
        sources.append(EvolutionSource(run_id=run_dir.name, dialogue_path=dialogue, score_path=score if score.is_file() else None))

    if source_dir:
        parent = Path(source_dir).resolve()
        if not parent.is_dir():
            raise FileNotFoundError(f"source_dir missing: {parent}")
        for run_dir in sorted(x for x in parent.iterdir() if x.is_dir()):
            dialogue = run_dir / "target" / "dialogue.jsonl"
            score = run_dir / "target" / "score.json"
            if dialogue.is_file():
                sources.append(EvolutionSource(run_id=run_dir.name, dialogue_path=dialogue, score_path=score if score.is_file() else None))

    direct_responses = [Path(x).resolve() for x in responses or []]
    direct_scores = [Path(x).resolve() for x in scores or []]
    for idx, dialogue in enumerate(direct_responses):
        if not dialogue.is_file():
            raise FileNotFoundError(f"responses missing: {dialogue}")
        score = direct_scores[idx] if idx < len(direct_scores) else None
        sources.append(EvolutionSource(run_id=dialogue.parent.parent.name or dialogue.stem, dialogue_path=dialogue, score_path=score if score and score.is_file() else None))

    dedup: dict[Path, EvolutionSource] = {}
    for source in sources:
        dedup[source.dialogue_path] = source
    return list(dedup.values())


def load_case_records(cases_file: str) -> list[dict[str, Any]]:
    path = Path(cases_file).resolve()
    return read_jsonl_records(path)
