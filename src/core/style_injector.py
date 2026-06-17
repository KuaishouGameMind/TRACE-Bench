"""Runtime user-style injection for agentic multi-turn test cases.

Replaces the ``## 说话风格`` / ``## Speaking Style`` section in ``user_system_prompt`` with a
differently styled ``injection_text``, drawn from
``data/user/user_speaking_styles/{language}/`` catalog.

Supports two newline conventions found in the data:
- actual ``\\n`` (real newlines)
- literal ``\\n`` text (double-escaped in JSON)
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path
from typing import Any

from src.core.prompt_store import get_prompt_store

_STYLES_BASE_DIR = (
    Path(__file__).resolve().parent.parent.parent / "data" / "user" / "user_speaking_styles"
)

_catalog_cache: dict[str, dict[str, dict[str, Any]]] = {}


def _current_language() -> str:
    return get_prompt_store().language


def _styles_dir() -> Path:
    return _STYLES_BASE_DIR / _current_language()


def _catalog_file() -> Path:
    return _styles_dir() / "catalog.json"


def _load_catalog() -> dict[str, dict[str, Any]]:
    language = _current_language()
    if language in _catalog_cache:
        return _catalog_cache[language]
    catalog_path = _catalog_file()
    if not catalog_path.exists():
        raise FileNotFoundError(f"Style catalog not found: {catalog_path}")
    items = json.loads(catalog_path.read_text(encoding="utf-8"))
    _catalog_cache[language] = {item["style_id"]: item for item in items}
    return _catalog_cache[language]


def available_styles() -> list[dict[str, Any]]:
    """Return the full catalog list (each item has style_id, file, style_name)."""
    return json.loads(_catalog_file().read_text(encoding="utf-8"))


def available_style_ids() -> list[str]:
    """Return just the style_id list."""
    return [item["style_id"] for item in available_styles()]


def get_style(style_id: str) -> dict[str, Any]:
    """Load a single style JSON by *style_id*.

    Returns the full dict with ``style_id``, ``style_name``,
    ``persona_hint``, and ``injection_text``.
    """
    catalog = _load_catalog()
    if style_id not in catalog:
        raise ValueError(
            f"Unknown style_id '{style_id}'. "
            f"Available: {sorted(catalog.keys())}"
        )
    entry = catalog[style_id]
    style_file = _styles_dir() / entry["file"]
    return json.loads(style_file.read_text(encoding="utf-8"))


def inject_user_style(user_system_prompt: str, injection_text: str) -> str:
    """Replace the ``## 说话风格`` / ``## Speaking Style`` section in *user_system_prompt*.

    *injection_text* should be the complete replacement text for the
    style section, e.g. the ``injection_text`` field from a style JSON.
    It typically starts with the section heading followed by ``\\n``.

    Handles both real-newline and literal-backslash-n formats transparently.
    """
    is_literal = "\n" not in user_system_prompt and "\\n" in user_system_prompt
    nl = "\\n" if is_literal else "\n"
    section_sep = f"{nl}{nl}" if is_literal else "\n\n"

    pattern = rf"## (?:说话风格|Speaking Style){re.escape(nl)}.*?(?={re.escape(nl)}## |\Z)"
    m = re.search(pattern, user_system_prompt, re.DOTALL)
    if not m:
        return user_system_prompt

    normalized_injection = injection_text.rstrip()
    if is_literal:
        normalized_injection = normalized_injection.replace("\n", "\\n")

    return (
        user_system_prompt[: m.start()]
        + normalized_injection
        + section_sep
        + user_system_prompt[m.end() :]
    )


def inject_user_style_into_cases(
    cases: list[Any],
    style: str | None = None,
    *,
    seed: int = 42,
) -> list[Any]:
    """Apply style injection to a list of TestCase objects.

    *cases* is modified **in-place** and also returned for convenience.

    Parameters
    ----------
    style:
        - ``None`` or ``"original"``: no change.
        - A specific ``style_id`` (e.g. ``"sharp_tongue"``): all cases use
          this style.
        - ``"random"``: each case gets a random style.
        - ``"random_per_case"``: each case gets a random style (alias for
          ``"random"``).
    seed:
        RNG seed used when *style* is ``"random"``.
    """
    if style is None or style == "original":
        return cases

    if style == "random" or style == "random_per_case":
        rng = random.Random(seed)
        style_ids = available_style_ids()
        for tc in cases:
            picked_id = rng.choice(style_ids)
            style_data = get_style(picked_id)
            tc.user_system_prompt = inject_user_style(
                tc.user_system_prompt, style_data["injection_text"]
            )
            _set_style_metadata(tc, picked_id, style_data)
        return cases

    style_data = get_style(style)
    for tc in cases:
        tc.user_system_prompt = inject_user_style(
            tc.user_system_prompt, style_data["injection_text"]
        )
        _set_style_metadata(tc, style, style_data)
    return cases


def _set_style_metadata(tc: Any, style_id: str, style_data: dict[str, Any]) -> None:
    """Store style_id and style_name in tc.metadata."""
    if not hasattr(tc, "metadata") or tc.metadata is None:
        tc.metadata = {}
    tc.metadata["style_id"] = style_id
    tc.metadata["style_name"] = style_data.get("style_name", style_id)
