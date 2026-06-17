"""Arag-cli API request/response Pydantic models."""

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class KeywordSearchRequest(BaseModel):
    keywords: list[str] = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=100)

    @field_validator("keywords")
    @classmethod
    def keywords_not_empty(cls, v: list[str]) -> list[str]:
        if any(not kw.strip() for kw in v):
            raise ValueError("keywords must not contain empty strings")
        return [kw.strip() for kw in v]


class SemanticSearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=100)

    @field_validator("query")
    @classmethod
    def query_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("query is required")
        return v.strip()


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=10, ge=1, le=20)
    no_personalize: bool = False

    @field_validator("query")
    @classmethod
    def query_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("query is required")
        return v.strip()


class ReadChunkRequest(BaseModel):
    chunk_ids: list[str] = Field(..., min_length=1)
    mode: Literal["excerpt", "full"] = "excerpt"

    @field_validator("chunk_ids")
    @classmethod
    def chunk_ids_not_empty(cls, v: list[str]) -> list[str]:
        if any(not cid.strip() for cid in v):
            raise ValueError("chunk_ids must not contain empty strings")
        return [cid.strip() for cid in v]


class NoteAddRequest(BaseModel):
    action: Literal["add"] = "add"
    chunk_id: str = Field(..., min_length=1)
    text: str | None = None

    @field_validator("chunk_id")
    @classmethod
    def chunk_id_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("chunk_id is required for add action")
        return v.strip()


class NoteShowRequest(BaseModel):
    action: Literal["show"] = "show"
    chunk_id: str = Field(..., min_length=1)

    @field_validator("chunk_id")
    @classmethod
    def chunk_id_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("chunk_id is required for show action")
        return v.strip()


class NoteRemoveRequest(BaseModel):
    action: Literal["remove"] = "remove"
    chunk_id: str = Field(..., min_length=1)

    @field_validator("chunk_id")
    @classmethod
    def chunk_id_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("chunk_id is required for remove action")
        return v.strip()


class NoteListRequest(BaseModel):
    action: Literal["list"] = "list"


class NoteExportRequest(BaseModel):
    action: Literal["export"] = "export"


NoteRequest = NoteAddRequest | NoteShowRequest | NoteRemoveRequest | NoteListRequest | NoteExportRequest


class PinRequest(BaseModel):
    query: str = Field(..., min_length=1)
    answer_content: str = Field(..., min_length=1, description="Answer content in Markdown format")

    @field_validator("query", "answer_content")
    @classmethod
    def field_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("field is required")
        return v.strip()


class PinCandidatesParams(BaseModel):
    top: int = Field(default=5, ge=1, le=20)


class LintRequest(BaseModel):
    chunk_size: int = Field(default=500, ge=1)
    chunk_size_factor: float = Field(default=1.5, gt=0)
    stale_months: int = Field(default=6, ge=1)
    duplicate_threshold: float = Field(default=0.95, gt=0, le=1.0)
    issues_only: bool = False


class CacheRequest(BaseModel):
    action: Literal["stats", "clear", "compact"]


class HistoryParams(BaseModel):
    last: int | None = Field(default=None, ge=1)
    grep: str | None = None


class ProfileParams(BaseModel):
    hot_chunks: int | None = Field(default=None, ge=1)
    blind_spots: bool = False
    adoption_rate: bool = False


class AragResponse(BaseModel):
    code: int = 200
    data: dict[str, Any] = {}
    text: str = ""
    message: str = "success"
    request_id: str = ""