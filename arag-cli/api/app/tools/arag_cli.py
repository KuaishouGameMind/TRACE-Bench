"""arag-cli async subprocess wrapper (extended edition).

Core search functions retain backward compatibility; added search/note/pin/lint/cache/history/profile.
"""

import asyncio
import json
import logging
import os
import tempfile
from typing import Any

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_CARGO_BIN = os.path.expanduser("~/.cargo/bin")


def _build_env() -> dict[str, str]:
    return {**os.environ, "PATH": f"{_CARGO_BIN}:{os.environ.get('PATH', '')}"}


@retry(
    stop=stop_after_attempt(2),
    wait=wait_exponential(min=1, max=5),
    retry=retry_if_exception_type(TimeoutError),
    reraise=True,
)
async def _run_cli(*args: str, timeout: float | None = None) -> dict[str, Any]:
    """Execute arag-cli subcommand, return parsed JSON. Auto-retry once on TimeoutError."""
    settings = get_settings()
    timeout = timeout or settings.arag_subprocess_timeout

    cmd = ("arag-cli", "--format", "json") + args
    logger.debug("arag-cli cmd: %s", " ".join(cmd))

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_build_env(),
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        raise TimeoutError(f"arag-cli timeout after {timeout}s: {args}")

    if proc.returncode != 0:
        err = stderr.decode(errors="replace").strip()
        raise RuntimeError(f"arag-cli error (rc={proc.returncode}): {err}")

    try:
        return json.loads(stdout.decode())
    except json.JSONDecodeError as e:
        raw = stdout.decode(errors="replace")[:200]
        raise RuntimeError(f"arag-cli returned non-JSON output: {raw!r}") from e


async def keyword_search(keywords: list[str], top_k: int = 5) -> dict[str, Any]:
    """BM25 keyword search. Returns raw CLI JSON."""
    if not keywords:
        return {
            "results": [],
            "meta": {"total_results": 0, "search_time_ms": 0, "retrieved_tokens": 0},
        }
    result = await _run_cli("keyword-search", *keywords, "-k", str(top_k))
    logger.debug(
        "keyword_search: keywords=%s top_k=%d results=%d",
        keywords,
        top_k,
        len(result.get("results", [])),
    )
    return result


async def semantic_search(query: str, top_k: int = 5) -> dict[str, Any]:
    """Vector semantic search. Returns raw CLI JSON."""
    result = await _run_cli("semantic-search", query, "-k", str(top_k))
    logger.debug(
        "semantic_search: query=%r top_k=%d results=%d",
        query[:60],
        top_k,
        len(result.get("results", [])),
    )
    return result


async def search(query: str, top_k: int = 10, no_personalize: bool = False) -> dict[str, Any]:
    """Hybrid search: BM25 + semantic RRF fusion + personalized ranking. Returns raw CLI JSON."""
    cmd_args = ["search", query, "-k", str(top_k)]
    if no_personalize:
        cmd_args.append("--no-personalize")
    result = await _run_cli(*cmd_args)
    logger.debug(
        "search: query=%r top_k=%d no_personalize=%s results=%d",
        query[:60],
        top_k,
        no_personalize,
        len(result.get("results", [])),
    )
    return result


async def read_chunk(chunk_id: str) -> dict[str, Any]:
    """Read a single chunk. Backward-compatible with old signature."""
    result = await read_chunks([chunk_id], mode="full")
    return result


async def read_chunks(chunk_ids: list[str], mode: str = "excerpt") -> dict[str, Any]:
    """Read one or more chunks. Returns raw CLI JSON."""
    if not chunk_ids:
        return {"results": [], "meta": {"tokens": 0}}

    cmd_args = ["read-chunk"] + chunk_ids
    if mode == "full":
        cmd_args.extend(["--mode", "full"])
    result = await _run_cli(*cmd_args)
    logger.debug("read_chunks: chunk_ids=%s mode=%s", chunk_ids, mode)
    return result


async def health_check() -> dict[str, Any]:
    """arag-cli health check."""
    try:
        result = await _run_cli("health", timeout=10.0)
        return result
    except Exception as e:
        logger.warning("arag-cli health failed: %s", e)
        return {"status": "unavailable", "error": str(e)}


async def note_add(chunk_id: str, text: str | None = None, file: str | None = None) -> dict[str, Any]:
    """Add/update chunk note."""
    cmd_args = ["note", "add", chunk_id]
    if text:
        cmd_args.extend(["--text", text])
    elif file:
        cmd_args.extend(["--file", file])
    else:
        raise ValueError("note add requires either text or file")
    return await _run_cli(*cmd_args)


