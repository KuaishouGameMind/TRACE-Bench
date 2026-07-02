from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator


class TodoToolItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1)
    operation: Literal["add", "update"] | None = None
    content: str | None = None
    status: Literal["pending", "in_progress", "completed", "failed", "abandoned"] | None = None
    priority: Literal["high", "medium", "low"] | None = None
    evidence: str | None = None
    note: str | None = None
    attempted: bool | None = None
    attempt_evidence: str | None = None

    @field_validator("id", mode="before")
    @classmethod
    def _normalize_id(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("operation", "status", "priority", mode="before")
    @classmethod
    def _normalize_enum(cls, value: Any) -> str | None:
        if value is None or value == "":
            return None
        return str(value).strip().lower()

    @field_validator("content", "evidence", "note", "attempt_evidence", mode="before")
    @classmethod
    def _normalize_optional_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        return str(value).strip()


class TodoListToolArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[TodoToolItem]
    reason: str = ""

    @field_validator("reason", mode="before")
    @classmethod
    def _normalize_reason(cls, value: Any) -> str:
        return str(value or "").strip()


class FinishConversationToolArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    reason: str = Field(min_length=1)
    summary: str = ""

    @field_validator("reason", "summary", mode="before")
    @classmethod
    def _normalize_text(cls, value: Any) -> str:
        return str(value or "").strip()


def validate_tool_arguments(name: str, arguments: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """Validate agentic tool arguments against their runtime schema."""

    try:
        if name == "todo_list":
            return TodoListToolArgs.model_validate(arguments).model_dump(exclude_none=True), ""
        if name == "finish_conversation":
            return FinishConversationToolArgs.model_validate(arguments).model_dump(exclude_none=True), ""
    except ValidationError as exc:
        return None, str(exc)
    return arguments, ""


_TOOL_ARG_MODELS: dict[str, type[BaseModel]] = {
    "todo_list": TodoListToolArgs,
    "finish_conversation": FinishConversationToolArgs,
}


def runtime_tool_parameter_schema(name: str) -> dict[str, Any]:
    """Return OpenAI-compatible parameters generated from runtime Pydantic models."""

    model = _TOOL_ARG_MODELS.get(name)
    if model is None:
        raise ValueError(f"unknown agentic tool: {name}")
    schema = model.model_json_schema()
    return _openai_schema(schema, schema.get("$defs") or {})


def openai_tool_from_resource(resource_tool: dict[str, Any]) -> dict[str, Any]:
    """Build the runtime OpenAI tool schema from Pydantic plus localized descriptions."""

    function = resource_tool.get("function") or {}
    name = str(function.get("name") or "").strip()
    if not name:
        raise ValueError("tool resource missing function.name")
    parameters = runtime_tool_parameter_schema(name)
    _copy_schema_descriptions(parameters, function.get("parameters") or {})
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": str(function.get("description") or ""),
            "parameters": parameters,
        },
    }


def tool_resource_schema_errors(resource_tool: dict[str, Any]) -> list[str]:
    """Check a localized tool resource matches the runtime argument schema."""

    function = resource_tool.get("function") or {}
    name = str(function.get("name") or "").strip()
    if not name:
        return ["tool resource missing function.name"]
    if name not in _TOOL_ARG_MODELS:
        return [f"unknown agentic tool resource {name!r}"]
    resource_parameters = function.get("parameters") or {}
    runtime_parameters = runtime_tool_parameter_schema(name)
    if _schema_signature(resource_parameters) != _schema_signature(runtime_parameters):
        return [f"tool resource schema drift for {name}"]
    return []


def _openai_schema(schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    schema = deepcopy(schema)
    ref = schema.pop("$ref", None)
    if ref:
        prefix = "#/$defs/"
        if not str(ref).startswith(prefix):
            raise ValueError(f"unsupported schema ref: {ref}")
        schema = deepcopy(defs[str(ref)[len(prefix):]])

    any_of = schema.pop("anyOf", None)
    if isinstance(any_of, list):
        non_null = [item for item in any_of if item.get("type") != "null"]
        schema = _openai_schema(non_null[0], defs) if non_null else {}

    schema.pop("$defs", None)
    schema.pop("title", None)
    schema.pop("default", None)
    schema.pop("minLength", None)

    if "properties" in schema and isinstance(schema["properties"], dict):
        schema["properties"] = {
            key: _openai_schema(value, defs)
            for key, value in schema["properties"].items()
            if isinstance(value, dict)
        }
    if "items" in schema and isinstance(schema["items"], dict):
        schema["items"] = _openai_schema(schema["items"], defs)
    return schema


def _copy_schema_descriptions(target: dict[str, Any], source: dict[str, Any]) -> None:
    if not isinstance(target, dict) or not isinstance(source, dict):
        return
    description = source.get("description")
    if isinstance(description, str) and description:
        target["description"] = description
    target_props = target.get("properties")
    source_props = source.get("properties")
    if isinstance(target_props, dict) and isinstance(source_props, dict):
        for key, value in target_props.items():
            if isinstance(value, dict) and isinstance(source_props.get(key), dict):
                _copy_schema_descriptions(value, source_props[key])
    if isinstance(target.get("items"), dict) and isinstance(source.get("items"), dict):
        _copy_schema_descriptions(target["items"], source["items"])


def _schema_signature(schema: dict[str, Any]) -> Any:
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key in ("type", "enum", "required"):
        if key in schema:
            value = schema[key]
            out[key] = sorted(value) if isinstance(value, list) else value
    props = schema.get("properties")
    if isinstance(props, dict):
        out["properties"] = {key: _schema_signature(props[key]) for key in sorted(props)}
    items = schema.get("items")
    if isinstance(items, dict):
        out["items"] = _schema_signature(items)
    return out
