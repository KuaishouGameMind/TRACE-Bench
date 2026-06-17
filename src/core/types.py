from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class InteractionSpec:
    """Per-case interaction specification."""

    mode: str = "agentic"
    max_turns: Optional[int] = None


@dataclass
class Character:
    id: str
    name: str
    system_prompt: str
    meta: dict[str, Any]
    train_role_key: Optional[str] = None


@dataclass
class TestCase:
    id: str
    character_id: str
    character: Character
    messages: list[dict[str, str]]
    category: str
    source: str = ""
    tags: list[str] = field(default_factory=list)
    difficulty: str = "medium"
    metrics: Optional[list[str]] = None
    interaction: InteractionSpec = field(default_factory=InteractionSpec)
    dimension: Optional[str] = None
    user_id: Optional[str] = None
    character_system_prompt: Optional[str] = None
    user_system_prompt: Optional[str] = None
    first_assistant_message: Optional[str] = None
    first_user_message: Optional[str] = None
    #: If set, multi-turn generation uses these user utterances in order without calling the user model; length must be >= runtime max_turns.
    preset_user_turns: Optional[list[str]] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Response:
    test_id: str
    model: str
    response: str = ""
    turns: Optional[list[dict[str, str]]] = None
    latency_ms: int = 0
    tokens: dict[str, int] = field(default_factory=dict)
    timestamp: str = ""
    error: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
