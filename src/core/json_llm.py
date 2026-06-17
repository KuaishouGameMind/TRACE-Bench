"""Utilities for parsing structured JSON-like LLM outputs."""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from json_repair import repair_json
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


def strip_markdown_code_fence(raw: str) -> str:
    """Remove a surrounding markdown code fence from an LLM response."""
    text = (raw or "").strip()
    if not text.startswith("```"):
        return text
    lines = text.splitlines()
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def extract_json_object_text(raw: str) -> str:
    """Return the outermost object-ish substring when text wraps JSON."""
    text = strip_markdown_code_fence(raw)
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1].strip()
    return text


def parse_llm_json(raw: str) -> Any | None:
    """Parse JSON-like LLM output with json-repair fallback."""
    text = extract_json_object_text(raw)
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        return repair_json(text, return_objects=True)
    except Exception:  # noqa: BLE001
        return None


def parse_llm_json_model(raw: str, model: type[T]) -> T | None:
    """Parse JSON-like LLM output and validate it as a Pydantic model."""
    obj = parse_llm_json(raw)
    if obj is None:
        return None
    try:
        return model.model_validate(obj)
    except ValidationError:
        return None


def fix_invalid_json_escapes(s: str) -> str:
    """
    Fix common LLM invalid escapes so that json.loads can parse.
    Legal escapes preserved: \\" \\\\ \\/ \\b \\f \\n \\r \\t and \\uXXXX.
    - Illegal \\': single quotes in JSON strings don't need escaping, remove the backslash.
    - Other illegal \\x: treat as regex-like output, double the backslash (e.g. \\d -> \\\\d).
    """
    out: list[str] = []
    i = 0
    L = len(s)
    while i < L:
        if s[i] == "\\" and i + 1 < L:
            c = s[i + 1]
            if c in '"\\bfnrt/':
                out.append("\\" + c)
                i += 2
                continue
            if (
                c == "u"
                and i + 5 < L
                and all(s[i + 2 + k] in "0123456789abcdefABCDEF" for k in range(4))
            ):
                out.append(s[i : i + 6])
                i += 6
                continue
            if c == "'":
                out.append("'")
                i += 2
                continue
            out.append("\\\\")
            out.append(c)
            i += 2
            continue
        out.append(s[i])
        i += 1
    return "".join(out)


def salvage_judge_object_json(raw: str) -> dict[str, Any] | None:
    """
    When JSON is corrupted due to unescaped ASCII \\" inside reason, extract by fixed structure:
    Take the content between "reason": " and the **last** " (before the trailing }) as reason.
    """
    raw = raw.strip()
    if not raw.startswith("{"):
        return None
    m_score = re.search(r'"score"\s*:\s*([01])', raw)
    if not m_score:
        return None
    score = int(m_score.group(1))
    m_reason = re.search(r'"reason"\s*:\s*"', raw)
    if not m_reason:
        return None
    start = m_reason.end()
    end = raw.rstrip().rfind("}")
    if end < 0:
        return None
    close = raw.rfind('"', 0, end)
    if close <= start:
        return None
    reason = raw[start:close]
    return {"score": score, "reason": reason}


def json_loads_judge_object(raw: str) -> Any | None:
    """Parse a single JSON object returned by Judge; on failure, fix backslashes, then try lenient extraction."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        try:
            return json.loads(fix_invalid_json_escapes(raw))
        except json.JSONDecodeError:
            return parse_llm_json(raw) or salvage_judge_object_json(raw)
