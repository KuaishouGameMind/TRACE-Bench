"""Arag-cli API endpoint integration tests (mock arag_cli module, no real CLI dependency)."""

import pytest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    return TestClient(app)


class TestRootHealthEndpoint:
    def test_health_ok(self, client):
        with patch("app.main.arag_cli") as mock_cli:
            mock_cli.health_check = AsyncMock(return_value={"status": "ok", "total_chunks": 100})
            r = client.get("/health")
            assert r.status_code == 200
            body = r.json()
            assert body["status"] == "ok"
            assert body["version"] == "1.1.1"
            assert body["arag_cli"]["total_chunks"] == 100

    def test_health_degraded(self, client):
        with patch("app.main.arag_cli") as mock_cli:
            mock_cli.health_check = AsyncMock(return_value={"status": "unavailable", "error": "not found"})
            r = client.get("/health")
            assert r.status_code == 200
            body = r.json()
            assert body["status"] == "degraded"
            assert body["arag_cli"]["status"] == "unavailable"


class TestAragHealthEndpoint:
    def test_health(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.health_check = AsyncMock(return_value={"status": "ok"})
            r = client.get("/arag/health")
            assert r.status_code == 200
            body = r.json()
            assert body["code"] == 200
            assert body["data"]["status"] == "ok"


class TestKeywordSearchEndpoint:
    def test_basic(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.keyword_search = AsyncMock(return_value={
                "results": [{"chunk_id": "1", "score": 0.95}],
            })
            mock_cli.format_keyword_results = lambda raw: "formatted"
            r = client.post("/arag/keyword-search", json={"keywords": ["warrior"]})
            assert r.status_code == 200
            body = r.json()
            assert body["code"] == 200
            assert body["data"]["results"][0]["chunk_id"] == "1"

    def test_format_text(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.keyword_search = AsyncMock(return_value={"results": []})
            mock_cli.format_keyword_results = lambda raw: "No keyword search results."
            r = client.post("/arag/keyword-search?format=text", json={"keywords": ["warrior"]})
            assert r.status_code == 200
            body = r.json()
            assert body["text"] == "No keyword search results."
            assert body["data"] == {}

    def test_validation_empty_keywords(self, client):
        r = client.post("/arag/keyword-search", json={"keywords": []})
        assert r.status_code == 422

    def test_validation_top_k_out_of_range(self, client):
        r = client.post("/arag/keyword-search", json={"keywords": ["warrior"], "top_k": 101})
        assert r.status_code == 422


class TestSemanticSearchEndpoint:
    def test_basic(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.semantic_search = AsyncMock(return_value={"results": []})
            mock_cli.format_semantic_results = lambda raw: "formatted"
            r = client.post("/arag/semantic-search", json={"query": "warrior"})
            assert r.status_code == 200

    def test_validation_empty_query(self, client):
        r = client.post("/arag/semantic-search", json={"query": ""})
        assert r.status_code == 422


class TestSearchEndpoint:
    def test_basic(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.search = AsyncMock(return_value={"results": []})
            mock_cli.format_search_results = lambda raw: "formatted"
            r = client.post("/arag/search", json={"query": "warrior"})
            assert r.status_code == 200

    def test_no_personalize(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.search = AsyncMock(return_value={"results": []})
            mock_cli.format_search_results = lambda raw: "formatted"
            r = client.post("/arag/search", json={"query": "warrior", "no_personalize": True})
            assert r.status_code == 200
            mock_cli.search.assert_called_once_with("warrior", 10, True)


class TestReadChunkEndpoint:
    def test_single(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.read_chunks = AsyncMock(return_value={"results": [{"chunk_id": "42"}]})
            mock_cli.format_chunk_content = lambda raw: "formatted"
            r = client.post("/arag/read-chunk", json={"chunk_ids": ["42"]})
            assert r.status_code == 200
            mock_cli.read_chunks.assert_called_once_with(["42"], "excerpt")

    def test_multiple_with_full_mode(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.read_chunks = AsyncMock(return_value={"results": []})
            mock_cli.format_chunk_content = lambda raw: "formatted"
            r = client.post("/arag/read-chunk", json={"chunk_ids": ["1", "2", "3"], "mode": "full"})
            assert r.status_code == 200
            mock_cli.read_chunks.assert_called_once_with(["1", "2", "3"], "full")

    def test_validation_empty_chunk_ids(self, client):
        r = client.post("/arag/read-chunk", json={"chunk_ids": []})
        assert r.status_code == 422


class TestNoteEndpoint:
    def test_add(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.note_add = AsyncMock(return_value={"message": "ok"})
            mock_cli.format_note_result = lambda raw, action: "ok"
            r = client.post("/arag/note", json={"action": "add", "chunk_id": "42", "text": "important"})
            assert r.status_code == 200

    def test_show(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.note_show = AsyncMock(return_value={"chunk_id": "42", "text": "content"})
            mock_cli.format_note_result = lambda raw, action: "ok"
            r = client.post("/arag/note", json={"action": "show", "chunk_id": "42"})
            assert r.status_code == 200

    def test_list(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.note_list = AsyncMock(return_value={"notes": []})
            mock_cli.format_note_result = lambda raw, action: "ok"
            r = client.post("/arag/note", json={"action": "list"})
            assert r.status_code == 200

    def test_remove(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.note_remove = AsyncMock(return_value={"message": "ok"})
            mock_cli.format_note_result = lambda raw, action: "ok"
            r = client.post("/arag/note", json={"action": "remove", "chunk_id": "42"})
            assert r.status_code == 200

    def test_export(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.note_export = AsyncMock(return_value={"notes": []})
            mock_cli.format_note_result = lambda raw, action: "ok"
            r = client.post("/arag/note", json={"action": "export"})
            assert r.status_code == 200

    def test_add_without_chunk_id(self, client):
        r = client.post("/arag/note", json={"action": "add", "text": "hello"})
        assert r.status_code == 422


class TestPinEndpoint:
    def test_pin(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.pin = AsyncMock(return_value={"message": "Pinned"})
            mock_cli.format_pin_result = lambda raw: "ok"
            r = client.post("/arag/pin", json={"query": "warrior", "answer_content": "# Warrior"})
            assert r.status_code == 200

    def test_validation_empty_query(self, client):
        r = client.post("/arag/pin", json={"query": "", "answer_content": "content"})
        assert r.status_code == 422


class TestPinCandidatesEndpoint:
    def test_default(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.pin_candidates = AsyncMock(return_value={"candidates": []})
            mock_cli.format_pin_candidates = lambda raw: "ok"
            r = client.get("/arag/pin-candidates")
            assert r.status_code == 200

    def test_custom_top(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.pin_candidates = AsyncMock(return_value={"candidates": []})
            mock_cli.format_pin_candidates = lambda raw: "ok"
            r = client.get("/arag/pin-candidates?top=10")
            assert r.status_code == 200
            mock_cli.pin_candidates.assert_called_once_with(10)


class TestLintEndpoint:
    def test_defaults(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.lint = AsyncMock(return_value={"checks": []})
            mock_cli.format_lint_result = lambda raw: "ok"
            r = client.post("/arag/lint", json={})
            assert r.status_code == 200


class TestCacheEndpoint:
    def test_stats(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.cache_stats = AsyncMock(return_value={"summary": "ok"})
            mock_cli.format_cache_result = lambda raw, action: "ok"
            r = client.post("/arag/cache", json={"action": "stats"})
            assert r.status_code == 200

    def test_clear(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.cache_clear = AsyncMock(return_value={"message": "cleared"})
            mock_cli.format_cache_result = lambda raw, action: "ok"
            r = client.post("/arag/cache", json={"action": "clear"})
            assert r.status_code == 200

    def test_invalid_action(self, client):
        r = client.post("/arag/cache", json={"action": "invalid"})
        assert r.status_code == 422


class TestHistoryEndpoint:
    def test_default(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.history = AsyncMock(return_value={"history": []})
            mock_cli.format_history_result = lambda raw: "ok"
            r = client.get("/arag/history")
            assert r.status_code == 200

    def test_with_params(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.history = AsyncMock(return_value={"history": []})
            mock_cli.format_history_result = lambda raw: "ok"
            r = client.get("/arag/history?last=10&grep=warrior")
            assert r.status_code == 200
            mock_cli.history.assert_called_once_with(last=10, grep="warrior")


class TestProfileEndpoint:
    def test_default(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.profile = AsyncMock(return_value={})
            mock_cli.format_profile_result = lambda raw: "ok"
            r = client.get("/arag/profile")
            assert r.status_code == 200

    def test_with_params(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.profile = AsyncMock(return_value={})
            mock_cli.format_profile_result = lambda raw: "ok"
            r = client.get("/arag/profile?hot_chunks=10&blind_spots=true&adoption_rate=true")
            assert r.status_code == 200


class TestFormatQueryParam:
    def test_raw_format_returns_data(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.keyword_search = AsyncMock(return_value={"results": [{"chunk_id": "1"}]})
            mock_cli.format_keyword_results = lambda raw: "formatted text"
            r = client.post("/arag/keyword-search?format=raw", json={"keywords": ["warrior"]})
            body = r.json()
            assert body["data"] == {"results": [{"chunk_id": "1"}]}
            assert body["text"] == ""

    def test_text_format_returns_text(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.keyword_search = AsyncMock(return_value={"results": [{"chunk_id": "1"}]})
            mock_cli.format_keyword_results = lambda raw: "formatted text"
            r = client.post("/arag/keyword-search?format=text", json={"keywords": ["warrior"]})
            body = r.json()
            assert body["data"] == {}
            assert body["text"] == "formatted text"


class TestErrorResponse:
    def test_timeout_returns_408(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.keyword_search = AsyncMock(side_effect=TimeoutError("timeout"))
            r = client.post("/arag/keyword-search", json={"keywords": ["warrior"]})
            assert r.status_code == 408

    def test_runtime_error_returns_503(self, client):
        with patch("app.api.v1.arag.arag_cli") as mock_cli:
            mock_cli.keyword_search = AsyncMock(side_effect=RuntimeError("arag-cli error"))
            r = client.post("/arag/keyword-search", json={"keywords": ["warrior"]})
            assert r.status_code == 503