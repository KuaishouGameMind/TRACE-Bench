"""Arag-cli API routes: expose all arag-cli commands as REST endpoints."""

import json
import logging
import time
import uuid
from datetime import timezone, datetime
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

from app.core.logging_config import get_arag_logger
from app.schemas.arag import (
    AragResponse,
    CacheRequest,
    HistoryParams,
    KeywordSearchRequest,
    LintRequest,
    NoteAddRequest,
    NoteExportRequest,
    NoteListRequest,
    NoteRemoveRequest,
    NoteShowRequest,
    PinCandidatesParams,
    PinRequest,
    ProfileParams,
    ReadChunkRequest,
    SearchRequest,
    SemanticSearchRequest,
)
from app.tools import arag_cli

logger = logging.getLogger(__name__)
arag_jsonl = get_arag_logger()
router = APIRouter(prefix="/arag", tags=["arag-cli"])


def _error_json(code: int, message: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=code,
        content={
            "code": code,
            "data": {},
            "text": "",
            "message": message,
            "request_id": request_id,
        },
    )


def _make_response(
    raw: dict,
    text: str,
    request_id: str,
    fmt: str = "raw",
) -> AragResponse:
    return AragResponse(
        code=200,
        data=raw if fmt == "raw" else {},
        text=text if fmt == "text" else "",
        message="success",
        request_id=request_id,
    )


def _log_arag(record: dict) -> None:
    arag_jsonl.info(json.dumps(record, ensure_ascii=False))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.post("/keyword-search")
async def keyword_search(
    req: KeywordSearchRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.keyword_search(req.keywords, req.top_k)
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("keyword_search timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "keyword-search", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e), "keywords": req.keywords, "top_k": req.top_k})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("keyword_search error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "keyword-search", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e), "keywords": req.keywords, "top_k": req.top_k})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    result_count = len(raw.get("results", []))
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "keyword-search", "code": 200, "duration_ms": duration_ms, "keywords": req.keywords, "top_k": req.top_k, "result_count": result_count, "format": format})
    text = arag_cli.format_keyword_results(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.post("/semantic-search")
async def semantic_search(
    req: SemanticSearchRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.semantic_search(req.query, req.top_k)
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("semantic_search timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "semantic-search", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e), "query": req.query[:80], "top_k": req.top_k})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("semantic_search error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "semantic-search", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e), "query": req.query[:80], "top_k": req.top_k})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    result_count = len(raw.get("results", []))
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "semantic-search", "code": 200, "duration_ms": duration_ms, "query": req.query[:80], "top_k": req.top_k, "result_count": result_count, "format": format})
    text = arag_cli.format_semantic_results(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.post("/search")
async def hybrid_search(
    req: SearchRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.search(req.query, req.top_k, req.no_personalize)
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("search timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "search", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e), "query": req.query[:80], "top_k": req.top_k})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("search error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "search", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e), "query": req.query[:80], "top_k": req.top_k})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    result_count = len(raw.get("results", []))
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "search", "code": 200, "duration_ms": duration_ms, "query": req.query[:80], "top_k": req.top_k, "no_personalize": req.no_personalize, "result_count": result_count, "format": format})
    text = arag_cli.format_search_results(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.post("/read-chunk")
async def read_chunk(
    req: ReadChunkRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.read_chunks(req.chunk_ids, req.mode)
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("read_chunk timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "read-chunk", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e), "chunk_ids": req.chunk_ids})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("read_chunk error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "read-chunk", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e), "chunk_ids": req.chunk_ids})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "read-chunk", "code": 200, "duration_ms": duration_ms, "chunk_ids": req.chunk_ids, "mode": req.mode, "format": format})
    text = arag_cli.format_chunk_content(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.post("/note")
async def note(
    req: NoteAddRequest | NoteShowRequest | NoteRemoveRequest | NoteListRequest | NoteExportRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    chunk_id = getattr(req, "chunk_id", None)
    log_base: dict[str, Any] = {"ts": _now_iso(), "request_id": request_id, "endpoint": "note", "action": req.action, "chunk_id": chunk_id, "format": format}
    t0 = time.time()
    try:
        match req.action:
            case "add":
                raw = await arag_cli.note_add(req.chunk_id, text=req.text)
            case "show":
                raw = await arag_cli.note_show(req.chunk_id)
            case "remove":
                raw = await arag_cli.note_remove(req.chunk_id)
            case "list":
                raw = await arag_cli.note_list()
            case "export":
                raw = await arag_cli.note_export()
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("note %s timeout: %s", req.action, e)
        _log_arag({**log_base, "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e)})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("note %s error: %s", req.action, e)
        _log_arag({**log_base, "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e)})
        return _error_json(503, str(e), request_id)
    except ValueError as e:
        duration_ms = int((time.time() - t0) * 1000)
        _log_arag({**log_base, "code": 422, "duration_ms": duration_ms, "error_type": "ValueError", "error_msg": str(e)})
        return _error_json(422, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({**log_base, "code": 200, "duration_ms": duration_ms})
    text = (
        arag_cli.format_note_result(raw, req.action) if format == "text" else ""
    )
    return _make_response(raw, text, request_id, format)


@router.post("/pin")
async def pin(
    req: PinRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.pin(req.query, req.answer_content)
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("pin timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "pin", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e), "query": req.query[:80]})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("pin error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "pin", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e), "query": req.query[:80]})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "pin", "code": 200, "duration_ms": duration_ms, "query": req.query[:80], "format": format})
    text = arag_cli.format_pin_result(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.get("/pin-candidates")
async def pin_candidates(
    request: Request,
    top: int = Query(default=5, ge=1, le=20),
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.pin_candidates(top)
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("pin_candidates timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "pin-candidates", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e), "top": top})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("pin_candidates error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "pin-candidates", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e), "top": top})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "pin-candidates", "code": 200, "duration_ms": duration_ms, "top": top, "format": format})
    text = arag_cli.format_pin_candidates(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.post("/lint")
async def lint(
    req: LintRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.lint(
            chunk_size=req.chunk_size,
            chunk_size_factor=req.chunk_size_factor,
            stale_months=req.stale_months,
            duplicate_threshold=req.duplicate_threshold,
            issues_only=req.issues_only,
        )
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("lint timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "lint", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e)})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("lint error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "lint", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e)})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "lint", "code": 200, "duration_ms": duration_ms, "issues_only": req.issues_only, "format": format})
    text = arag_cli.format_lint_result(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.get("/health")
async def health_check(request: Request) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    raw = await arag_cli.health_check()
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "health", "code": 200, "duration_ms": duration_ms, "status": raw.get("status", "unknown")})
    return AragResponse(
        code=200,
        data=raw,
        text="",
        message="success",
        request_id=request_id,
    )


