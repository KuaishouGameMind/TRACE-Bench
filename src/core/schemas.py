from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AgenticTodoRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1)
    status: Literal["pending", "in_progress", "completed", "failed", "abandoned"] | None = None
    priority: Literal["high", "medium", "low"] | None = None

    @field_validator("id", mode="before")
    @classmethod
    def _normalize_id(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("status", "priority", mode="before")
    @classmethod
    def _normalize_enum(cls, value: Any) -> str | None:
        if value is None or value == "":
            return None
        return str(value).strip().lower()


class AgenticCaseRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    category: str = Field(min_length=1)
    character_system_prompt: str = Field(min_length=1)
    user_system_prompt: str = Field(min_length=1)
    first_user_message: str = Field(min_length=1)
    first_assistant_message: str = ""
    metadata: dict[str, Any]

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_fields(cls, value: Any) -> Any:
        if isinstance(value, dict) and not value.get("category") and value.get("dimension"):
            value = dict(value)
            value["category"] = value["dimension"]
        return value

    @field_validator(
        "id",
        "source",
        "category",
        "character_system_prompt",
        "user_system_prompt",
        "first_user_message",
        "first_assistant_message",
        mode="before",
    )
    @classmethod
    def _normalize_text(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("metadata")
    @classmethod
    def _validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        plan = value.get("prebuilt_test_plan")
        if not isinstance(plan, list) or not plan:
            raise ValueError("metadata.prebuilt_test_plan must be a non-empty list")
        for item in plan:
            AgenticTodoRecord.model_validate(item)
        return value


class DialogueTurnRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: str = Field(min_length=1)
    content: str = ""

    @field_validator("role", "content", mode="before")
    @classmethod
    def _normalize_text(cls, value: Any) -> str:
        return str(value or "").strip()


class AgenticDialogueRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    test_id: str = Field(min_length=1)
    model: str = ""
    turns: list[DialogueTurnRecord]
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None

    @field_validator("test_id", "model", "error", mode="before")
    @classmethod
    def _normalize_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        return str(value).strip()


class AgenticScoreCaseRecord(BaseModel):
    model_config = ConfigDict(extra="allow")

    test_id: str = Field(min_length=1)
    score: float
    completed: int
    total: int
    ok: bool


class AgenticScoreReport(BaseModel):
    model_config = ConfigDict(extra="allow")

    metric: str = Field(min_length=1)
    score_mode: str = Field(min_length=1)
    summary: dict[str, Any]
    cases: list[AgenticScoreCaseRecord]


class AgenticLeaderboardReport(BaseModel):
    model_config = ConfigDict(extra="allow")

    run_dir: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    ranked: list[dict[str, Any]]
    errors: list[dict[str, Any]] = Field(default_factory=list)


def validate_agentic_case_record(record: dict[str, Any]) -> dict[str, Any]:
    return AgenticCaseRecord.model_validate(record).model_dump(exclude_none=True)


def validate_agentic_dialogue_record(record: dict[str, Any]) -> dict[str, Any]:
    return AgenticDialogueRecord.model_validate(record).model_dump(exclude_none=True)


def validate_agentic_score_report(record: dict[str, Any]) -> dict[str, Any]:
    return AgenticScoreReport.model_validate(record).model_dump(exclude_none=True)


def validate_agentic_leaderboard_report(record: dict[str, Any]) -> dict[str, Any]:
    return AgenticLeaderboardReport.model_validate(record).model_dump(exclude_none=True)