async def note_show(chunk_id: str) -> dict[str, Any]:
    """View chunk note."""
    return await _run_cli("note", "show", chunk_id)


async def note_list() -> dict[str, Any]:
    """List all chunks with notes."""
    return await _run_cli("note", "list")


async def note_remove(chunk_id: str) -> dict[str, Any]:
    """Delete chunk note."""
    return await _run_cli("note", "remove", chunk_id)


async def note_export() -> dict[str, Any]:
    """Export all notes as JSON."""
    return await _run_cli("note", "export")


async def pin(query: str, answer_content: str) -> dict[str, Any]:
    """Pin a high-quality answer to the knowledge base. answer_content is written to a temp file for CLI."""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".md", delete=False, encoding="utf-8"
    ) as f:
        f.write(answer_content)
        tmp_path = f.name
    try:
        result = await _run_cli("pin", "--query", query, "--answer-md", tmp_path)
    finally:
        os.unlink(tmp_path)
    return result


async def pin_candidates(top: int = 5) -> dict[str, Any]:
    """View pin-worthy candidates."""
    return await _run_cli("pin-candidates", "--top", str(top))


async def lint(
    chunk_size: int = 500,
    chunk_size_factor: float = 1.5,
    stale_months: int = 6,
    duplicate_threshold: float = 0.95,
    issues_only: bool = False,
) -> dict[str, Any]:
    """Knowledge base health check."""
    cmd_args = ["lint", "--chunk-size", str(chunk_size)]
    cmd_args.extend(["--chunk-size-factor", str(chunk_size_factor)])
    cmd_args.extend(["--stale-months", str(stale_months)])
    cmd_args.extend(["--duplicate-threshold", str(duplicate_threshold)])
    if issues_only:
        cmd_args.append("--issues-only")
    return await _run_cli(*cmd_args)


async def cache_stats() -> dict[str, Any]:
    """Query cache stats."""
    return await _run_cli("cache", "stats")


async def cache_clear() -> dict[str, Any]:
    """Clear cache."""
    return await _run_cli("cache", "clear")


async def cache_compact() -> dict[str, Any]:
    """Compact cache."""
    return await _run_cli("cache", "compact")


async def history(last: int | None = None, grep: str | None = None) -> dict[str, Any]:
    """Query history."""
    cmd_args = ["history"]
    if last is not None:
        cmd_args.extend(["--last", str(last)])
    if grep is not None:
        cmd_args.extend(["--grep", grep])
    return await _run_cli(*cmd_args)


async def profile(
    hot_chunks: int | None = None,
    blind_spots: bool = False,
    adoption_rate: bool = False,
) -> dict[str, Any]:
    """User profile aggregation."""
    cmd_args = ["profile"]
    if hot_chunks is not None:
        cmd_args.extend(["--hot-chunks", str(hot_chunks)])
    if blind_spots:
        cmd_args.append("--blind-spots")
    if adoption_rate:
        cmd_args.append("--adoption-rate")
    return await _run_cli(*cmd_args)


def format_keyword_results(raw: dict) -> str:
    """Format keyword-search results as LLM-readable text."""
    results = raw.get("results", [])
    if not results:
        return "Keyword search returned no results."
    lines = [f"Keyword search results ({len(results)} total):"]
    for r in results:
        lines.append(
            f"[Source:pending #{r['chunk_id']} score={r.get('score', 0):.2f}] {r.get('snippet', '')}"
        )
    return "\n".join(lines)


def format_semantic_results(raw: dict) -> str:
    """Format semantic-search results as LLM-readable text."""
    results = raw.get("results", [])
    if not results:
        return "Semantic search returned no results."
    lines = [f"Semantic search results ({len(results)} total):"]
    for r in results:
        matched = r.get("matched_sentences", [])
        sentences = [s.get("text", "") for s in matched if s.get("text")]
        text = sentences[0] if sentences else ""
        sim = matched[0].get("similarity", 0) if matched else 0
        lines.append(f"[Source:pending #{r['chunk_id']} similarity={sim:.4f}] {text}")
    return "\n".join(lines)


def format_search_results(raw: dict) -> str:
    """Format hybrid search results as LLM-readable text."""
    results = raw.get("results", [])
    if not results:
        return "Search returned no results."
    lines = [f"Search results ({len(results)} total):"]
    for r in results:
        chunk_id = r.get("chunk_id", "?")
        score = r.get("score", r.get("rrf_score", 0))
        snippet = r.get("snippet", r.get("text", ""))
        lines.append(f"[Source:pending #{chunk_id} score={score:.4f}] {snippet}")
    return "\n".join(lines)


