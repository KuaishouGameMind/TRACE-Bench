"""Arag-cli tool-layer unit tests (mock subprocess, no real arag-cli binary dependency)."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from app.tools.arag_cli import (
    format_cache_result,
    format_chunk_content,
    format_history_result,
    format_keyword_results,
    format_lint_result,
    format_note_result,
    format_pin_candidates,
    format_pin_result,
    format_profile_result,
    format_search_results,
    format_semantic_results,
    keyword_search,
    lint,
    note_add,
    note_export,
    note_list,
    note_remove,
    note_show,
    pin,
    pin_candidates,
    read_chunk,
    read_chunks,
    search,
    semantic_search,
    cache_stats,
    cache_clear,
    cache_compact,
    history,
    profile,
)


@pytest.fixture
def mock_run_cli():
    with patch("app.tools.arag_cli._run_cli", new_callable=AsyncMock) as m:
        yield m


class TestKeywordSearch:
    @pytest.mark.asyncio
    async def test_basic(self, mock_run_cli):
        mock_run_cli.return_value = {
            "results": [
                {"chunk_id": "1", "score": 0.95, "snippet": "warrior skill"}
            ],
            "meta": {"total_results": 1},
        }
        result = await keyword_search(["warrior", "skill"], top_k=5)
        mock_run_cli.assert_called_once_with("keyword-search", "warrior", "skill", "-k", "5")
        assert len(result["results"]) == 1

    @pytest.mark.asyncio
    async def test_empty_keywords(self, mock_run_cli):
        result = await keyword_search([], top_k=5)
        assert result["results"] == []
        mock_run_cli.assert_not_called()


class TestSemanticSearch:
    @pytest.mark.asyncio
    async def test_basic(self, mock_run_cli):
        mock_run_cli.return_value = {
            "results": [
                {"chunk_id": "2", "matched_sentences": [{"text": "warrior sequence", "similarity": 0.88}]}
            ]
        }
        result = await semantic_search("warrior pathway sequences", top_k=3)
        mock_run_cli.assert_called_once_with(
            "semantic-search", "warrior pathway sequences", "-k", "3"
        )
        assert len(result["results"]) == 1


class TestSearch:
    @pytest.mark.asyncio
    async def test_basic(self, mock_run_cli):
        mock_run_cli.return_value = {
            "results": [{"chunk_id": "3", "score": 0.92, "snippet": "warrior skill details"}]
        }
        result = await search("warrior skill", top_k=10)
        mock_run_cli.assert_called_once_with("search", "warrior skill", "-k", "10")
        assert len(result["results"]) == 1

    @pytest.mark.asyncio
    async def test_no_personalize(self, mock_run_cli):
        mock_run_cli.return_value = {"results": []}
        await search("warrior", top_k=5, no_personalize=True)
        mock_run_cli.assert_called_once_with(
            "search", "warrior", "-k", "5", "--no-personalize"
        )


class TestReadChunk:
    @pytest.mark.asyncio
    async def test_single(self, mock_run_cli):
        mock_run_cli.return_value = {
            "results": [{"chunk_id": "42", "text": "content", "metadata": {"source": "book.md"}}]
        }
        result = await read_chunk("42")
        mock_run_cli.assert_called_once_with(
            "read-chunk", "42", "--mode", "full"
        )
        assert result["results"][0]["chunk_id"] == "42"

    @pytest.mark.asyncio
    async def test_multiple(self, mock_run_cli):
        mock_run_cli.return_value = {"results": []}
        await read_chunks(["1", "2", "3"], mode="excerpt")
        mock_run_cli.assert_called_once_with("read-chunk", "1", "2", "3")

    @pytest.mark.asyncio
    async def test_mode_full(self, mock_run_cli):
        mock_run_cli.return_value = {"results": []}
        await read_chunks(["1"], mode="full")
        mock_run_cli.assert_called_once_with("read-chunk", "1", "--mode", "full")

    @pytest.mark.asyncio
    async def test_empty_ids(self, mock_run_cli):
        result = await read_chunks([], mode="excerpt")
        assert result["results"] == []
        mock_run_cli.assert_not_called()


class TestNote:
    @pytest.mark.asyncio
    async def test_add_with_text(self, mock_run_cli):
        mock_run_cli.return_value = {"message": "Note added"}
        await note_add("42", text="important reference")
        mock_run_cli.assert_called_once_with(
            "note", "add", "42", "--text", "important reference"
        )

    @pytest.mark.asyncio
    async def test_add_with_file(self, mock_run_cli):
        mock_run_cli.return_value = {"message": "Note added"}
        await note_add("42", file="/tmp/note.md")
        mock_run_cli.assert_called_once_with(
            "note", "add", "42", "--file", "/tmp/note.md"
        )

    @pytest.mark.asyncio
    async def test_add_no_content_raises(self, mock_run_cli):
        with pytest.raises(ValueError, match="requires either text or file"):
            await note_add("42")

    @pytest.mark.asyncio
    async def test_show(self, mock_run_cli):
        mock_run_cli.return_value = {"chunk_id": "42", "text": "annotation content"}
        await note_show("42")
        mock_run_cli.assert_called_once_with("note", "show", "42")

    @pytest.mark.asyncio
    async def test_list(self, mock_run_cli):
        mock_run_cli.return_value = {"notes": []}
        await note_list()
        mock_run_cli.assert_called_once_with("note", "list")

    @pytest.mark.asyncio
    async def test_remove(self, mock_run_cli):
        mock_run_cli.return_value = {"message": "Note removed"}
        await note_remove("42")
        mock_run_cli.assert_called_once_with("note", "remove", "42")

    @pytest.mark.asyncio
    async def test_export(self, mock_run_cli):
        mock_run_cli.return_value = {"notes": []}
        await note_export()
        mock_run_cli.assert_called_once_with("note", "export")


class TestPin:
    @pytest.mark.asyncio
    async def test_pin_creates_tempfile(self, mock_run_cli):
        mock_run_cli.return_value = {"message": "Pinned successfully"}
        result = await pin("Warrior pathway all sequences", "# Warrior Pathway\nSequence 9-1 Overview")
        assert result["message"] == "Pinned successfully"
        call_args = mock_run_cli.call_args[0]
        assert call_args[0] == "pin"
        assert call_args[1] == "--query"
        assert call_args[2] == "Warrior pathway all sequences"
        assert call_args[3] == "--answer-md"
        assert call_args[4].endswith(".md")

    @pytest.mark.asyncio
    async def test_pin_candidates(self, mock_run_cli):
        mock_run_cli.return_value = {"candidates": []}
        await pin_candidates(top=10)
        mock_run_cli.assert_called_once_with("pin-candidates", "--top", "10")


class TestLint:
    @pytest.mark.asyncio
    async def test_default_params(self, mock_run_cli):
        mock_run_cli.return_value = {"checks": []}
        await lint()
        call_args = mock_run_cli.call_args[0]
        assert call_args[0] == "lint"
        assert "--chunk-size" in call_args

    @pytest.mark.asyncio
    async def test_issues_only(self, mock_run_cli):
        mock_run_cli.return_value = {"checks": []}
        await lint(issues_only=True)
        call_args = mock_run_cli.call_args[0]
        assert "--issues-only" in call_args


class TestCache:
    @pytest.mark.asyncio
    async def test_stats(self, mock_run_cli):
        mock_run_cli.return_value = {"summary": "cache stats"}
        await cache_stats()
        mock_run_cli.assert_called_once_with("cache", "stats")

    @pytest.mark.asyncio
    async def test_clear(self, mock_run_cli):
        mock_run_cli.return_value = {"message": "Cache cleared"}
        await cache_clear()
        mock_run_cli.assert_called_once_with("cache", "clear")

    @pytest.mark.asyncio
    async def test_compact(self, mock_run_cli):
        mock_run_cli.return_value = {"message": "Cache compacted"}
        await cache_compact()
        mock_run_cli.assert_called_once_with("cache", "compact")


class TestHistory:
    @pytest.mark.asyncio
    async def test_default(self, mock_run_cli):
        mock_run_cli.return_value = {"history": []}
        await history()
        mock_run_cli.assert_called_once_with("history")

    @pytest.mark.asyncio
    async def test_with_last(self, mock_run_cli):
        mock_run_cli.return_value = {"history": []}
        await history(last=20)
        mock_run_cli.assert_called_once_with("history", "--last", "20")

    @pytest.mark.asyncio
    async def test_with_grep(self, mock_run_cli):
        mock_run_cli.return_value = {"history": []}
        await history(grep="warrior")
        mock_run_cli.assert_called_once_with("history", "--grep", "warrior")


class TestProfile:
    @pytest.mark.asyncio
    async def test_default(self, mock_run_cli):
        mock_run_cli.return_value = {"hot_chunks": [], "adoption_rate": 0.8}
        await profile()
        mock_run_cli.assert_called_once_with("profile")

    @pytest.mark.asyncio
    async def test_with_options(self, mock_run_cli):
        mock_run_cli.return_value = {}
        await profile(hot_chunks=10, blind_spots=True, adoption_rate=True)
        call_args = mock_run_cli.call_args[0]
        assert "--hot-chunks" in call_args
        assert "--blind-spots" in call_args
        assert "--adoption-rate" in call_args


class TestFormatFunctions:
    def test_format_keyword_results_empty(self):
        assert "No results" in format_keyword_results({"results": []})

    def test_format_keyword_results(self):
        raw = {"results": [{"chunk_id": "1", "score": 0.95, "snippet": "warrior"}]}
        result = format_keyword_results(raw)
        assert "#1" in result
        assert "0.95" in result

    def test_format_semantic_results_empty(self):
        assert "No results" in format_semantic_results({"results": []})

    def test_format_semantic_results(self):
        raw = {
            "results": [
                {"chunk_id": "2", "matched_sentences": [{"text": "warrior sequence", "similarity": 0.88}]}
            ]
        }
        result = format_semantic_results(raw)
        assert "#2" in result
        assert "0.8800" in result

    def test_format_search_results(self):
        raw = {"results": [{"chunk_id": "3", "score": 0.92, "snippet": "warrior skill"}]}
        result = format_search_results(raw)
        assert "#3" in result
        assert "warrior skill" in result

    def test_format_search_results_empty(self):
        assert "No results" in format_search_results({"results": []})

    def test_format_chunk_content(self):
        raw = {
            "results": [
                {"text": "content", "chunk_id": "1", "metadata": {"source": "book.md"}}
            ]
        }
        result = format_chunk_content(raw)
        assert "book.md" in result
        assert "content" in result

    def test_format_chunk_content_empty(self):
        assert "Empty" in format_chunk_content({"results": []})

    def test_format_note_result_add(self):
        result = format_note_result({"message": "ok"}, "add")
        assert "Added" in result

    def test_format_note_result_show(self):
        result = format_note_result({"chunk_id": "1", "text": "hello"}, "show")
        assert "hello" in result

    def test_format_note_result_list(self):
        result = format_note_result({"notes": [{"chunk_id": "1", "text": "a"}]}, "list")
        assert "1 entry" in result

    def test_format_note_result_list_empty(self):
        result = format_note_result({"notes": []}, "list")
        assert "None" in result

    def test_format_note_result_remove(self):
        result = format_note_result({"message": "removed"}, "remove")
        assert "Deleted" in result

    def test_format_note_result_export(self):
        result = format_note_result({"notes": [{"chunk_id": "1"}]}, "export")
        assert "Export complete" in result

    def test_format_pin_result(self):
        result = format_pin_result({"message": "ok"})
        assert "Pin success" in result

    def test_format_pin_candidates(self):
        result = format_pin_candidates({"candidates": [{"query": "warrior", "score": 0.9}]})
        assert "warrior" in result

    def test_format_pin_candidates_empty(self):
        result = format_pin_candidates({"candidates": []})
        assert "None" in result

    def test_format_lint_result(self):
        result = format_lint_result({"checks": [{"name": "orphan", "status": "pass", "detail": ""}]})
        assert "orphan" in result

    def test_format_cache_result_stats(self):
        result = format_cache_result({"summary": "100 entries"}, "stats")
        assert "Cache stats" in result

    def test_format_cache_result_clear(self):
        result = format_cache_result({"message": "cleared"}, "clear")
        assert "Cleared" in result

    def test_format_history_result(self):
        result = format_history_result({"history": [{"query": "warrior", "timestamp": "2024-01-01"}]})
        assert "warrior" in result

    def test_format_history_result_empty(self):
        result = format_history_result({"history": []})
        assert "None" in result

    def test_format_profile_result(self):
        result = format_profile_result({"hot_chunks": [1, 2], "adoption_rate": 0.8})
        assert "Hot Chunk" in result