@router.post("/cache")
async def cache(
    req: CacheRequest,
    request: Request,
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        match req.action:
            case "stats":
                raw = await arag_cli.cache_stats()
            case "clear":
                raw = await arag_cli.cache_clear()
            case "compact":
                raw = await arag_cli.cache_compact()
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("cache %s timeout: %s", req.action, e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "cache", "action": req.action, "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e)})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("cache %s error: %s", req.action, e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "cache", "action": req.action, "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e)})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "cache", "action": req.action, "code": 200, "duration_ms": duration_ms, "format": format})
    text = arag_cli.format_cache_result(raw, req.action) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.get("/history")
async def history(
    request: Request,
    last: int | None = Query(default=None, ge=1),
    grep: str | None = Query(default=None),
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.history(last=last, grep=grep)
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("history timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "history", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e), "last": last})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("history error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "history", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e), "last": last})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "history", "code": 200, "duration_ms": duration_ms, "last": last, "grep": grep, "format": format})
    text = arag_cli.format_history_result(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)


@router.get("/profile")
async def profile(
    request: Request,
    hot_chunks: int | None = Query(default=None, ge=1),
    blind_spots: bool = Query(default=False),
    adoption_rate: bool = Query(default=False),
    format: str = Query(default="raw", pattern="^(raw|text)$"),
) -> Any:
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    t0 = time.time()
    try:
        raw = await arag_cli.profile(
            hot_chunks=hot_chunks,
            blind_spots=blind_spots,
            adoption_rate=adoption_rate,
        )
    except TimeoutError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.warning("profile timeout: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "profile", "code": 408, "duration_ms": duration_ms, "error_type": "TimeoutError", "error_msg": str(e)})
        return _error_json(408, str(e), request_id)
    except RuntimeError as e:
        duration_ms = int((time.time() - t0) * 1000)
        logger.error("profile error: %s", e)
        _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "profile", "code": 503, "duration_ms": duration_ms, "error_type": "RuntimeError", "error_msg": str(e)})
        return _error_json(503, str(e), request_id)
    duration_ms = int((time.time() - t0) * 1000)
    _log_arag({"ts": _now_iso(), "request_id": request_id, "endpoint": "profile", "code": 200, "duration_ms": duration_ms, "hot_chunks": hot_chunks, "blind_spots": blind_spots, "adoption_rate": adoption_rate, "format": format})
    text = arag_cli.format_profile_result(raw) if format == "text" else ""
    return _make_response(raw, text, request_id, format)