def format_chunk_content(raw: dict) -> str:
    """Format read-chunk results as LLM-readable text."""
    results = raw.get("results", [])
    if not results:
        return "Chunk content is empty."
    parts: list[str] = []
    for r in results:
        text = r.get("text", "")
        if not text:
            continue
        source = r.get("metadata", {}).get("source") or r.get("chunk_id", "?")
        parts.append(f"[Source: {source}]\n{text}")
    return "\n".join(parts) if parts else "Chunk content is empty."


def format_note_result(raw: dict, action: str) -> str:
    """Format note operation results as LLM-readable text."""
    if action == "add":
        return f"Note added: {raw.get('message', raw)}"
    if action == "show":
        text = raw.get("text", raw.get("note", ""))
        chunk_id = raw.get("chunk_id", "?")
        return f"Chunk {chunk_id} note:\n{text}" if text else f"Chunk {chunk_id} has no note"
    if action == "list":
        notes = raw.get("notes", raw.get("results", []))
        if not notes:
            return "No notes available."
        lines = [f"Note list ({len(notes)} total):"]
        for n in notes:
            cid = n.get("chunk_id", "?")
            text = n.get("text", n.get("snippet", ""))
            lines.append(f"  - #{cid}: {text[:60]}")
        return "\n".join(lines)
    if action == "remove":
        return f"Note removed: {raw.get('message', raw)}"
    if action == "export":
        notes = raw.get("notes", raw.get("results", []))
        return f"Export complete, {len(notes)} notes total" if isinstance(notes, list) else str(raw)
    return str(raw)


def format_pin_result(raw: dict) -> str:
    """Format pin result as LLM-readable text."""
    return f"Pin successful: {raw.get('message', raw)}"


def format_pin_candidates(raw: dict) -> str:
    """Format pin-candidates results as LLM-readable text."""
    candidates = raw.get("candidates", raw.get("results", []))
    if not candidates:
        return "No pin candidates available."
    lines = [f"Pin candidates ({len(candidates)} total):"]
    for c in candidates:
        query = c.get("query", "?")
        score = c.get("score", 0)
        lines.append(f"  - {query} (score={score:.4f})")
    return "\n".join(lines)


def format_lint_result(raw: dict) -> str:
    """Format lint result as LLM-readable text."""
    checks = raw.get("checks", raw.get("results", []))
    if isinstance(raw, dict) and not checks:
        summary = raw.get("summary", "")
        return f"Knowledge base health check:\n{summary}" if summary else str(raw)
    lines = ["Knowledge base health check:"]
    for check in checks:
        name = check.get("name", check.get("check", "?"))
        status = check.get("status", "?")
        detail = check.get("detail", check.get("message", ""))
        lines.append(f"  - {name}: {status} {detail}")
    return "\n".join(lines)


def format_cache_result(raw: dict, action: str) -> str:
    """Format cache operation results as LLM-readable text."""
    if action == "stats":
        return f"Cache stats: {raw.get('summary', raw)}"
    if action == "clear":
        return f"Cache cleared: {raw.get('message', raw)}"
    if action == "compact":
        return f"Cache compacted: {raw.get('message', raw)}"
    return str(raw)


def format_history_result(raw: dict) -> str:
    """Format history result as LLM-readable text."""
    entries = raw.get("history", raw.get("results", []))
    if not entries:
        return "No query history available."
    lines = [f"Query history ({len(entries)} total):"]
    for e in entries:
        query = e.get("query", "?")
        ts = e.get("timestamp", "")
        lines.append(f"  - [{ts}] {query}")
    return "\n".join(lines)


def format_profile_result(raw: dict) -> str:
    """Format profile result as LLM-readable text."""
    if not raw:
        return "No user profile data available."
    parts = ["User profile:"]
    if "hot_chunks" in raw:
        chunks = raw["hot_chunks"]
        parts.append(f"  Hot chunks: {len(chunks)} items")
    if "blind_spots" in raw:
        spots = raw["blind_spots"]
        parts.append(f"  Blind spots: {len(spots) if isinstance(spots, list) else spots}")
    if "adoption_rate" in raw:
        rate = raw["adoption_rate"]
        parts.append(f"  Adoption rate: {rate}")
    return "\n".join(parts) if len(parts) > 1 else str(raw)