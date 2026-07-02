from __future__ import annotations

import json
from pathlib import Path

from src.core.schemas import validate_agentic_case_record


def validate_evolved_files(cases_file: str, manifest_file: str | None = None) -> list[str]:
    errors: list[str] = []
    cases_path = Path(cases_file).resolve()
    if not cases_path.is_file():
        return [f"cases_file missing: {cases_path}"]
    seen: set[str] = set()
    for line_no, line in enumerate(cases_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            validate_agentic_case_record(record)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{cases_path} line {line_no} invalid: {exc}")
            continue
        case_id = str(record.get("id") or "")
        if case_id in seen:
            errors.append(f"duplicate case id: {case_id}")
        seen.add(case_id)
    if manifest_file:
        manifest_path = Path(manifest_file).resolve()
        if not manifest_path.is_file():
            errors.append(f"manifest missing: {manifest_path}")
    return errors
