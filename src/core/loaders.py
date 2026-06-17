from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any, Optional

from src.core.types import (
    Character,
    InteractionSpec,
    TestCase,
)
from src.core.schemas import validate_agentic_case_record


def load_agentic_cases_jsonl(
    cases_path: Path,
    data_filter: Optional[dict[str, Any]] = None,
    max_turns_override: Optional[int] = None,
) -> list[TestCase]:
    data_filter = data_filter or {}
    category_allow = data_filter.get("categories")
    source_allow = data_filter.get("sources")
    test_ids = data_filter.get("test_ids")
    sample = data_filter.get("sample")
    seed = data_filter.get("seed", 42)

    result: list[TestCase] = []
    for line_no, line in enumerate(cases_path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError(f"{cases_path}: line {line_no} must be a JSON object")
        try:
            validate_agentic_case_record(item)
        except ValueError as exc:
            raise ValueError(f"{cases_path}: line {line_no} invalid Agentic case: {exc}") from exc

        test_id = str(item.get("id") or "").strip()
        if not test_id:
            raise ValueError(f"{cases_path}: line {line_no} missing id")
        if test_ids and test_id not in test_ids:
            continue

        source = str(item.get("source") or "").strip()
        if source_allow and source not in source_allow:
            continue

        category = str(item.get("category") or item.get("dimension") or "roleplay").strip()
        if category_allow and category not in category_allow:
            continue

        character_id = str(item.get("character_id") or test_id).strip()

        character_system_prompt = str(item.get("character_system_prompt") or "")
        user_system_prompt = str(item.get("user_system_prompt") or "")
        first_assistant_message = str(item.get("first_assistant_message") or "").strip()
        first_user_message = str(item.get("first_user_message") or "").strip()
        if not character_system_prompt or not user_system_prompt or not first_user_message:
            raise ValueError(
                f"{cases_path}: line {line_no} missing character_system_prompt/user_system_prompt/first_user_message"
            )

        preset_raw = item.get("preset_user_turns")
        preset_turns: Optional[list[str]] = None
        if preset_raw is not None:
            if not isinstance(preset_raw, list):
                raise ValueError(f"{cases_path}: line {line_no} preset_user_turns must be a list")
            preset_turns = [str(x).strip() for x in preset_raw if str(x).strip()]
            if not preset_turns:
                raise ValueError(f"{cases_path}: line {line_no} preset_user_turns is empty")

        max_turns: int | None = None
        if max_turns_override is not None:
            max_turns = int(max_turns_override)
        elif item.get("max_turns") is not None:
            try:
                max_turns = int(item["max_turns"])
            except (TypeError, ValueError):
                pass
        if preset_turns is not None:
            preset_cap = len(preset_turns) + 1
            max_turns = min(max_turns, preset_cap) if max_turns is not None else preset_cap

        char_name = str(item.get("character_name") or character_id or test_id)
        character = Character(
            id=character_id or test_id,
            name=char_name,
            system_prompt=character_system_prompt,
            meta={},
        )
        tags_raw = item.get("tags")
        tags_list: list[str] = []
        if isinstance(tags_raw, list):
            tags_list = [str(x).strip() for x in tags_raw if str(x).strip()]

        metadata: dict[str, Any] = {}
        raw_metadata = item.get("metadata")
        if isinstance(raw_metadata, dict):
            metadata.update(raw_metadata)
        for key in (
            "prompt_scope",
            "probes",
            "scenario",
            "user_agent",
            "termination_policy",
            "pressure_profile",
        ):
            if key in item:
                metadata[key] = item[key]

        seed_messages: list[dict[str, str]] = []
        if first_assistant_message:
            seed_messages.append({"role": "assistant", "content": first_assistant_message})
        seed_messages.append({"role": "user", "content": first_user_message})

        result.append(
            TestCase(
                id=test_id,
                character_id=character.id,
                character=character,
                messages=seed_messages,
                category=category,
                source=source,
                tags=tags_list,
                difficulty=str(item.get("difficulty") or "medium"),
                metrics=item.get("metrics"),
                interaction=InteractionSpec(mode="agentic", max_turns=max_turns),
                dimension=category,
                user_id=None,
                character_system_prompt=character_system_prompt,
                user_system_prompt=user_system_prompt,
                first_assistant_message=first_assistant_message or None,
                first_user_message=first_user_message,
                preset_user_turns=preset_turns,
                metadata=metadata,
            )
        )

    if sample is not None and sample < len(result):
        rng = random.Random(seed)
        result = rng.sample(result, sample)

    return result
